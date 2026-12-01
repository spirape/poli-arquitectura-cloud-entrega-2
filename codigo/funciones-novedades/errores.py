"""Clasificación de errores: decide si Pub/Sub debe reintentar o no.

- ErrorTransitorio: la misma novedad puede tener éxito más tarde (429, 5xx,
  tiempo de espera, base de datos no disponible). La función responde 500 y
  Pub/Sub la reentrega con espera exponencial.
- ErrorPermanente: reintentar no cambia el resultado (datos inválidos, unidad
  organizativa inexistente, permiso denegado). La función registra el fallo,
  responde 2xx para confirmar (ack) el mensaje y deja la novedad en FALLIDA.
"""


class ErrorTransitorio(Exception):
    """Fallo recuperable: se debe reintentar."""


class ErrorPermanente(Exception):
    """Fallo no recuperable: no se debe reintentar."""

    def __init__(self, codigo: str, detalle: str):
        super().__init__(f"{codigo}: {detalle}")
        self.codigo = codigo
        self.detalle = detalle
