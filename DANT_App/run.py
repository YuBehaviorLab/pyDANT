"""Replay this snapshot into a new sibling directory using the selected interpreter."""

from datetime import datetime
from hashlib import sha256
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
from uuid import uuid4

FILES = ("pipeline.py", "arrays.py", "benchmark.py", "matwriter.py", "run.py")


def allocate(parent, rat):
    run = parent / f"{rat}_{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:6]}"
    run.mkdir(parents=True, exist_ok=False)
    return run


def start(directory):
    env = os.environ.copy()
    env.update(
        MPLBACKEND="Agg",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
        PYTHONHASHSEED="0",
    )
    env.pop("PYTHONPATH", None)
    with (directory / "run.log").open("w") as log:
        return subprocess.Popen(
            [sys.executable, "-B", "-u", "pipeline.py"],
            cwd=directory,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )


def replay(source):
    cfg = json.loads((source / "config.json").read_text(encoding="utf8"))
    for rel, expected in cfg["source_hashes"].items():
        if sha256((source / rel).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Snapshot has changed. Check {rel}")
    target = allocate(source.parent, cfg["rat"])
    print(f"New run in {target}", flush=True)
    for filename in (*FILES, "config.json", "run.ipynb", "requirements.txt", "environment.json"):
        shutil.copy2(source / filename, target / filename)
    shutil.copytree(source / "waveform_qc", target / "waveform_qc")
    shutil.copytree(source / "engine", target / "engine")
    if start(target).wait():
        raise RuntimeError(f"Replay failed. See {target/'run.log'}")
    print((target / "status.json").read_text())
    return target


if __name__ == "__main__":
    replay(Path(__file__).resolve().parent)
