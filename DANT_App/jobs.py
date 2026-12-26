"""Create a self-contained snapshot of the analysis code for each run."""

from datetime import datetime
import importlib.metadata as packages
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

import hjson
from arrays import required, discover, probe_sessions, common_sites
from pipeline import digest, save
from run import FILES, allocate, start

APP = Path(__file__).resolve().parent
RUNS = APP / "runs"
DEPENDENCIES = "numpy pandas scipy matplotlib h5py hjson hdbscan scikit-learn tqdm joblib threadpoolctl ipykernel Pillow".split()


def engine():
    candidates = [APP.parent, APP.parent / "DANT_code" / "pyDANT", APP.parent / "pyDANT"]
    if os.environ.get("PYDANT_HOME"):
        candidates.insert(0, Path(os.environ["PYDANT_HOME"]).expanduser().resolve())
    for path in candidates:
        if (path / "pyDANT/Runner.py").is_file() and (path / "settings.json").is_file():
            return path
    raise ValueError("Place the pyDANT checkout next to DANT_App or set PYDANT_HOME to its root.")


def lag_default(root, settings=None):
    """Older engines have no selectable lag. Never claim a shift was used there."""
    module = root / "pyDANT/IterativeClustering.py"
    if not module.exists() or "def waveformLagSamples(" not in module.read_text(encoding="utf8"):
        return None
    if settings is None:
        with (root / "settings.json").open() as f:
            settings = hjson.load(f)
    lag = settings["waveformCorrection"].get("max_lag_samples", 2)
    required(type(lag) is int and lag >= 0, "Check max_lag_samples in the pyDANT settings.")
    return lag


def selected_lag(value, default):
    if value is None or value == "":
        return default
    required(default is not None, "This pyDANT checkout does not support lag selection.")
    required(
        type(value) in (int, str) and str(value) in {"0", "1", "2", str(default)},
        "Select a supported waveform lag.",
    )
    return int(value)


def array_list(data):
    folder, rat = data["folder"], data["rat"]
    files = discover(folder)
    required(rat in files and re.fullmatch(r"[\w .-]+", rat), "Select a rat from the folder.")
    return files[rat]


def inspect(data):
    choices = array_list(data)
    dup = [day for day, files in choices.items() if len(files) > 1]
    required(
        not dup, "Duplicate RTarray files found for " + ", ".join(dup) + ". Choose a narrower folder."
    )
    sessions, maps = probe_sessions({k: v[0] for k, v in choices.items()}, data["rat"])
    sites = common_sites(maps)
    return dict(rows=sessions, shanks=sorted({k for m in maps for x, y, k in m}), sites=len(sites))


def notebook(root):
    def cell(kind, value, idx):
        c = dict(cell_type=kind, metadata={}, source=value.splitlines(keepends=True), id=f"step-{idx}")
        if kind == "code":
            c.update(execution_count=None, outputs=[])
        return c

    content = [
        (
            "markdown",
            "# Reproduce the pyDANT run\n\nChoose a kernel matching environment.json. The original RTarrays and any selected CSV files must be accessible. The replay checks file hashes and writes a new sibling folder. Open the notebook in its run directory.",
        ),
        (
            "code",
            "import json, subprocess, sys\nfrom pathlib import Path\nimport pandas as pd\nroot = Path.cwd()\nif not (root / 'config.json').is_file() or not (root/'run.py').is_file():\n    root = Path("
            + repr(str(root))
            + ")\nconfig = json.loads((root/'config.json').read_text())\nprint(root, config['rat'], config['region'], config['engine_commit'])\nprint('Inputs', *config['paths'].values(), sep='\\n')\nprint('Behavior', config['behavior'] or ('RTarray' if config['events'] else 'disabled'))\nprint('Waveform check', config['qc'])\nprint('Waveform lag limit (samples)', config.get('max_lag_samples') if config.get('max_lag_samples') is not None else 'engine default')\nprint('Depth limits', config['low'], config['high'], 'shank', config['shank'])",
        ),
        (
            "markdown",
            "## Inspect the analysis\n\nThe current run includes arrays.py for extraction and event alignment, matwriter.py for MATLAB v7.3, pipeline.py for tracking and exports, and engine/pyDANT for the exact tracking code.",
        ),
        (
            "code",
            "print((root/'settings.json').read_text() if (root/'settings.json').exists() else 'Settings are generated at extraction.')",
        ),
        (
            "markdown",
            "## Replay all steps\n\nThis cell starts a fresh run using this kernel’s interpreter. It can take several minutes.",
        ),
        (
            "code",
            "result = subprocess.run([sys.executable, '-B', str(root/'run.py')], cwd=root, text=True, stdout=subprocess.PIPE, check=True)\nprint(result.stdout)\noutput = Path(result.stdout.splitlines()[0].removeprefix('New run in '))",
        ),
        (
            "markdown",
            "## Check the output\n\nInspect the included and excluded recordings, check duplicate days and compare assignments with the previous run.",
        ),
        (
            "code",
            "units = pd.read_csv(output/'Units.csv')\nassert not units.duplicated(['ClusterID','SessionName']).any()\nprint(pd.read_csv(output/'SessionsUsed.csv')[['date','good','included']])\nif (root/'Units.csv').exists():\n    def groups(path):\n        frame = pd.read_csv(path)\n        return {tuple(sorted(g.UnitName)) for _,g in frame.groupby('ClusterID')}\n    print('Same memberships', groups(root/'Units.csv') == groups(output/'Units.csv'))\nunits.head()",
        ),
    ]
    save(
        root / "run.ipynb",
        dict(
            nbformat=4,
            nbformat_minor=5,
            metadata={"kernelspec": dict(name="python3", display_name="Python 3", language="python")},
            cells=[cell(kind, value, i) for i, (kind, value) in enumerate(content)],
        ),
    )


