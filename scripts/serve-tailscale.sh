#!/bin/sh
# Expose Curator on the tailnet only (D019). Idempotent: re-running converges to the same config.
# Primary: https://curator.your-tailnet.ts.net (svc:curator). Fallback: https://debian.your-tailnet.ts.net:8790.
set -eu
TARGET="http://127.0.0.1:${CURATOR_HOST_PORT:-8090}"
MODE="${1:-auto}"

serve_service() {
  tailscale serve --service=svc:curator --https=443 --bg --yes "$TARGET"
}
serve_fallback() {
  tailscale serve --https=8790 --bg --yes "$TARGET"
}

case "$MODE" in
  service) serve_service ;;
  fallback) serve_fallback ;;
  auto)
    if ! serve_service; then
      echo "svc:curator non disponibile (serve l'approvazione H3 nella console admin): uso il fallback :8790" >&2
      serve_fallback
    fi
    ;;
  *) echo "uso: $0 [auto|service|fallback]" >&2; exit 2 ;;
esac
# Never Funnel for Curator.
# `funnel status` also lists tailnet-only entries; public ones are tagged "(Funnel on)".
if tailscale funnel status 2>/dev/null | grep -E 'curator|:8790' | grep -qi 'funnel on'; then
  echo "ERRORE: Curator risulta esposto via Funnel" >&2
  exit 1
fi
tailscale serve status | grep -A1 -e 'curator' -e ':8790' || true
