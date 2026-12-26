#!/bin/sh
# Builds the demo and starts it, or updates it after a "git pull". Run it as the user that the
# demo is to run as, not as root.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
units=${XDG_CONFIG_HOME:-$HOME/.config}

if [ "$(id -u)" = 0 ]; then
  echo "Run this as a user without special rights, not as root." >&2
  exit 1
fi
# Without this, the demo would stop when you log out.
if ! loginctl enable-linger 2>/dev/null; then
  if [ "$(loginctl show-user "$(id -un)" --property=Linger --value)" != yes ]; then
    echo "Run this first: sudo loginctl enable-linger $(id -un)" >&2
    exit 1
  fi
fi
if ! podman secret inspect backroom-demo-key >/dev/null 2>&1; then
  echo "There's no key for Tailscale yet. See README.md, step 2." >&2
  exit 1
fi
if ! podman secret inspect backroom-demo-salt >/dev/null 2>&1; then
  head -c 32 /dev/urandom | base64 | tr -d '\n' | podman secret create backroom-demo-salt - >/dev/null
fi

podman build --pull=newer -t localhost/backroom-demo -f "$here/Containerfile" "$here/../../../.."

mkdir -p "$units/containers/systemd" "$units/systemd/user" "$HOME/.config/backroom-demo/tunnel"
cp "$here"/*.container "$here"/*.volume "$here"/*.network "$units/containers/systemd/"
cp "$here"/*.service "$here"/*.timer "$units/systemd/user/"
cp "$here/tunnel/serve.json" "$HOME/.config/backroom-demo/tunnel/"
cp "$here/block-private.sh" "$HOME/.config/backroom-demo/"

systemctl --user daemon-reload
systemctl --user restart backroom-demo.service backroom-demo-tunnel.service
systemctl --user enable --now backroom-demo-reset.timer
echo "The demo runs. Its address: podman exec backroom-demo-tunnel tailscale funnel status"
