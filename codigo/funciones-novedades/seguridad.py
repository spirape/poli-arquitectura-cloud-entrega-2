"""Autenticación del sistema académico con firma HMAC-SHA256.

El sistema académico firma cada solicitud con un secreto compartido que vive en
Secret Manager (nunca en el código ni en variables de Terraform):

    X-Poli-Cliente: sistema-academico
    X-Poli-Fecha:   1764460800            (época Unix, segundos)
    X-Poli-Firma:   hex(HMAC_SHA256(secreto, f"{fecha}.{cuerpo}"))

- La fecha dentro de la firma y una ventana de 5 minutos evitan la reutilización
  de una solicitud capturada (replay); la llave de idempotencia cubre el resto.
- Se aceptan dos secretos (actual y anterior) para rotar sin cortar el servicio.
- La comparación es de tiempo constante (hmac.compare_digest).
"""
import hashlib
import hmac
import os
import time

VENTANA_S = int(os.getenv("VENTANA_FIRMA_S", "300"))


def _secretos() -> list[bytes]:
    # Cloud Run inyecta los valores desde Secret Manager como variables de entorno.
    valores = [os.getenv("HMAC_SECRETO_ACTUAL"), os.getenv("HMAC_SECRETO_ANTERIOR")]
    return [v.encode() for v in valores if v]


def firmar(secreto: bytes, fecha: str, cuerpo: bytes) -> str:
    return hmac.new(secreto, fecha.encode() + b"." + cuerpo, hashlib.sha256).hexdigest()


def verificar(cliente: str | None, fecha: str | None, firma: str | None, cuerpo: bytes,
              ahora: float | None = None) -> tuple[bool, str]:
    """Devuelve (válida, motivo). El motivo va al log, nunca al cliente."""
    if cliente != os.getenv("CLIENTE_PERMITIDO", "sistema-academico"):
        return False, "cliente_desconocido"
    if not fecha or not firma:
        return False, "cabeceras_incompletas"
    try:
        desfase = abs((ahora or time.time()) - int(fecha))
    except ValueError:
        return False, "fecha_invalida"
    if desfase > VENTANA_S:
        return False, "fuera_de_ventana"
    for secreto in _secretos():
        if hmac.compare_digest(firmar(secreto, fecha, cuerpo), firma):
            return True, "ok"
    return False, "firma_invalida"
