"""Puntos de entrada de las funciones del flujo de novedades.

Una sola imagen, tres funciones (Cloud Run functions, Functions Framework):
  recibir_novedad   -> fn-ingesta-novedades    (HTTP, detrás del balanceador interno)
  procesar_novedad  -> fn-aprovisionador       (HTTP, suscripción push de Pub/Sub)
  barrer_pendientes -> fn-barrido-pendientes   (HTTP, Cloud Scheduler cada 5 min)
La variable FUNCTION_TARGET de cada servicio elige el punto de entrada.
"""
import base64
import json
import os
import time
from datetime import datetime, timezone

import functions_framework

import fallas
import limitador
import publicador
import repositorio as repo
import seguridad
import workspace
from errores import ErrorPermanente, ErrorTransitorio
from modelo import Novedad
from registro import huella, log, traza_desde_cabecera

TAMANO_MAXIMO = 16 * 1024                     # bytes; una novedad ocupa < 1 KB
LEASE_S = int(os.getenv("LEASE_S", "120"))    # > tiempo máximo de una llamada a Workspace


def _json(cuerpo: dict, estado: int, **cabeceras):
    return json.dumps(cuerpo), estado, {"Content-Type": "application/json", **cabeceras}


# ---------------------------------------------------------------------------
# 1. Ingesta: valida, guarda (idempotente) y publica. Responde 202 en < 1 s.
# ---------------------------------------------------------------------------
@functions_framework.http
def recibir_novedad(request):
    traza = traza_desde_cabecera(request.headers.get("X-Cloud-Trace-Context"))
    inicio = time.monotonic()
    if request.method != "POST" or request.path.rstrip("/") != "/v1/novedades":
        return _json({"error": "no_encontrado"}, 404)
    if (request.content_length or 0) > TAMANO_MAXIMO:
        return _json({"error": "cuerpo_demasiado_grande"}, 413)
    if fallas.aplicar():                             # solo en la revisión de prueba del canary
        log("ERROR", "falla.simulada", "Falla inyectada (FALLA_SIMULADA)", traza)
        return _json({"error": "no_disponible"}, 503)

    cuerpo = request.get_data(cache=True)
    cliente = request.headers.get("X-Poli-Cliente")
    valida, motivo = seguridad.verificar(cliente, request.headers.get("X-Poli-Fecha"),
                                         request.headers.get("X-Poli-Firma"), cuerpo)
    if not valida:
        log("WARNING", "autenticacion.rechazada", "Firma rechazada", traza, motivo=motivo)
        return _json({"error": "no_autorizado"}, 401)       # sin detalle para el cliente

    permitida, espera = limitador.permitir(cliente)
    if not permitida:
        log("WARNING", "limite.excedido", "Cliente sobre el límite por minuto", traza, cliente=cliente)
        return _json({"error": "demasiadas_solicitudes"}, 429, **{"Retry-After": str(espera)})

    try:
        nov = Novedad.desde_dict(json.loads(cuerpo))
    except (ValueError, ErrorPermanente) as e:
        codigo = getattr(e, "codigo", "json_invalido")
        log("WARNING", "novedad.invalida", "Novedad rechazada por validación", traza, codigo=codigo)
        return _json({"error": codigo}, 400)

    h = huella(nov.documento)
    try:
        estado, nueva = repo.registrar(nov, h)
    except ErrorTransitorio as e:
        log("ERROR", "novedad.no_registrada", "No se pudo guardar la novedad", traza, error=str(e))
        return _json({"error": "no_disponible"}, 503, **{"Retry-After": "30"})

    if not nueva and estado != "RECIBIDA":
        # Reenvío del sistema académico: se responde lo mismo sin volver a publicar.
        log("INFO", "novedad.duplicada", "Novedad ya recibida", traza,
            id_novedad=nov.id_novedad, estado=estado)
        return _json({"id_novedad": nov.id_novedad, "estado": estado, "duplicada": True}, 200)

    try:
        id_mensaje = publicador.publicar(nov.id_novedad, nov.tipo, traza=traza)
        repo.marcar_publicada(nov.id_novedad, id_mensaje)
        estado = "PUBLICADA"
    except ErrorTransitorio as e:
        # La novedad ya es durable en Cloud SQL: el barrido la publicará después.
        log("WARNING", "novedad.publicacion_diferida", "Pub/Sub no confirmó; queda para el barrido",
            traza, id_novedad=nov.id_novedad, error=str(e))

    log("INFO", "novedad.recibida", "Novedad aceptada", traza, id_novedad=nov.id_novedad,
        tipo=nov.tipo, huella=h, estado=estado,
        latencia_ms=round((time.monotonic() - inicio) * 1000))
    return _json({"id_novedad": nov.id_novedad, "estado": estado}, 202)


