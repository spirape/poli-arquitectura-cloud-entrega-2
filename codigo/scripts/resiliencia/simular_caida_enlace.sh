#!/usr/bin/env bash
# Simula la caída del enlace on-prem -> nube en la VM que hace de sistema
# académico (vm-academico). Solo afecta a esa VM y es reversible.
#
#   sudo ./simular_caida_enlace.sh cortar     # descarta el HTTPS saliente (TCP 443)
#   sudo ./simular_caida_enlace.sh restaurar  # quita la regla
#   sudo ./simular_caida_enlace.sh estado
#
# Por qué TCP 443 saliente y no una IP: la URL de Cloud Run (vía Acceso privado
# a Google) resuelve a varias IP que cambian; cortar todo el HTTPS de salida
# equivale a perder el túnel. La sesión SSH por IAP (entrada al 22) y el
# servidor de metadatos (80) no se afectan. La regla lleva un comentario para
# borrar solo lo que se creó aquí. Si la VM se reinicia, la regla desaparece.
set -euo pipefail
ACCION="${1:-estado}"; MARCA="poli-caida-enlace"

if command -v iptables >/dev/null 2>&1; then
  case "$ACCION" in
    cortar)    iptables -C OUTPUT -p tcp --dport 443 -m comment --comment "$MARCA" -j DROP 2>/dev/null \
                 || iptables -I OUTPUT -p tcp --dport 443 -m comment --comment "$MARCA" -j DROP ;;
    restaurar) while iptables -D OUTPUT -p tcp --dport 443 -m comment --comment "$MARCA" -j DROP 2>/dev/null; do :; done ;;
    estado)    ;;
    *) echo "uso: $0 cortar|restaurar|estado"; exit 2 ;;
  esac
  echo "$(date -u +%FT%TZ) acción=$ACCION"; iptables -S OUTPUT | grep -- "$MARCA" || echo "sin regla de corte (enlace arriba)"
else
  # Debian 12 sin iptables: nftables nativo, en una tabla propia.
  case "$ACCION" in
    cortar)    nft list table inet "$MARCA" >/dev/null 2>&1 || {
                 nft add table inet "$MARCA"
                 nft add chain inet "$MARCA" salida '{ type filter hook output priority 0; policy accept; }'
                 nft add rule inet "$MARCA" salida tcp dport 443 drop; } ;;
    restaurar) nft delete table inet "$MARCA" 2>/dev/null || true ;;
    estado)    ;;
    *) echo "uso: $0 cortar|restaurar|estado"; exit 2 ;;
  esac
  echo "$(date -u +%FT%TZ) acción=$ACCION"; nft list table inet "$MARCA" 2>/dev/null || echo "sin regla de corte (enlace arriba)"
fi
