"""Focused Step 12a review. Only the three specified recordings per candidate are addressable."""

import csv
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from threading import RLock

import numpy as np
import pandas as pd

from audit import stamp
from features import Bank, choose_config
from model import LAG, PREFERENCE, SHIFTS, shared_correlations, standard
from probe import project_cache
from waveform_windows import METHOD, Windows
from sources import required, catalog

ABC = "ABC"
PAIRS = ("AB", "AC", "BC")
KEYS = ("RatName", "ClusterID", "UnitID_A", "UnitID_B", "UnitID_C")
FIELDS = (*KEYS, "Decision", "DecidedUTC")
CHOICES = ("Pending", "Keep", "Hold", "Reject")


def read_rows(content):
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    rows = list(reader)
    required(
        rows and all(None not in r and None not in r.values() for r in rows), "Incomplete Step 12a CSV"
    )
    return rows


def number(s):
    if not s:
        return None
    value = float(s)
    required(np.isfinite(value), "Nonfinite measurement")
    return value


def close_value(expected, actual):
    return (expected is None and not np.isfinite(actual)) or (
        expected is not None and np.isclose(expected, actual, atol=2e-5, rtol=0)
    )


def load_evidence(config, rat, df, rows):
    """Extract just the named units. Recheck the measured features, never refit on three dates."""
    names = {r[f"UnitID_{k}"] for r in rows for k in ABC}
    subset = df.loc[df.UnitName.isin(names)].reset_index(drop=True)
    required(len(subset) == len(names) == 3 * len(rows), f"Repeated or missing UnitID in {rat}")
    with tempfile.TemporaryDirectory(prefix="dant-three-") as temp:
        expanded = rows[0].get("WaveformMethod") == METHOD
        required(all(r.get("WaveformMethod", "") == (METHOD if expanded else "") for r in rows),
                 "Unknown waveform method. Refresh Step 12a.")
        b = Bank(dict(config,windows=expanded), rat + " · M2", subset, Path(temp))
        b.extract(lambda _: None)
    required((b.windows is not None) == expanded, "Missing expanded templates")
    required(b.patches is not None and b.metric == "Corrected XY", "Prepared DANT templates required")
    reference = pd.read_csv(b.ref / "units.csv", usecols=["UnitName", "DANTSession"], dtype=str).set_index(
        "UnitName"
    )
    z = standard(b.acg)
    result = {}
    for r in rows:
        names = [r["UnitID_" + k] for k in ABC]
        idx = [b.index[n] for n in names]
        cluster = r["ClusterID"]
        required(b.alias[cluster] == r["DANT_ID"], "DANT ID changed. Refresh Step 12a.")
        required(len(set(b.shank[idx])) == 1, "Unexpected shank change")
        members, traces, pairs = [], [], []
        if expanded:
            corrected = b.windows.view(idx)
            raw = b.windows.view(idx,raw=True)
        for j, i in enumerate(idx):
            row = b.rows[i]
            required(
                row.ClusterID == cluster
                and row.SessionName == r["Date" + ABC[j]]
                and reference.loc[row.UnitName, "DANTSession"] == r["Session" + ABC[j]],
                f"Wrong date or cluster for {row.UnitName}",
            )
            members.append(
                dict(
                    id=j,
                    date=j,
                    session=r["Session" + ABC[j]],
                    name=row.UnitName,
                    ch=row.Channel,
                    seq=row.NumInChannel,
                    original=cluster,
                    shank=int(b.shank[i]),
                    position=b.probe.positions[i],
                )
            )
            # No call to Bank.trace, which also computes task responses.
            frames = (dict(corrected=corrected[j], raw=raw[j]) if expanded else b.probe.frames(i))
            required(frames and b.probe.positions[i], "Missing probe data for " + row.UnitName)
            traces.append(
                dict(
                    wave=b.wave[i].round(4).tolist(),
                    acg=b.acg[i].round(5).tolist(),
                    sites=frames["corrected"],
                    rawSites=frames["raw"],
                )
            )
        for ab in PAIRS:
            a, c = [ABC.index(letter) for letter in ab]
            i, j = idx[a], idx[c]
            required(i < j, "Step 12a dates must be chronological")
            corr = (b.windows.correlations([i], [j]) if expanded else
                    shared_correlations(np.array([i]), np.array([j]), b.patches))[0]
            best = PREFERENCE[corr[PREFERENCE].argmax()]
            wave, acg, dist = corr[best], z[i] @ z[j], np.linalg.norm(b.xy[i] - b.xy[j])
            for col, actual in zip(("WaveR", "ACGR", "DistanceUm"), (wave, acg, dist)):
                required(
                    close_value(number(r[col + "_" + ab]), actual),
                    f"{rat} {cluster} · {col} changed. Refresh Step 12a before reviewing.",
                )
            ok = np.isfinite(wave)
            pairs.append(
                dict(
                    i=a,
                    j=c,
                    p=number(r["Bayes_" + ab]),
                    reason=r["Reason_" + ab],
                    w=float(wave) if ok else None,
                    zeroR=float(corr[LAG]) if ok else None,
                    shiftB=int(SHIFTS[best]) if ok else None,
                    r=number(r["ACGR_" + ab]),
                    d=number(r["DistanceUm_" + ab]),
                )
            )
        result[cluster] = dict(
            twoWindows=expanded, members=members, traces=traces, pairs=pairs, probe=b.probe.metadata([int(b.shank[idx[0]])])
        )
    return result