# ---------------------------------------------------------------------------
# 2. Aprovisionador: consume el evento y actúa sobre Google Workspace.
#    2xx = ack (no se reintenta) · 5xx = nack (Pub/Sub reintenta con backoff).
# ---------------------------------------------------------------------------
@functions_framework.http
def procesar_novedad(request):
    sobre = request.get_json(silent=True) or {}
    mensaje = sobre.get("message", {})
    intento_pubsub = sobre.get("deliveryAttempt")   # presente porque hay DLQ configurada
    # Trazabilidad de extremo a extremo: la ingesta publica su traza como atributo
    # del mensaje; si viene, se usa en vez de la traza nueva que abre la entrega push.
    traza = (mensaje.get("attributes") or {}).get("traza") or \
        traza_desde_cabecera(request.headers.get("X-Cloud-Trace-Context"))
    inicio = time.monotonic()
    try:
        datos = json.loads(base64.b64decode(mensaje.get("data", "")) or b"{}")
        id_novedad = datos["id_novedad"]
    except (ValueError, KeyError):
        log("ERROR", "evento.malformado", "Mensaje sin id_novedad; se descarta", traza,
            id_mensaje=mensaje.get("messageId"))
        return ("", 204)                             # reintentar no lo arreglaría

    contexto = {"id_novedad": id_novedad, "id_mensaje": mensaje.get("messageId"),
                "intento_pubsub": intento_pubsub}
    try:
        fila = repo.tomar(id_novedad, LEASE_S)
        if fila is None:
            actual = repo.estado(id_novedad)
            if actual in repo.ESTADOS_FINALES:
                log("INFO", "evento.duplicado", "Entrega repetida; ya estaba resuelta", traza,
                    estado=actual, **contexto)
                return ("", 204)
            if actual is None:
                raise ErrorPermanente("novedad_inexistente", id_novedad)
            raise ErrorTransitorio("en_proceso_por_otra_instancia")

        nov = Novedad.desde_dict(fila["payload"])
        h = fila["huella_documento"]
        if repo.hay_novedad_posterior(h, fila["fecha_novedad"], id_novedad):
            repo.finalizar(id_novedad, "DESCARTADA", error="obsoleta")
            log("INFO", "novedad.descartada", "Existe una novedad posterior ya aplicada", traza, **contexto)
            return ("", 204)

        if nov.tipo == "ALTA":
            correo = workspace.crear(nov, h)
        else:
            correo = repo.correo_de(h)               # el correo real, con sufijo si lo tuvo
            if correo is None:
                raise ErrorPermanente("sin_alta_previa", "no hay cuenta registrada para la persona")
            cambios = ({"orgUnitPath": nov.unidad_organizativa()} if nov.tipo == "CAMBIO_SEDE"
                       else {"suspended": True})     # RETIRO: suspender, nunca borrar
            workspace.actualizar(correo, cambios)

        repo.finalizar(id_novedad, "COMPLETADA", correo=correo)
        creada = fila.get("creada_en")              # para el SLI de extremo a extremo (< 60 s)
        e2e_ms = round((datetime.now(timezone.utc) - creada).total_seconds() * 1000) if creada else None
        log("INFO", "novedad.completada", "Cuenta aprovisionada", traza, tipo=nov.tipo,
            intento=fila["intentos"], latencia_ms=round((time.monotonic() - inicio) * 1000),
            latencia_e2e_ms=e2e_ms, **contexto)
        return ("", 204)

    except ErrorPermanente as e:
        repo.finalizar(id_novedad, "FALLIDA", error=f"{e.codigo}: {e.detalle}"[:500])
        log("ERROR", "novedad.fallida", "Error permanente; requiere revisión", traza,
            codigo=e.codigo, **contexto)
        return ("", 204)                             # ack: no tiene sentido reintentar
    except ErrorTransitorio as e:
        try:
            repo.liberar(id_novedad, str(e))
        except ErrorTransitorio:
            pass                                     # el lease vencerá solo
        log("WARNING", "novedad.reintento", "Error transitorio; Pub/Sub reintentará", traza,
            error=str(e), **contexto)
        return ("", 503)                             # nack -> backoff exponencial
    except Exception as e:                           # noqa: BLE001 - desconocido = transitorio
        log("ERROR", "novedad.error_inesperado", "Error no clasificado", traza,
            error=e.__class__.__name__, **contexto)
        return ("", 500)


# ---------------------------------------------------------------------------
# 3. Barrido (outbox): publica las novedades que quedaron en RECIBIDA.
# ---------------------------------------------------------------------------
@functions_framework.http
def barrer_pendientes(request):
    publicadas, fallidas = 0, 0
    for p in repo.pendientes_sin_publicar(antiguedad_s=120, limite=200):
        try:
            repo.marcar_publicada(p["id_novedad"], publicador.publicar(p["id_novedad"], p["tipo"]))
            publicadas += 1
        except ErrorTransitorio:
            fallidas += 1
    log("INFO" if not fallidas else "WARNING", "barrido.ejecutado", "Barrido de pendientes",
        publicadas=publicadas, fallidas=fallidas)
    return _json({"publicadas": publicadas, "fallidas": fallidas}, 200)
