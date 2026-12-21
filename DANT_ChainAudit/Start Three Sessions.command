#!/bin/zsh
set -e
cd "${0:A:h}"
if [[ -x ".venv/bin/python" ]]; then
  py="$PWD/.venv/bin/python"
else
  py=python3
fi
if /usr/bin/curl -fsS --max-time 1 http://127.0.0.1:8772/ 2>/dev/null | /usr/bin/grep -q 'DANT · Three sessions'; then
  /usr/bin/open http://127.0.0.1:8772/
  exit 0
fi
exec "$py" -B -u app.py --three-sessions --port 8772
