#!/bin/sh
# What the container of the shop runs: a fresh database, then the server.
set -eu
python -m django migrate --verbosity 0
python -m django seed_shop
python -m django create_demo_user
# One process, because the long job in shop/work.py runs in it, and SQLite has one writer.
# The tunnel runs as another user, so the socket has to be open to all in the container.
exec gunicorn demo.wsgi --bind unix:/socket/web.sock --umask 0 --threads 12 --timeout 60 \
  --no-control-socket
