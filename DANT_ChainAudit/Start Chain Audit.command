#!/bin/zsh
set -e
cd "${0:A:h}"
if [[ -x ".venv/bin/python" ]]; then
  py="$PWD/.venv/bin/python"
elif [[ -x /opt/anaconda3/envs/m2fig/bin/python ]]; then
  py=/opt/anaconda3/envs/m2fig/bin/python
else
  py=python3
fi
if /usr/bin/curl -fsS --max-time 1 http://127.0.0.1:8770/ 2>/dev/null | /usr/bin/grep -q 'DANT · Chain Audit'; then
  /usr/bin/open http://127.0.0.1:8770/
  exit 0
fi
exec "$py" -B -u app.py --port 8770
