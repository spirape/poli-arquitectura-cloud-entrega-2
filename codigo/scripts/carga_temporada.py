#!/usr/bin/env python3
"""Prueba de carga que simula el pico de inicio de temporada: N novedades de
ALTA distintas, enviadas con C hilos en paralelo, firmadas igual que el
sistema académico. Solo para dev/qa y con datos ficticios.

Uso (desde el bastión o la red on-prem):
  export HMAC_SECRETO="$(gcloud secrets versions access latest --secret=hmac-academico-actual --project=pagina-gws-dev)"
  python3 carga_temporada.py --url https://api-novedades.dev.polinatacion.test.co/v1/novedades -n 600 -c 20

Imprime el conteo por código HTTP y los percentiles de latencia observados por
el cliente. Los valores reales son los que se pegan en la evidencia; este
script no inventa resultados.
"""
import argparse
import collections
import concurrent.futures as cf
import hashlib
import hmac
import json
import os
import statistics
import time
import urllib.request
import uuid


def enviar(url: str, secreto: bytes, i: int) -> tuple[int, float]:
    cuerpo = json.dumps({
        "id_novedad": str(uuid.uuid4()), "tipo": "ALTA", "documento": f"99{i:08d}",
        "nombres": f"Carga{i}", "apellidos": "Prueba Temporada",
        "correo_personal": f"carga{i}@example.com", "sede": f"sede-{i % 8 + 1:02d}",
        "tipo_integrante": "alumno-alto-rendimiento",
        "fecha_novedad": time.strftime("%Y-%m-%dT%H:%M:%S-05:00")}, separators=(",", ":")).encode()
    fecha = str(int(time.time()))
    firma = hmac.new(secreto, fecha.encode() + b"." + cuerpo, hashlib.sha256).hexdigest()
    req = urllib.request.Request(url, data=cuerpo, method="POST", headers={
        "Content-Type": "application/json", "X-Poli-Cliente": "sistema-academico",
        "X-Poli-Fecha": fecha, "X-Poli-Firma": firma})
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            codigo = r.status
    except urllib.error.HTTPError as e:
        codigo = e.code
    except Exception:  # noqa: BLE001
        codigo = 0
    return codigo, (time.perf_counter() - inicio) * 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("-n", type=int, default=600)
    ap.add_argument("-c", type=int, default=20)
    a = ap.parse_args()
    secreto = os.environ["HMAC_SECRETO"].encode()
    with cf.ThreadPoolExecutor(a.c) as ex:
        resultados = list(ex.map(lambda i: enviar(a.url, secreto, i), range(a.n)))
    codigos = collections.Counter(c for c, _ in resultados)
    lat = sorted(ms for _, ms in resultados)
    q = statistics.quantiles(lat, n=100)
    print("códigos:", dict(codigos))
    print(f"latencia cliente ms  p50={q[49]:.0f}  p95={q[94]:.0f}  p99={q[98]:.0f}  max={lat[-1]:.0f}")


if __name__ == "__main__":
    main()
