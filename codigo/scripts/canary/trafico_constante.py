#!/usr/bin/env python3
"""Tráfico constante y firmado hacia la ingesta mientras corre el canary, para
que Cloud Monitoring tenga datos por revisión. Corre dentro de la VPC (la
ingesta tiene ingress interno), p. ej. en vm-academico. Datos ficticios.

  export HMAC_SECRETO_ARCHIVO=/ruta/archivo-600   # el valor nunca se imprime
  python3 trafico_constante.py --url https://<ingesta>/v1/novedades --rps 2 --duracion-s 1800

Cada minuto imprime el conteo por código HTTP y p50/p95/p99 vistos por el
cliente. Sale con Ctrl+C. No inventa resultados: imprime lo que recibe.
"""
import argparse
import collections
import hashlib
import hmac
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid


def leer_secreto() -> bytes:
    ruta = os.environ.get("HMAC_SECRETO_ARCHIVO")
    if ruta:
        with open(ruta, "rb") as f:
            return f.read().strip()
    return os.environ["HMAC_SECRETO"].encode()


def enviar(url, secreto, i):
    cuerpo = json.dumps({
        "id_novedad": str(uuid.uuid4()), "tipo": "ALTA", "documento": f"77{i:08d}",
        "nombres": f"Canary{i}", "apellidos": "Prueba Trafico",
        "correo_personal": f"canary{i}@example.com", "sede": f"sede-{i % 8 + 1:02d}",
        "tipo_integrante": ("instructor", "salvavidas", "administrativo", "alumno-alto-rendimiento")[i % 4], "fecha_novedad": time.strftime("%Y-%m-%dT%H:%M:%S-05:00")},
        separators=(",", ":")).encode()
    fecha = str(int(time.time()))
    firma = hmac.new(secreto, fecha.encode() + b"." + cuerpo, hashlib.sha256).hexdigest()
    req = urllib.request.Request(url, data=cuerpo, method="POST", headers={
        "Content-Type": "application/json", "X-Poli-Cliente": "sistema-academico",
        "X-Poli-Fecha": fecha, "X-Poli-Firma": firma})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            codigo = r.status
    except urllib.error.HTTPError as e:
        codigo = e.code
    except Exception:  # noqa: BLE001 - red caída, timeout...
        codigo = 0
    return codigo, (time.perf_counter() - t0) * 1000


def pct(datos, p):
    return datos[min(len(datos) - 1, int(len(datos) * p / 100))] if datos else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--rps", type=float, default=2.0)
    ap.add_argument("--duracion-s", type=int, default=1800)
    a = ap.parse_args()
    secreto = leer_secreto()
    lock, minuto = threading.Lock(), []

    def una(i):
        r = enviar(a.url, secreto, i)
        with lock:
            minuto.append(r)

    fin, i, ultimo = time.time() + a.duracion_s, 0, time.time()
    while time.time() < fin:
        threading.Thread(target=una, args=(i,), daemon=True).start()
        i += 1
        time.sleep(1 / a.rps)
        if time.time() - ultimo >= 60:
            with lock:
                lote, minuto[:] = list(minuto), []
            lat = sorted(ms for _, ms in lote)
            print(json.dumps({"hora": time.strftime("%H:%M:%S"), "codigos": dict(collections.Counter(c for c, _ in lote)),
                              "p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95), "p99_ms": pct(lat, 99)}), flush=True)
            ultimo = time.time()


if __name__ == "__main__":
    main()
