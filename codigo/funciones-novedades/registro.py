"""Logs estructurados en JSON para Cloud Logging.

Cloud Run envía a Cloud Logging cada línea que la función escribe en stdout.
Si la línea es un objeto JSON, Logging interpreta campos especiales:
``severity``, ``message``, ``logging.googleapis.com/trace`` y
``logging.googleapis.com/labels``; el resto queda en ``jsonPayload`` y se puede
filtrar y convertir en métricas basadas en logs.

Regla de privacidad (Ley 1581 de 2012): nunca se registran nombres, correos ni
documentos en claro; solo el id de la novedad y un hash corto del documento.
"""
import hashlib
import json
import os
import sys
import time

PROYECTO = os.getenv("GOOGLE_CLOUD_PROJECT", "local")
SERVICIO = os.getenv("K_SERVICE", "local")          # lo define Cloud Run
REVISION = os.getenv("K_REVISION", "local")


def huella(documento: str) -> str:
    """Hash corto e irreversible del documento, para correlacionar sin exponerlo."""
    sal = os.getenv("SAL_HUELLA", "")
    return hashlib.sha256((sal + documento).encode()).hexdigest()[:12]


def traza_desde_cabecera(cabecera: str | None) -> str | None:
    """Convierte X-Cloud-Trace-Context en el formato que espera Cloud Logging."""
    if not cabecera:
        return None
    id_traza = cabecera.split("/")[0]
    return f"projects/{PROYECTO}/traces/{id_traza}"


def log(severidad: str, evento: str, mensaje: str, traza: str | None = None, **campos):
    """Escribe una entrada JSON por línea. ``evento`` es un nombre estable
    (p. ej. ``novedad.recibida``) que usan las métricas basadas en logs."""
    entrada = {
        "severity": severidad,
        "message": mensaje,
        "evento": evento,
        "servicio": SERVICIO,
        "revision": REVISION,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "logging.googleapis.com/labels": {"flujo": "novedades", "evento": evento},
        **campos,
    }
    if traza:
        entrada["logging.googleapis.com/trace"] = traza
    print(json.dumps(entrada, ensure_ascii=False, default=str), file=sys.stdout, flush=True)
