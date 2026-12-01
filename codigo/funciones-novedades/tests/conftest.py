"""Pruebas unitarias locales: sin GCP. Se reemplazan Cloud SQL, Pub/Sub y
Workspace por dobles en memoria para probar la lógica de idempotencia, la
clasificación de errores y la firma HMAC."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("HMAC_SECRETO_ACTUAL", "secreto-de-prueba")
os.environ.setdefault("GOOGLE_CLOUD_PROJECT", "pagina-gws-dev")
os.environ.setdefault("TEMA_NOVEDADES", "novedades-academicas")
