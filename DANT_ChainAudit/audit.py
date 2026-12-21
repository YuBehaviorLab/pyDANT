"""A reversible overlay for one animal and region. The source ClusterID is immutable."""

import csv
from datetime import datetime, timezone
import json
import os
import tempfile
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd
from model import LAG, Model, WEAK
from features import Bank
from consistency import analyze, HIGH, SUPPORT, COVERAGE
from itertools import combinations
from sources import required


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def audit_date(action):
    """Preserve the local calendar date of the audit. Older actions store only UTC."""
    return (
        action.get("audit_date") or datetime.fromisoformat(action["at"]).astimezone().date().isoformat()
    )


def save_json(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf8") as fp:
        json.dump(value, fp, allow_nan=False, indent=2)
        fp.flush()
        os.fsync(fp.fileno())
    os.replace(fp.name, path)


def low(pair):
    return pair["p"] is not None and pair["p"] < WEAK


class Audit:
    def __init__(self, cfg, title, df, out, progress):
        self.b = b = Bank(cfg, title, df, out)
        b.extract(progress)
        self.model = Model(b, progress)
        self.folder = out / "reviews" / b.folder_id
        self.log = self.folder / "decisions.json"
        self.state = self.read()
        self.rebuild()

    def read(self):
        if not self.log.exists():
            return dict(membership=self.b.membership, version="initial", actions=[])
        state = json.loads(self.log.read_text())
        required(
            state["membership"] == self.b.membership, "Review history belongs to a different catalog"
        )
        return state

    def fresh(self, rev):
        required(
            rev == self.read()["version"] == self.state["version"],
            "Decisions changed in another tab. Reopen this animal before editing.",
        )

    def rebuild(self):
        b = self.b
        self.assign = b.tracks.tolist()
        self.review = {}
        self.approvals = {}
        for rec in self.state["actions"]:
            src, dst = rec["from"], rec["to"]
            if rec["action"] == "review":
                self.review[dst] = rec
            elif rec["action"] in {"approve", "withdraw"}:
                i, j = sorted((b.index[rec["unit"]], b.index[rec["other"]]))
                key = (dst, i, j)
                if rec["action"] == "approve":
                    self.approvals[key] = rec
                else:
                    self.approvals.pop(key, None)
            else:
                i = b.index[rec["unit"]]
                required(self.assign[i] == src, "Invalid review sequence")
                # A moved endpoint or a new member inserted between endpoints breaks
                # the link. An unrelated edit should leave all other checks intact.
                for key in list(self.approvals):
                    track, left, right = key
                    dates = (b.date[left], b.date[right])
                    if i in (left, right) or (track == dst and min(dates) <= b.date[i] <= max(dates)):
                        del self.approvals[key]
                self.assign[i] = dst
                self.review.pop(src, None)
                self.review.pop(dst, None)
        self.members = defaultdict(list)
        for i, t in enumerate(self.assign):
            if t:
                self.members[t].append(i)
        self.links = {}
        self.checks = getattr(self, "checks", {})
        self.summary = []
        for t, orig in self.model.original.items():
            ids = self.members.get(t, [])
            ids.sort(key=lambda i: b.date[i])
            key = tuple(ids)
            if self.checks.get(t, (None,))[0] != key:
                self.checks[t] = (key, analyze(self.model, ids))
            check = self.checks[t][1]
            links = [self.link(t, i, j) for i, j in zip(ids, ids[1:])]
            self.links[t] = links
            n = len(ids)
            days = b.date[ids]
            conflicts = n - len(set(days))
            gaps = int(days[-1] - days[0] + 1 - n + conflicts) if n else 0
            self.summary.append(
                dict(
                    track=t,
                    outliers=sum(row["outlier"] for row in check["rows"]),
                    isolated=sum(row["isolated"] for row in check["rows"]),
                    groups=len(check["conflicts"]),
                    local=b.alias.get(t, ""),
                    n=n,
                    weak=sum(map(low, links)),
                    unknown=sum(v["p"] is None for v in links),
                    gaps=gaps,
                    conflicts=conflicts,
                    worst=min((v["p"] for v in links if v["p"] is not None), default=None),
                    reviewed=t in self.review,
                    reviewedOn=audit_date(self.review[t]) if t in self.review else "",
                    approved=sum(bool(x["approvedOn"]) for x in links),
                    edited=set(orig) != set(ids),
                    start=b.days[days[0]] if n else "",
                    end=b.days[days[-1]] if n else "",
                )
            )

    def link(self, track, i, j):
        action = self.approvals.get((track, min(i, j), max(i, j)))
        return dict(
            self.model.pair(i, j),
            approvedOn=audit_date(action) if action else "",
            approvedAt=action["at"] if action else "",
        )

    def overview(self):
        b = self.b
        return dict(
            title=b.title,
            tracks=self.summary,
            sessions=b.days,
            sessionInfo=b.session_info,
            recordings=len(b.df),
            unassigned=self.assign.count(None),
            source=b.cfg["source"],
            metric=b.metric,
            method=b.method,
            twoWindows=b.windows is not None,
            scope=b.scope,
            training=self.model.totals,
            psthTraining=self.model.training,
            models=len(self.model.models),
            cut=WEAK,
            log=str(self.log),
            version=self.state["version"],
            actions=self.state["actions"],
            warning=(
                "No depth or shank for some units. Unscored comparisons need visual review."
                if not self.model.ok.all()
                else ""
            ),
        )

    def unit(self, i):
        b = self.b
        return dict(
            id=int(i),
            name=b.names[i],
            date=int(b.date[i]),
            track=self.assign[i],
            original=str(b.tracks[i]),
            ch=getattr(b.rows[i], "Channel", ""),
            seq=getattr(b.rows[i], "NumInChannel", ""),
            position=b.probe.positions[i],
            shank=float(b.shank[i]) if np.isfinite(b.shank[i]) else None,
            depth=getattr(b.rows[i], "Depth", ""),
        )

    def history(self, t):
        ids = self.members.get(t, [])
        return [
            dict(**self.unit(i), prev=self.links[t][k - 1] if k else None) for k, i in enumerate(ids)
        ]

    def discover(self, version, window):
        self.fresh(version)
        required(1 <= window <= len(self.b.days), "Invalid window")
        rows = self.model.strongest(self.members, window)
        for r in rows:
            i = r["unit"]
            r.update(name=self.b.names[i], donor=self.assign[i], reviewed=r["track"] in self.review)
        return rows

    def locate(self, text):
        q = text.strip().casefold()
        keys = []
        for i, name in enumerate(self.b.names):
            if q and q in name.casefold():
                keys.append(self.assign[i] or str(self.b.tracks[i]))
        return sorted(set(keys))

    def detail(self, t, window):
        b = self.b
        required(t in self.model.original, "Unknown cluster")
        required(window > 0, "Invalid search window")
        window = min(window, len(b.days))
        ids = self.members.get(t, [])
        rows = self.history(t)
        for row in rows:
            i = row["id"]
            row["peak"] = b.wave[i].round(4).tolist() if np.isfinite(b.wave[i]).all() else []
            row["acg"] = b.acg[i].reshape(75, 4).mean(1).round(4).tolist()
        # A candidate outlier needs two weak links and support across the gap.
        self.model.prime(zip(ids, ids[2:]))
        for k in range(1, len(ids) - 1):
            bridge = self.model.pair(ids[k - 1], ids[k + 1])
            rows[k]["bridge"] = bridge
            rows[k]["suspect"] = (
                low(rows[k]["prev"]) and low(rows[k + 1]["prev"]) and (bridge["p"] or 0) > 0.90
            )
        slots = []
        target = set(b.date[ids])
        for day, kind, anchors, ix in self.model.scan(ids, window) if ids else []:
            options = []
            for i in ix:
                scores = [dict(**self.model.pair(i, a), anchor=a) for a in anchors]
                p = (
                    min((x["p"] for x in scores), default=None)
                    if all(x["p"] is not None for x in scores)
                    else None
                )
                other = self.members.get(self.assign[i], [])
                overlap = target.intersection(b.date[other])
                options.append(
                    dict(**self.unit(i), comp=scores, support=p, donorN=len(other), overlap=len(overlap))
                )
            options.sort(
                key=lambda q: (
                    q["support"] is None,
                    -(q["support"] or 0),
                    -max(v["p"] or 0 for v in q["comp"]),
                    min((v["d"] for v in q["comp"] if v["d"] is not None), default=1e9),
                )
            )
            slots.append(dict(day=int(day), kind=kind, options=options))
        return dict(
            track=t,
            members=rows,
            check=self.checks[t][1],
            probe=b.probe.metadata(b.shank[ids]),
            slots=slots,
            note=self.review.get(t, {}).get("note", ""),
            detached=[self.unit(i) for i in self.model.original[t] if self.assign[i] != t],
        )

    def compare(self, i, j):
        required(
            min(i, j) >= 0 and max(i, j) < len(self.b.names) and i != j,
            "Select distinct valid recordings",
        )
        self.model.prime([(i, j)])
        comp = self.link(self.assign[i], i, j)
        if self.b.date[i] == self.b.date[j]:
            comp = dict(comp, p=None, reason="Same session")
        return dict(
            left=self.b.trace(i),
            right=self.b.trace(j),
            pair=comp,
            donor=self.history(self.assign[j]) if self.assign[i] != self.assign[j] else [],
        )

    def change(self, req):
        self.fresh(req["version"])
        acts = self.state["actions"].copy()
        op = req["op"]
        if op == "undo":
            required(acts, "Nothing to undo")
            acts.pop()
        else:
            t = req["track"]
            required(t in self.model.original, "Unknown cluster")
            rec = {
                "at": stamp(),
                "action": op,
                "note": str(req.get("note", "")).strip()[:1500],
                "unit": "",
                "from": None,
                "to": t,
                "source": self.b.cfg["source"],
                "method": self.b.method,
            }
            rec["audit_date"] = audit_date(rec)
            if op in ("approve", "withdraw"):
                i = self.b.index[req["unit"]]
                j = self.b.index[req["other"]]
                ids = self.members.get(t, [])
                required(
                    i in ids and j in ids and abs(ids.index(i) - ids.index(j)) == 1,
                    "Select adjacent members of this chain",
                )
                required(
                    self.b.date[i] != self.b.date[j], "Cannot approve two recordings in one session"
                )
                active = (t, min(i, j), max(i, j)) in self.approvals
                required(active == (op == "withdraw"), "This link's approval has changed")
                rec.update(unit=self.b.names[i], other=self.b.names[j], **{"from": t})
            elif op == "review":
                required(self.members.get(t), "Cannot mark an empty cluster reviewed")
                ids = self.members[t]
                required(
                    len(set(self.b.date[ids])) == len(ids),
                    "Resolve duplicate sessions before marking reviewed",
                )
            else:
                i = self.b.index[req["unit"]]
                src = self.assign[i]
                rec.update(unit=self.b.names[i])
                rec["from"] = src
                if op == "detach":
                    required(src == t, "This unit has already moved")
                    rec["to"] = None
                elif op == "move":
                    required(src != t and src == req["donor"], "Donor has changed")
                    days = self.b.date[self.members[t]]
                    required(
                        self.b.date[i] not in days,
                        "This cluster already has a recording in that session",
                    )
                    shank = self.b.shank[i]
                    target = self.b.shank[self.members[t] or self.model.original[t]]
                    if np.isfinite(shank):
                        required(
                            all(v == shank for v in target if np.isfinite(v)),
                            "Cannot transfer between different shanks",
                        )
                    required(req.get("confirmed") is True, "Confirm the source and destination")
                else:
                    raise ValueError("Unknown edit")
            acts.append(rec)
        value = dict(membership=self.b.membership, version=uuid4().hex, actions=acts)
        save_json(self.log, value)
        self.state = value
        self.rebuild()
        return self.overview()

    def export(self, version):
        self.fresh(version)
        b = self.b
        target = (
            self.folder / "exports" / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:5])
        )
        directory = target.with_name("." + target.name + ".tmp")
        directory.mkdir(parents=True, exist_ok=False)
        df = b.df.copy()
        df["AuditedClusterID"] = self.assign
        df["AssignmentStatus"] = [
            "Detached" if not t else "Moved" if t != o else "Original"
            for t, o in zip(self.assign, b.tracks)
        ]
        df["ClusterReviewed"] = [t in self.review for t in self.assign]
        df["ClusterReviewDate"] = [
            audit_date(self.review[t]) if t in self.review else "" for t in self.assign
        ]
        df.to_csv(directory / "Assignments.csv", index=False)
        with (directory / "Actions.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "at",
                    "action",
                    "unit",
                    "from",
                    "to",
                    "source",
                    "method",
                    "note",
                    "other",
                    "audit_date",
                ],
            )
            writer.writeheader()
            for record in self.state["actions"]:
                note = record["note"]
                writer.writerow(
                    dict(
                        record,
                        audit_date=audit_date(record),
                        note="'" + note if note.lstrip().startswith(("=", "-", "+", "@")) else note,
                    )
                )
        with (directory / "AllPairs.csv").open("w", newline="", encoding="utf-8") as pairs, (
            directory / "MemberSupport.csv"
        ).open("w", newline="", encoding="utf-8") as support:
            pw, sw = csv.writer(pairs), csv.writer(support)
            pw.writerow(
                [
                    "ClusterID",
                    "UnitA",
                    "UnitB",
                    "SessionGap",
                    "WaveR",
                    "AcgR",
                    "Distance_um",
                    "BayesScore",
                    "UnscoredReason",
                    "WaveformMethod", "WaveR_A", "WaveR_B", "Sites_A", "Sites_B",
                    "Coverage_A", "Coverage_B", "ShiftB_samples",
                ]
            )
            fields = [
                "total",
                "scored",
                "weak",
                "strong",
                "median",
                "peerMedian",
                "peerCount",
                "isolated",
                "outlier",
            ]
            sw.writerow(["ClusterID", "UnitName", *fields, "GroupConflicts"])
            for t, ids in self.members.items():
                check = self.checks[t][1]
                for i, row in zip(ids, check["rows"]):
                    sw.writerow([t, b.names[i], *[row[k] for k in fields], len(check["conflicts"])])
                for i, j in combinations(ids, 2):
                    pair = self.model.pair(i, j)
                    detail = [None] * 6
                    if b.windows is not None and b.shank[i] == b.shank[j]:
                        w = b.windows.pair(i,j)
                        detail = [w["a"], w["b"], *w["counts"], *w["energy"]]
                    pw.writerow(
                        [
                            t,
                            b.names[i],
                            b.names[j],
                            b.date[j] - b.date[i],
                            *[pair[k] for k in ("w", "r", "d", "p", "reason")],
                            b.method, *detail, pair["shiftB"],
                        ]
                    )
        records = []
        for t, ids in self.members.items():
            for a, c, val in zip(ids, ids[1:], self.links[t]):
                records.append(
                    [
                        t,
                        b.names[a],
                        b.names[c],
                        b.date[c] - b.date[a] - 1,
                        val["w"],
                        val["r"],
                        val["d"],
                        val["p"] if b.date[c] != b.date[a] else None,
                        val["reason"] if b.date[c] != b.date[a] else "Same session",
                        val["zeroR"],
                        val["shiftB"],
                        bool(val["approvedOn"]),
                        val["approvedOn"],
                        val["approvedAt"],
                    ]
                )
        pd.DataFrame(
            records,
            columns=[
                "ClusterID",
                "UnitA",
                "UnitB",
                "InterveningSessions",
                "WaveR",
                "AcgR",
                "Distance_um",
                "BayesScore",
                "UnscoredReason",
                "WaveRZeroLag",
                "ShiftB_samples",
                "Approved",
                "ApprovalDate",
                "ApprovedAtUTC",
            ],
        ).to_csv(directory / "Links.csv", index=False)
        save_json(
            directory / "Audit.json",
            dict(
                self.state,
                config=b.cfg,
                group=b.title,
                metric=b.metric,
                method=b.method,
                psthTraining=self.model.training,
                weak_below=WEAK,
                all_pairs=dict(
                    high_above=HIGH, coverage_and_weak_fraction=COVERAGE, complete_support=SUPPORT
                ),
                max_waveform_shift_samples=LAG,
                models={f"{i}-{j}": m for (i, j), m in self.model.models.items()},
            ),
        )
        directory.rename(target)
        return dict(folder=str(target), count=len(df))
