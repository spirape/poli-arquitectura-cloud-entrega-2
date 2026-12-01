"""Publicación en Pub/Sub con el patrón *claim check*.

El mensaje lleva solo el id y el tipo de la novedad; los datos personales se
quedan en Cloud SQL. Así el evento es pequeño (< 1 KB), no expone datos en la
cola ni en la DLQ, y el consumidor siempre lee la versión vigente.
"""
import json
import os

from google.api_core import exceptions as gexc
from google.cloud import pubsub_v1

from errores import ErrorTransitorio
from modelo import VERSION_ESQUEMA

_cliente: pubsub_v1.PublisherClient | None = None


def publicar(id_novedad: str, tipo: str) -> str:
    """Publica y espera la confirmación; devuelve el message_id."""
    global _cliente
    _cliente = _cliente or pubsub_v1.PublisherClient()
    tema = _cliente.topic_path(os.environ["GOOGLE_CLOUD_PROJECT"], os.environ["TEMA_NOVEDADES"])
    datos = json.dumps({"id_novedad": id_novedad, "tipo": tipo}).encode()
    try:
        futuro = _cliente.publish(tema, datos, tipo=tipo, version_esquema=VERSION_ESQUEMA,
                                  origen="sistema-academico")
        return futuro.result(timeout=10)
    except (gexc.GoogleAPICallError, TimeoutError) as e:
        raise ErrorTransitorio(f"pubsub: {e.__class__.__name__}") from e
