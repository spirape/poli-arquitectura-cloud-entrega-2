#!/usr/bin/env bash
# Envía una novedad firmada a la API interna, como lo haría el sistema académico.
# Se ejecuta desde un equipo de la red on-prem (192.168.10.0/24) o desde el
# bastión (vía IAP). El secreto se lee de Secret Manager en el momento; no se
# guarda en disco ni en el historial.
#
# Uso: ./enviar_novedad.sh archivo.json [ambiente]
set -euo pipefail
ARCHIVO="${1:?archivo JSON con la novedad}"
AMBIENTE="${2:-dev}"
URL="https://api-novedades.${AMBIENTE}.polinatacion.test.co/v1/novedades"   # resuelve a 10.20.0.10 en dev

SECRETO="$(gcloud secrets versions access latest --secret=hmac-academico-actual \
           --project="pagina-gws-${AMBIENTE}")"
FECHA="$(date +%s)"
CUERPO="$(jq -c . "$ARCHIVO")"                                   # cuerpo canónico, una línea
FIRMA="$(printf '%s.%s' "$FECHA" "$CUERPO" | openssl dgst -sha256 -hmac "$SECRETO" -hex | awk '{print $NF}')"

curl -sS -i -X POST "$URL" \
  -H "Content-Type: application/json" \
  -H "X-Poli-Cliente: sistema-academico" \
  -H "X-Poli-Fecha: ${FECHA}" \
  -H "X-Poli-Firma: ${FIRMA}" \
  --data-raw "$CUERPO"
