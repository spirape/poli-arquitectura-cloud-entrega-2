"""Integración con Google Workspace (Admin SDK · Directory API).

Sin llaves ni delegación de todo el dominio: la cuenta de servicio de la
función tiene asignado, en la consola de Workspace, un rol de administrador
personalizado limitado a gestionar usuarios de la OU /Integrantes (Entrega 1).
La función usa su identidad adjunta (servidor de metadatos de Cloud Run).

Cada operación es idempotente por diseño:
- ALTA: el correo se deriva de forma determinista; si ya existe y es de la
  misma persona (externalId = huella), se considera hecha.
- CAMBIO_SEDE y RETIRO: son asignaciones de estado (orgUnitPath, suspended),
  así que repetirlas deja el mismo resultado.
"""
import os
import secrets
import unicodedata

import google.auth
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from errores import ErrorPermanente, ErrorTransitorio

DOMINIO = os.getenv("DOMINIO_WORKSPACE", "polinatacion.test.co")
ALCANCE = ["https://www.googleapis.com/auth/admin.directory.user"]
_directorio = None


def _api():
    global _directorio
    if _directorio is None:
        credenciales, _ = google.auth.default(scopes=ALCANCE)
        _directorio = build("admin", "directory_v1", credentials=credenciales, cache_discovery=False)
    return _directorio


def _clasificar(e: HttpError) -> Exception:
    """429, 5xx y límites de cuota -> reintentar; el resto de 4xx -> permanente."""
    estado = e.resp.status
    razon = (e.error_details[0].get("reason", "") if getattr(e, "error_details", None) else "")
    if estado in (429, 500, 502, 503, 504) or razon in ("rateLimitExceeded", "userRateLimitExceeded",
                                                         "quotaExceeded", "backendError"):
        return ErrorTransitorio(f"workspace_{estado}_{razon}")
    return ErrorPermanente(f"workspace_{estado}", razon or str(e)[:200])


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return "".join(c for c in sin_tildes.lower() if c.isalnum())


def correo_para(nov, huella: str, sufijo: bool = False) -> str:
    """nombre.apellido@dominio; ante homónimos, sufijo fijo tomado de la huella
    (determinista: el reintento produce el mismo correo)."""
    base = f"{_normalizar(nov.nombres.split()[0])}.{_normalizar(nov.apellidos.split()[0])}"
    return f"{base}{huella[:4] if sufijo else ''}@{DOMINIO}"


def _usuario(correo: str) -> dict | None:
    try:
        return _api().users().get(userKey=correo, projection="full").execute()
    except HttpError as e:
        if e.resp.status == 404:
            return None
        raise _clasificar(e) from e


def _es_misma_persona(usuario: dict, huella: str) -> bool:
    return any(x.get("value") == huella for x in usuario.get("externalIds", []))


# Modo simulado (solo dev/qa): la API de Workspace no tiene un emulador y crear
# usuarios reales consume licencias. Con WORKSPACE_SIMULADO=1 las pruebas de
# carga ejercitan todo el flujo (Pub/Sub, reintentos, BD) sin tocar el dominio.
SIMULADO = os.getenv("WORKSPACE_SIMULADO") == "1"


def crear(nov, huella: str) -> str:
    if SIMULADO:
        return correo_para(nov, huella)
    for sufijo in (False, True):
        correo = correo_para(nov, huella, sufijo)
        existente = _usuario(correo)
        if existente and _es_misma_persona(existente, huella):
            return correo                          # reintento: ya estaba creada
        if existente:
            continue                               # homónimo: probar con sufijo
        cuerpo = {
            "primaryEmail": correo,
            "name": {"givenName": nov.nombres, "familyName": nov.apellidos},
            "orgUnitPath": nov.unidad_organizativa(),
            # Contraseña aleatoria que nadie conoce ni se guarda: la persona fija
            # la suya al activar la cuenta en el portal (flujo de la Entrega 1).
            "password": secrets.token_urlsafe(32),
            "changePasswordAtNextLogin": True,
            "recoveryEmail": nov.correo_personal,
            "externalIds": [{"type": "organization", "value": huella}],
        }
        try:
            _api().users().insert(body=cuerpo).execute()
            return correo
        except HttpError as e:
            if e.resp.status == 409:               # carrera con otra entrega: se revisa de nuevo
                existente = _usuario(correo)
                if existente and _es_misma_persona(existente, huella):
                    return correo
                continue
            raise _clasificar(e) from e
    raise ErrorPermanente("correo_no_disponible", "homónimos sin resolver")


def actualizar(correo: str, cambios: dict) -> None:
    """Para CAMBIO_SEDE ({'orgUnitPath': ...}) y RETIRO ({'suspended': True})."""
    if SIMULADO:
        return
    try:
        _api().users().update(userKey=correo, body=cambios).execute()
    except HttpError as e:
        if e.resp.status == 404:
            raise ErrorPermanente("usuario_inexistente", correo) from e
        raise _clasificar(e) from e
