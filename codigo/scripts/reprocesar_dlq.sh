#!/usr/bin/env bash
# Runbook: reprocesa los mensajes de la DLQ después de corregir la causa.
# Toma hasta 20 mensajes, los muestra y, si se confirma, los vuelve a publicar
# en el tema principal y los confirma (ack) en la DLQ. Si no se confirma, los
# mensajes vuelven a estar disponibles al vencer el ack deadline (60 s).
# La idempotencia del consumidor hace seguro el reintento.
set -euo pipefail
PROYECTO="pagina-gws-${1:-dev}"
SUB="novedades-academicas-dlq-revision"
TEMA="novedades-academicas"

LOTE="$(gcloud pubsub subscriptions pull "$SUB" --project="$PROYECTO" --limit=20 --format=json)"
jq -r '.[] | [.message.messageId, (.message.data | @base64d), .message.attributes.tipo] | @tsv' <<<"$LOTE"

read -r -p "¿Reprocesar estos mensajes? (s/N) " R
[[ "$R" == "s" ]] || exit 0
jq -c '.[]' <<<"$LOTE" | while read -r m; do
  DATOS="$(jq -r '.message.data | @base64d' <<<"$m")"
  TIPO="$(jq -r '.message.attributes.tipo' <<<"$m")"
  gcloud pubsub topics publish "$TEMA" --project="$PROYECTO" --message="$DATOS" \
    --attribute="tipo=${TIPO},version_esquema=1,origen=reproceso-dlq"
  gcloud pubsub subscriptions ack "$SUB" --project="$PROYECTO" --ack-ids="$(jq -r '.ackId' <<<"$m")"
done
