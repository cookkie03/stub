#!/bin/sh
set -eu

if command -v tailscale >/dev/null 2>&1; then
  candidate="$(tailscale ip -4 2>/dev/null || true)"
  case "$candidate" in 100.*) printf '%s\n' "$candidate"; exit 0 ;; esac
fi

if command -v ip >/dev/null 2>&1; then
  candidate="$(ip -4 -o addr show dev tailscale0 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -n1)"
  case "$candidate" in 100.*) printf '%s\n' "$candidate"; exit 0 ;; esac
fi

candidate="$(ifconfig 2>/dev/null | awk '/inet 100\./ {print $2; exit}')"
case "$candidate" in 100.*) printf '%s\n' "$candidate"; exit 0 ;; esac

echo "No Tailscale IPv4 found. Connect this host to Tailscale first." >&2
exit 1