def configuration(data):
    files = array_list(data)
    days = sorted(set(data["dates"]))
    required(
        len(days) >= 2 and all(day in files and len(files[day]) == 1 for day in days),
        "Choose two or more unique dates.",
    )
    paths = {day: files[day][0] for day in days}
    inputs = list(paths.values())
    for name in paths.values():
        sibling = Path(name).parent / "catgt_Exp_g0" / "chanMap.mat"
        if sibling.exists() and str(sibling) not in inputs:
            inputs.append(str(sibling))

    def csv_file(name):
        value = str(data.get(name, "")).strip()
        if not value:
            return ""
        p = Path(value).expanduser().resolve()
        required(p.is_file() and p.suffix.lower() == ".csv", f"Choose a {name} CSV file.")
        inputs.append(str(p))
        return str(p)

    mode = data.get("mode", "raw")
    required(mode in ("raw", "csv", "off"), "Select a behavior source.")
    behavior = csv_file("behavior") if mode == "csv" else ""
    required(mode != "csv" or behavior, "Choose Behavior.csv or use the RTarrays.")
    reference = csv_file("reference")
    low, high = [float(data[k]) if str(data.get(k, "")).strip() else None for k in ("low", "high")]
    shank = int(data["shank"]) if data.get("shank") else None
    required(low is None or high is None or low <= high, "Reverse the depth limits.")
    root = engine()
    with (root / "settings.json").open() as f:
        settings = hjson.load(f)
    minimum = max(
        settings[section]["n_nearest_channels"] for section in ("spikeLocation", "waveformCorrection")
    )
    qc = data.get("qc", "repair")
    required(qc in ("repair", "check"), "Choose a waveform screening mode.")
    return dict(
        qc=qc,
        max_lag_samples=selected_lag(data.get("max_lag_samples"), lag_default(root, settings)),
        paths=paths,
        inputs=inputs,
        rat=data["rat"],
        region=str(data.get("region", "")).strip(),
        low=low,
        high=high,
        shank=shank,
        ci=bool(data.get("ci", False)),
        seed=0,
        min_sites=minimum,
        behavior=behavior,
        events=mode != "off",
        reference=reference,
    )


def launch(data):
    cfg = configuration(data)
    src = engine()
    versions = {pkg: packages.version(pkg) for pkg in DEPENDENCIES}
    path = Path(data.get("output") or RUNS).expanduser().resolve()
    required(path == RUNS or path.is_dir(), "Choose an existing output folder.")
    required(
        not path.is_relative_to(src) or path.is_relative_to(src / "DANT_App" / "runs"),
        "Keep data out of the pyDANT repository. Choose another folder or use the default ignored runs folder.",
    )
    root = allocate(path, cfg["rat"])
    (root / "engine/pyDANT").mkdir(parents=True)
    (root / "waveform_qc").mkdir()
    for name in ("__init__.py", "touchup.py", "kriging.py", "gallery.py", "viewer.html"):
        shutil.copy2(APP / "waveform_qc" / name, root / "waveform_qc" / name)
    for file in FILES:
        shutil.copy2(APP / file, root / file)
    for file in (src / "pyDANT").glob("*.py"):
        shutil.copy2(file, root / "engine/pyDANT" / file.name)
    for name in ("settings.json", "LICENSE"):
        if (src / name).is_file():
            shutil.copy2(src / name, root / "engine" / name)
    cfg["engine_path"] = str(src)
    cfg["engine_commit"] = "not available"
    if (src / ".git").exists() and shutil.which("git"):
        result = subprocess.run(
            ["git", "-C", str(src), "rev-parse", "HEAD"], text=True, capture_output=True
        )
        if result.returncode == 0:
            cfg["engine_commit"] = result.stdout.strip()
    cfg["created"] = datetime.now().astimezone().isoformat()
    cfg["source_hashes"] = {
        str(p.relative_to(root)): digest(p) for p in sorted(root.rglob("*")) if p.is_file()
    }
    save(root / "config.json", cfg)
    save(
        root / "environment.json",
        dict(
            python=sys.version,
            platform=platform.platform(),
            executable=sys.executable,
            packages=versions,
        ),
    )
    (root / "requirements.txt").write_text("".join(f"{p}=={v}\n" for p, v in versions.items()))
    notebook(root)
    save(root / "status.json", dict(state="running", message="Starting pyDANT"))
    return root, start(root)
