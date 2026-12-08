#!/usr/bin/env bash
# Entrega progresiva (canary) de una revisión de Cloud Run con rollback automático.
#
#   canary.sh <servicio> <revision_canary> [pasos]      pasos por defecto: "10 50 100"
#
# Requisitos: la revisión canary ya existe sin tráfico (la crea el pipeline con
# `gcloud run deploy --no-traffic --tag canary`), gcloud autenticado y las
# variables PROYECTO y REGION. Por cada paso:
#   1. mueve el porcentaje indicado a la canary y el resto a la estable;
#   2. espera la ventana de observación (ESPERA_S, por defecto 360 s: 300 s de
#      ventana + el retraso de ingesta de métricas de Cloud Run);
#   3. ejecuta analizar_canary.py; si reprueba (o no hay datos y
#      PERMITIR_SIN_DATOS != 1), devuelve el 100 % a la estable y termina con error.
set -euo pipefail

SERVICIO="$1"; CANARY="$2"; PASOS="${3:-10 50 100}"
: "${PROYECTO:?}" "${REGION:?}"
ESPERA_S="${ESPERA_S:-360}"; VENTANA_S="${VENTANA_S:-300}"
DIR="$(cd "$(dirname "$0")" && pwd)"
SALIDA="${SALIDA:-canary-$(date -u +%Y%m%dT%H%M%SZ)}"; mkdir -p "$SALIDA"
gc() { gcloud --project="$PROYECTO" "$@"; }

# Revisión estable = la que hoy recibe más tráfico y no es la canary.
ESTABLE="$(gc run services describe "$SERVICIO" --region="$REGION" --format=json |
  python3 -c 'import json,sys
d=json.load(sys.stdin); c=sys.argv[1]
t=[x for x in d["status"].get("traffic",[]) if x.get("revisionName") and x["revisionName"]!=c and x.get("percent",0)>0]
print(max(t,key=lambda x:x["percent"])["revisionName"] if t else "")' "$CANARY")"
[ -n "$ESTABLE" ] || { echo "No hay revisión estable con tráfico; nada que comparar."; exit 1; }
echo "Servicio $SERVICIO · estable $ESTABLE · canary $CANARY · pasos: $PASOS" | tee "$SALIDA/resumen.txt"

rollback() {
  echo "ROLLBACK: 100 % a $ESTABLE ($1)" | tee -a "$SALIDA/resumen.txt"
  gc run services update-traffic "$SERVICIO" --region="$REGION" --to-revisions="$ESTABLE=100" --quiet
  gc run services describe "$SERVICIO" --region="$REGION" \
    --format='table(status.traffic[].revisionName,status.traffic[].percent,status.traffic[].tag)' \
    | tee "$SALIDA/trafico-tras-rollback.txt"
  exit 1
}

for P in $PASOS; do
  if [ "$P" -ge 100 ]; then
    gc run services update-traffic "$SERVICIO" --region="$REGION" --to-revisions="$CANARY=100" --quiet
  else
    gc run services update-traffic "$SERVICIO" --region="$REGION" \
      --to-revisions="$CANARY=$P,$ESTABLE=$((100 - P))" --quiet
  fi
  echo "$(date -u +%FT%TZ) tráfico canary=$P %" | tee -a "$SALIDA/resumen.txt"
  gc run services describe "$SERVICIO" --region="$REGION" \
    --format='table(status.traffic[].revisionName,status.traffic[].percent,status.traffic[].tag)' \
    | tee "$SALIDA/trafico-$P.txt"
  [ "$P" -ge 100 ] && break
  sleep "$ESPERA_S"
  set +e
  python3 "$DIR/analizar_canary.py" --proyecto "$PROYECTO" --servicio "$SERVICIO" \
    --canary "$CANARY" --estable "$ESTABLE" --ventana-s "$VENTANA_S" | tee "$SALIDA/analisis-$P.json"
  R=${PIPESTATUS[0]}; set -e
  case "$R" in
    0) echo "Paso $P %: APROBADO" | tee -a "$SALIDA/resumen.txt" ;;
    2) [ "${PERMITIR_SIN_DATOS:-0}" = "1" ] && echo "Paso $P %: sin datos suficientes (permitido)" \
         || rollback "datos insuficientes en el paso $P %" ;;
    *) rollback "guardrails reprobados en el paso $P %" ;;
  esac
done
echo "PROMOVIDA: $CANARY recibe el 100 %" | tee -a "$SALIDA/resumen.txt"
