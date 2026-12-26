#!/bin/sh
# How many people visited the demo: "stats.sh", or "stats.sh 7" for the last seven days.
set -eu
journalctl --user --unit=backroom-demo --since="${1:-30} days ago" --output=cat --no-pager |
  podman exec -i backroom-demo python -m demo.stats
