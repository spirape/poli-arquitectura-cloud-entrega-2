#!/usr/bin/env python3
"""Emisor del sistema académico con cola local (store-and-forward).

Retroalimentación de la Entrega 1: si el enlace con la nube cae, las novedades
no se pierden. Cada novedad se escribe primero en una cola en disco (un archivo
JSON por novedad, con su id_novedad = llave de idempotencia) y luego se intenta
enviar. Si el envío falla (red caída, 5xx, 429), queda en la cola y se reintenta
con espera exponencial con jitter. Se borra de la cola solo con 200/202
(o 400, que es un error del dato y va a otra carpeta para revisión).

  python3 emisor_con_cola.py encolar -n 50            # genera 50 novedades ficticias
  python3 emisor_con_cola.py drenar --url https://<ingesta>/v1/novedades --hasta-vaciar
  python3 emisor_con_cola.py estado

El secreto HMAC se lee de HMAC_SECRETO_ARCHIVO (o HMAC_SECRETO); nunca se imprime.
Cada evento se escribe como una línea JSON (es la evidencia que se pega).
"""
import argparse
import hashlib
import hmac
import json
import os
import random
import time
import urllib.error
import urllib.request
import uuid

COLA = os.environ.get("COLA_DIR", os.path.expanduser("~/cola-novedades"))


def evento(nombre, **campos):
    print(json.dumps({"hora": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "evento": nombre, **campos},
                     ensure_ascii=False), flush=True)


def leer_secreto() -> bytes:
    ruta = os.environ.get("HMAC_SECRETO_ARCHIVO")
    if ruta:
        with open(ruta, "rb") as f:
            return f.read().strip()
    return os.environ["HMAC_SECRETO"].encode()


def encolar(n):
    os.makedirs(os.path.join(COLA, "pendientes"), exist_ok=True)
    for i in range(n):
        nov = {"id_novedad": str(uuid.uuid4()), "tipo": "ALTA", "documento": f"55{random.randint(0, 99999999):08d}",
               "nombres": f"Enlace{i}", "apellidos": "Prueba Caida", "correo_personal": f"enlace{i}@example.com",
               "sede": f"sede-{i % 8 + 1:02d}", "tipo_integrante": ("instructor", "salvavidas", "administrativo", "alumno-alto-rendimiento")[i % 4],
               "fecha_novedad": time.strftime("%Y-%m-%dT%H:%M:%S-05:00")}
        tmp = os.path.join(COLA, "pendientes", nov["id_novedad"] + ".tmp")
        with open(tmp, "w") as f:
            json.dump(nov, f)
        os.replace(tmp, tmp[:-4] + ".json")             # escritura atómica
    evento("encoladas", cantidad=n, en_cola=len(pendientes()))


def pendientes():
    d = os.path.join(COLA, "pendientes")
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".json")) if os.path.isdir(d) else []


def enviar(url, secreto, ruta):
    with open(ruta, "rb") as f:
        cuerpo = json.dumps(json.load(f), separators=(",", ":")).encode()
    fecha = str(int(time.time()))                       # se firma en cada intento (ventana de 5 min)
    firma = hmac.new(secreto, fecha.encode() + b"." + cuerpo, hashlib.sha256).hexdigest()
    req = urllib.request.Request(url, data=cuerpo, method="POST", headers={
        "Content-Type": "application/json", "X-Poli-Cliente": "sistema-academico",
        "X-Poli-Fecha": fecha, "X-Poli-Firma": firma})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception as e:  # noqa: BLE001
        return 0, {"error": e.__class__.__name__}


def drenar(url, hasta_vaciar, max_espera_s):
    secreto, espera = leer_secreto(), 1.0
    os.makedirs(os.path.join(COLA, "rechazadas"), exist_ok=True)
    while True:
        lista = pendientes()
        if not lista:
            evento("cola_vacia")
            if hasta_vaciar:
                return
            time.sleep(5)
            continue
        fallo = False
        for ruta in lista:
            codigo, resp = enviar(url, secreto, ruta)
            ident = os.path.basename(ruta)[:-5]
            if codigo in (200, 202):
                os.remove(ruta)
                evento("entregada", id_novedad=ident, http=codigo,
                       duplicada=bool(resp and resp.get("duplicada")), en_cola=len(pendientes()))
                espera = 1.0
            elif codigo == 400:
                os.replace(ruta, os.path.join(COLA, "rechazadas", os.path.basename(ruta)))
                evento("rechazada", id_novedad=ident, http=codigo)
            else:
                evento("fallo_envio", id_novedad=ident, http=codigo, detalle=resp, en_cola=len(lista),
                       reintento_en_s=round(espera, 1))
                fallo = True
                break
        if fallo:
            time.sleep(espera + random.uniform(0, espera / 2))   # backoff exponencial con jitter
            espera = min(espera * 2, max_espera_s)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("encolar"); e.add_argument("-n", type=int, default=20)
    d = sub.add_parser("drenar"); d.add_argument("--url", required=True)
    d.add_argument("--hasta-vaciar", action="store_true"); d.add_argument("--max-espera-s", type=float, default=60)
    sub.add_parser("estado")
    a = ap.parse_args()
    if a.cmd == "encolar":
        encolar(a.n)
    elif a.cmd == "drenar":
        drenar(a.url, a.hasta_vaciar, a.max_espera_s)
    else:
        evento("estado", en_cola=len(pendientes()))


if __name__ == "__main__":
    main()
