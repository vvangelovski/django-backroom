#!/bin/bash
# Takes one copy of the example shop, with one database, through every version of Django
# in order, and does a round of work in a browser on each. Nothing in the copy changes.
#
#   tests_upgrade/journey.sh FOLDER VERSION...
#
# FOLDER has a virtual environment for each version. The last one needs Playwright.
set -u
here=$(cd "$(dirname "$0")/.." && pwd)
envs=$1; shift
shop=$(mktemp -d)
cp -r "$here/examples/shop/." "$shop"; rm -f "$shop/db.sqlite3"
sum() { (cd "$shop" && find . -name '*.py' -not -path '*/__pycache__/*' | sort | xargs sha256sum | sha256sum | cut -c1-12); }
export PYTHONPATH="$here/src:$shop" DJANGO_SETTINGS_MODULE=config.settings PYTHONDONTWRITEBYTECODE=1
walker=$envs/${!#}/bin/python port=8765 failed=0 first=1
echo "code: $(sum)"
for version in "$@"; do
  python=$envs/$version/bin/python
  echo "Django $("$python" -m django --version)"
  log=$shop/$version.log
  "$python" -m django migrate -v0 >"$log" 2>&1 || { cat "$log"; exit 1; }
  if [ $first = 1 ]; then
    "$python" -m django seed_shop >>"$log" 2>&1
    "$python" -m django shell -c "from django.contrib.auth.models import User; User.objects.create_superuser('root', '', 'pw')" >>"$log" 2>&1
    first=0
  fi
  "$python" -m django runserver --noreload $port >>"$log" 2>&1 &
  server=$!
  for _ in $(seq 50); do curl -s -o /dev/null --noproxy '*' localhost:$port/admin/ && break; sleep .2; done
  if env -u DJANGO_SETTINGS_MODULE "$walker" "$here/tests_upgrade/walk.py" http://localhost:$port "$version"; then echo "  works"; else echo "  FAILED, see $log"; failed=1; fi
  kill $server; wait $server 2>/dev/null
done
echo "code: $(sum)"
exit $failed
