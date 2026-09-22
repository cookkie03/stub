#!/bin/sh
set -eu

# Vite non ascolta sulla LAN/tailnet: l'unico ingresso e' Tailscale Serve.
tailscale serve --http=8080 --bg --yes http://127.0.0.1:5173
exec ./node_modules/.bin/vite --host 127.0.0.1
