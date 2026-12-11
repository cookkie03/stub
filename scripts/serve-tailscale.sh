#!/bin/sh
# Expose Stub on the tailnet only (D019). Idempotent: re-running converges to the same config.
# Primary: https://stub.your-tailnet.ts.net (svc:stub). Fallback: https://debian.your-tailnet.ts.net:8790.
set -eu
TARGET="http://127.0.0.1:${CURATOR_HOST_PORT:-8090}"
MODE="${1:-auto}"

serve_service() {
  tailscale serve --service=svc:stub --https=443 --bg --yes "$TARGET"
}
serve_fallback() {
  tailscale serve --https=8790 --bg --yes "$TARGET"
}

case "$MODE" in
  service) serve_service ;;
  fallback) serve_fallback ;;
  auto)
    if ! serve_service; then
      echo "svc:stub unavailable (needs the H3 approval in the admin console): using the :8790 fallback" >&2
      serve_fallback
    fi
    ;;
  *) echo "usage: $0 [auto|service|fallback]" >&2; exit 2 ;;
esac
# Never Funnel for Stub.
# `funnel status` also lists tailnet-only entries; public ones are tagged "(Funnel on)".
if tailscale funnel status 2>/dev/null | grep -E 'stub|:8790' | grep -qi 'funnel on'; then
  echo "ERROR: Stub is exposed through Funnel" >&2
  exit 1
fi
tailscale serve status | grep -A1 -e 'stub' -e ':8790' || true
