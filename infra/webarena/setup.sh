#!/usr/bin/env bash
# Create one zone-authorized tunnel without granting the connector DNS access or replacing existing records.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
mkdir -p .private/{cloud,auth,edge}
image=cloudflare/cloudflared@sha256:cfe98613e211b393c5dd7dfd7adc4d302a16d87d7601b5f193edf343cc1e0254
tunnel() {
  docker run --rm --user "$(id -u):$(id -g)" -e HOME=/identity \
    -v "$PWD/.private/cloud:/identity" -v "$PWD/.private/edge:/edge" "$image" tunnel "$@"
}
name=browserwars-webarena
host=webarena.oyabrowser.com
if [[ ! -s .private/edge/tunnel.json || ! -f .private/edge/routed ]]; then
  [[ -s .private/cloud/.cloudflared/cert.pem ]] || tunnel login
  [[ -s .private/edge/tunnel.json ]] || tunnel create --credentials-file /edge/tunnel.json "$name"
  tunnel route dns "$name" "$host"
  touch .private/edge/routed
fi
python3 - <<'PY'
import json, pathlib, secrets, uuid
edge = pathlib.Path(".private/edge")
identifier = uuid.UUID(json.loads((edge / "tunnel.json").read_text())["TunnelID"])
(edge / "config.yml").write_text(f"""tunnel: {identifier}
credentials-file: /etc/edge/tunnel.json
ingress:
  - hostname: webarena.oyabrowser.com
    service: http://gateway:8080
  - service: http_status:404
""")
password = pathlib.Path(".private/auth/password")
if not password.exists():
    password.write_text(secrets.token_hex(32))
PY