@contextmanager
def decision_lock(folder):
    # Exclusive create also serializes saves between two independent launchers.
    lock = folder / ".Step12a.lock"
    try:
        with lock.open("x") as f:
            f.write(str(os.getpid()))
    except FileExistsError as exc:
        raise ValueError("Another save is in progress. Retry after it completes.") from exc
    try:
        yield
    finally:
        lock.unlink()


class ThreeSessions:
    """Read a fixed project manifest and keep decisions separate from whole-chain reviews."""

    def __init__(self, units, runs, folder=None):
        self.units = Path(units).resolve()
        self.runs = Path(runs)
        self.folder = (
            Path(folder)
            if folder
            else self.units.parent.parent.parent / "Results/Fig_M2Ephys_SRTST/Data/Stability"
        )
        self.sessions = self.folder / "Step12a_sessions.csv"
        self.source = self.folder / "Step12a_same_neurons.csv"
        upgraded = self.folder / "Step12a_same_neurons_38.csv"
        if upgraded.is_file():
            self.source = upgraded
        self.output = self.folder / "Step12a_decisions.csv"
        self.lock = RLock()
        self.signature = None
        self.evidence = {}

    def available(self):
        return self.source.is_file() and self.sessions.is_file() and self.units.is_file()

    def refresh(self):
        required(self.available(), "Run Step12a_AcrossDayStability.py --mode screen first.")
        key = [(p.stat().st_mtime_ns, p.stat().st_size) for p in (self.sessions, self.source, self.units)]
        if self.signature == key:
            return
        dates, rows = self.sessions.read_bytes(), self.source.read_bytes()
        schedule = {}
        for r in read_rows(dates):
            rat = r["RatName"]
            entries = schedule.setdefault(rat, {})
            pos = r["Position"]
            required(pos in tuple(ABC) and pos not in entries, "Duplicate or unknown session")
            entries[pos] = dict(session=r["DANTSession"], day=r["Date"], offset=int(r["DaysFromA"]))
        for rat, items in schedule.items():
            required(
                set(items) == set(ABC)
                and len({i["session"] for i in items.values()}) == 3
                and items["A"]["day"] < items["B"]["day"] < items["C"]["day"],
                f"{rat} must have exactly three distinct sessions",
            )
        table = {}
        for r in read_rows(rows):
            rat, c = r["RatName"], r["ClusterID"]
            required(
                (rat, c) not in table and rat in schedule and r["Eligible"] == "True",
                "Invalid or repeated Step 12a track",
            )
            for k in ABC:
                d = schedule[rat][k]
                required(
                    r["Date" + k] == d["day"] and r["Session" + k] == d["session"],
                    f"Date outside the selected sessions for {rat} {c}",
                )
            table[rat, c] = r
        required(set(schedule) == {rat for rat, c in table}, "One of the selected rats is missing")
        tables = dict(catalog(self.units))
        self.frames, self.logs = {}, {}
        for rat in schedule:
            title = rat + " · M2"
            df = tables[title]
            # The normal review store is read only. A changed chain must be rechecked in Step 12a.
            fields = ["RatName", "SessionName", "UnitName", "ClusterID"]
            membership = hashlib.sha256(df[fields].to_csv(index=False).encode()).hexdigest()
            folder_id = hashlib.sha256((str(self.units) + title + membership).encode()).hexdigest()[:20]
            self.logs[rat] = (self.runs / "reviews" / folder_id / "decisions.json", membership)
            names = [
                row["UnitID_" + letter]
                for (animal, _), row in table.items()
                if animal == rat
                for letter in ABC
            ]
            self.frames[rat] = df[df.UnitName.isin(names)].reset_index(drop=True)
        self.config = choose_config(
            str(self.units), source="binary", reference=str(project_cache(self.units))
        )
        self.schedule, self.rows = schedule, table
        self.evidence.clear()
        self.site_data = {}
        self.manifest = hashlib.sha256(dates + rows).hexdigest()
        self.signature = key

    def changed(self):
        changed = {key for key, r in self.rows.items() if r["AssignmentIntact"] != "True"}
        for rat, (log, membership) in self.logs.items():
            if not log.exists():
                continue
            state = json.loads(log.read_text())
            required(state["membership"] == membership, "Chain Audit catalog has changed")
            moved = {
                a["unit"]: a["to"]
                for a in state["actions"]
                if a["action"] not in ("review", "approve", "withdraw")
            }
            for key, r in self.rows.items():
                if key[0] == rat and any(moved.get(r["UnitID_" + k], key[1]) != key[1] for k in ABC):
                    changed.add(key)
        return changed

    def decisions(self):
        required(not self.output.is_symlink(), "Use a regular decisions CSV")
        existing = self.output.exists()
        content = self.output.read_bytes() if existing else b""
        version = hashlib.sha256(self.manifest.encode() + content).hexdigest()
        values = {key: ("Pending", "") for key in self.rows}
        if existing:
            seen = set()
            for r in read_rows(content):
                key = (r["RatName"], r["ClusterID"])
                required(
                    set(r) == set(FIELDS)
                    and key in self.rows
                    and key not in seen
                    and all(r[k] == self.rows[key][k] for k in KEYS)
                    and r["Decision"] in CHOICES,
                    "Existing decisions do not match these UnitIDs. Original CSV preserved.",
                )
                seen.add(key)
                values[key] = r["Decision"], r["DecidedUTC"]
            required(seen == set(values), "Incomplete decision file. Original CSV preserved.")
        return version, values

    def listing(self):
        version, values = self.decisions()
        changed = self.changed()
        rows = []
        for key, r in self.rows.items():
            scores = [number(r["Bayes_" + ab]) for ab in PAIRS]
            rows.append(
                dict(
                    rat=key[0],
                    cluster=key[1],
                    local=r["DANT_ID"],
                    scores=scores,
                    units=[r["UnitID_" + k] for k in ABC],
                    decision=values[key][0],
                    time=values[key][1],
                    blocked=key in changed,
                )
            )
        return dict(
            rows=rows,
            schedule={rat: [s[k] for k in ABC] for rat, s in self.schedule.items()},
            path=str(self.output),
            saved=self.output.exists(),
            version=version,
        )

    def write(self, values):
        with tempfile.NamedTemporaryFile(
            "w", dir=self.folder, encoding="utf-8", newline="", delete=False
        ) as f:
            writer = csv.writer(f)
            writer.writerow(FIELDS)
            for key, r in self.rows.items():
                writer.writerow([r[k] for k in KEYS] + list(values[key]))
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name, self.output)

    def call(self, path, q):
        with self.lock:
            self.refresh()
            if path == "three-list":
                return self.listing()
            key = (q["rat"], q["cluster"])
            required(key in self.rows, "Track outside Step 12a")
            rat, c = key
            if path == "three-sites":
                required(self.decisions()[0] == q["version"], "Decisions changed. Reload the page.")
                required(self.evidence.get(rat,{}).get(c,{}).get("twoWindows"), "Inspect the track first")
                k = q["pair"]
                required(type(k) == int and 0 <= k < len(PAIRS), "Invalid pair")
                if rat not in self.site_data:
                    df = self.frames[rat]
                    self.site_data[rat] = (Windows(project_cache(self.units)/rat,df.UnitName.tolist(),
                                                  df.ShankID.to_numpy(float)),
                                           {name:i for i,name in enumerate(df.UnitName)})
                windows, index = self.site_data[rat]
                i,j = [index[self.rows[key]["UnitID_"+letter]] for letter in PAIRS[k]]
                return windows.describe(i,j,q.get("mode","38"),q.get("raw") is True,q.get("full") is True)
            if path == "three-detail":
                required(self.decisions()[0] == q["version"], "Decisions changed. Reload the page.")
                if rat not in self.evidence:
                    rows = [r for (name, _), r in self.rows.items() if name == rat]
                    self.evidence[rat] = load_evidence(self.config, rat, self.frames[rat], rows)
                return self.evidence[rat][c]
            required(path == "three-vote" and q["decision"] in CHOICES, "Unknown three-session action")
            required(rat in self.evidence and c in self.evidence[rat], "Inspect these recordings first")
            # The normal app and the dedicated launcher can both open the same file.
            with decision_lock(self.folder):
                version, values = self.decisions()
                required(
                    version == q["version"], "Decisions changed in another tab. Reload before saving."
                )
                vote = q["decision"]
                required(
                    vote != "Keep" or key not in self.changed(), "The chain changed. Refresh Step 12a."
                )
                values[key] = (vote, stamp() if vote != "Pending" else "")
                self.write(values)
                return self.listing()
