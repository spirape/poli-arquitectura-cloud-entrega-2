#!/usr/bin/env python3
"""Análisis del canary: compara la revisión nueva con la estable usando las
métricas de Cloud Run en Cloud Monitoring (sin dependencias, solo stdlib).

Guardrails (por defecto; se pueden ajustar por argumento):
  1. Volumen mínimo: la revisión canary recibió al menos --min-solicitudes.
  2. Errores: tasa de 5xx de la canary <= --max-tasa-5xx (1 %).
  3. Latencia: p95 de la canary <= --factor-p95 (1,5) x p95 de la estable,
     y nunca por encima de --p95-absoluto-ms (el umbral del SLO de latencia).

Salida: un resumen JSON en stdout (es la evidencia que se pega en el documento)
y el código de salida 0 = aprobado, 1 = reprobado, 2 = datos insuficientes.

Uso:
  python3 analizar_canary.py --proyecto P --servicio fn-ingesta-novedades \
      --canary fn-ingesta-novedades-00005-abc --estable fn-ingesta-novedades-00004-xyz \
      --ventana-s 300
El token se toma de `gcloud auth print-access-token` (en el pipeline, la
identidad federada sa-github-deploy con roles/monitoring.viewer).
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request

API = "https://monitoring.googleapis.com/v3/projects/{p}/timeSeries"


def _token() -> str:
    return subprocess.run(["gcloud", "auth", "print-access-token"], check=True,
                          capture_output=True, text=True).stdout.strip()


def _consulta(proyecto, filtro, ventana_s, alineador, reductor, agrupar, token):
    fin = time.time()
    params = {
        "filter": filtro,
        "interval.startTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(fin - ventana_s)),
        "interval.endTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(fin)),
        "aggregation.alignmentPeriod": f"{ventana_s}s",
        "aggregation.perSeriesAligner": alineador,
        "aggregation.crossSeriesReducer": reductor,
    }
    consulta = urllib.parse.urlencode(params) + "".join(
        "&" + urllib.parse.urlencode({"aggregation.groupByFields": g}) for g in agrupar)
    req = urllib.request.Request(API.format(p=proyecto) + "?" + consulta,
                                 headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get("timeSeries", [])


def _valor(punto):
    v = punto["value"]
    return float(v.get("int64Value") or v.get("doubleValue") or 0)


def solicitudes_por_revision(proyecto, servicio, ventana_s, token):
    """{revision: {"2xx": n, "4xx": n, "5xx": n, ...}}"""
    filtro = (f'metric.type="run.googleapis.com/request_count" AND resource.type="cloud_run_revision" '
              f'AND resource.labels.service_name="{servicio}"')
    series = _consulta(proyecto, filtro, ventana_s, "ALIGN_DELTA", "REDUCE_SUM",
                       ["resource.label.revision_name", "metric.label.response_code_class"], token)
    datos = {}
    for s in series:
        rev = s["resource"]["labels"]["revision_name"]
        clase = s["metric"]["labels"].get("response_code_class", "?")
        datos.setdefault(rev, {})[clase] = datos.get(rev, {}).get(clase, 0) + sum(map(_valor, s["points"]))
    return datos


def percentil_por_revision(proyecto, servicio, ventana_s, p, token):
    filtro = (f'metric.type="run.googleapis.com/request_latencies" AND resource.type="cloud_run_revision" '
              f'AND resource.labels.service_name="{servicio}"')
    series = _consulta(proyecto, filtro, ventana_s, "ALIGN_DELTA", f"REDUCE_PERCENTILE_{p}",
                       ["resource.label.revision_name"], token)
    return {s["resource"]["labels"]["revision_name"]: max(map(_valor, s["points"])) for s in series}


def evaluar(conteos, p95, canary, estable, a):
    """Lógica de guardrails, separada de la consulta para poder probarla."""
    c = conteos.get(canary, {})
    total = sum(c.values())
    tasa_5xx = (c.get("5xx", 0) / total) if total else None
    p95_c, p95_e = p95.get(canary), p95.get(estable)
    razones = []
    if total < a.min_solicitudes:
        return 2, [f"datos insuficientes: {int(total)} solicitudes en la canary (mínimo {a.min_solicitudes})"]
    if tasa_5xx > a.max_tasa_5xx:
        razones.append(f"tasa 5xx {tasa_5xx:.2%} > {a.max_tasa_5xx:.2%}")
    if p95_c is not None:
        if p95_c > a.p95_absoluto_ms:
            razones.append(f"p95 {p95_c:.0f} ms > {a.p95_absoluto_ms} ms (umbral del SLO)")
        if p95_e and p95_c > a.factor_p95 * p95_e:
            razones.append(f"p95 {p95_c:.0f} ms > {a.factor_p95} x p95 estable ({p95_e:.0f} ms)")
    return (1 if razones else 0), razones


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", required=True)
    ap.add_argument("--servicio", required=True)
    ap.add_argument("--canary", required=True, help="nombre de la revisión nueva")
    ap.add_argument("--estable", required=True, help="nombre de la revisión estable")
    ap.add_argument("--ventana-s", type=int, default=300)
    ap.add_argument("--min-solicitudes", type=int, default=30)
    ap.add_argument("--max-tasa-5xx", type=float, default=0.01)
    ap.add_argument("--factor-p95", type=float, default=1.5)
    ap.add_argument("--p95-absoluto-ms", type=float, default=1000)
    a = ap.parse_args()

    token = _token()
    conteos = solicitudes_por_revision(a.proyecto, a.servicio, a.ventana_s, token)
    p95 = percentil_por_revision(a.proyecto, a.servicio, a.ventana_s, 95, token)
    p99 = percentil_por_revision(a.proyecto, a.servicio, a.ventana_s, 99, token)
    codigo, razones = evaluar(conteos, p95, a.canary, a.estable, a)
    print(json.dumps({
        "servicio": a.servicio, "ventana_s": a.ventana_s,
        "hora_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "revisiones": {r: {"solicitudes": conteos.get(r, {}), "p95_ms": p95.get(r), "p99_ms": p99.get(r)}
                       for r in (a.estable, a.canary)},
        "guardrails": {"min_solicitudes": a.min_solicitudes, "max_tasa_5xx": a.max_tasa_5xx,
                       "factor_p95": a.factor_p95, "p95_absoluto_ms": a.p95_absoluto_ms},
        "resultado": {0: "APROBADO", 1: "REPROBADO", 2: "DATOS_INSUFICIENTES"}[codigo],
        "razones": razones,
    }, ensure_ascii=False, indent=2))
    sys.exit(codigo)


if __name__ == "__main__":
    main()
