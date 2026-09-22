#!/bin/sh
set -eu

TAILSCALE_IP="${TAILSCALE_IP:-$(sh scripts/tailscale-ip.sh)}"
export TAILSCALE_IP
exec ./node_modules/.bin/vite --host "$TAILSCALE_IP"
