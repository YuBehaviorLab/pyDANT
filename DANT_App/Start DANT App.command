#!/bin/zsh
set -eu
cd "$(dirname "$0")"
if /usr/bin/curl -fsS --max-time 1 http://127.0.0.1:8771/ 2>/dev/null | /usr/bin/grep -q 'DANT · Run pyDANT'; then
  /usr/bin/open http://127.0.0.1:8771/
  exit 0
fi
if [[ ! -x .venv/bin/python ]]; then
  if [[ -x /opt/anaconda3/bin/python ]]; then
    /opt/anaconda3/bin/python -m venv .venv
  else
    python3 -m venv .venv
  fi
fi
if ! .venv/bin/python -B -c 'import numpy, pandas, scipy, sklearn, matplotlib, hdbscan, h5py, hjson, tqdm, ipykernel, PIL' 2>/dev/null; then
  .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python -B -u app.py --port 8771
