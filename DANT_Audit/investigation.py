"""One pair at a time. Independent of the choice of language model."""
from datetime import datetime, timezone
import hashlib
import json
import re

import measurements as m

QUESTIONS = {
    "pair": "Do these recordings belong to the same neuron? Weigh both sides.",
    "alternatives": "Who is the best match in each direction? Check the strongest rival.",
    "drift": "Could drift, amplitude or time alignment explain the waveform differences?",
    "task": "How do trigger and release responses compare across foreperiods and reaction times?",
    "history": "What does the full recording history show? Check the links and conflicts.",
    "challenge": "Challenge this match. Which alternative best explains the evidence?",
}
LABELS = ["Strong evidence for same neuron", "Probable same neuron", "Uncertain",
          "Probable different neurons", "Strong evidence for different neurons"]
SECTIONS = ["summary", "dant_assignment", "support", "against", "alternatives",
            "functional_dependence", "uncertainty", "next_comparison"]
TOOL_INFO = {
    "compare_recordings": "Compare two named recordings, including a competitor, crossing or same-day conflict. Returns location, multichannel waveforms, drift, screen and same-day coincidences.",
    "compare_activity": "Recompute ACG, ISIs, matched trial counts, RT, event correlations and response changes for two recordings.",
    "inspect_waveform_history": "Read raw and corrected ten-site histories for both original tracks relative to the first recording. No temporal lag.",
}
SETTINGS = dict(gap=3, radius=500, scope="single", tier="likely", needp=True, wf=.9, acg=.5, psth=.5)
MEANING = ("Scores rank pairs. q+ estimates the false discovery rate of a screened set with an add-one "
           "correction. It gives neither an individual identity probability nor a chain error rate. "
           "A missing q+ is unavailable. All judgments require manual review.")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def context(req, max_gap=3):
    graph = {k: req.get("settings", {}).get(k, v) for k, v in SETTINGS.items()}
    if graph["tier"] not in ("strong", "likely", "possible", "custom") or graph["scope"] not in (
            "single", "all", "focus", "overlap"):
        raise ValueError("Unknown analysis filter.")
    if not (type(graph["gap"]) is int and 1 <= graph["gap"] <= max_gap and 0 < graph["radius"] <= 500
            and all(-1 <= graph[k] <= 1 for k in ("wf", "acg", "psth")) and type(graph["needp"]) is bool):
        raise ValueError("Check session gap, distance and correlation limits.")
    view = req.get("view", {})
    if any(not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", str(view.get(k, "default"))) for k in ("wave", "psth")):
        raise ValueError("Unknown signal display.")
    return graph, dict(frame="raw" if view.get("raw") is True else "corrected",
                       aligned=view.get("aligned") is True, wave=view.get("wave", "default"),
                       psth=view.get("psth", "default"))


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class Investigation:
    def __init__(self, rat, request, notify=lambda text: None):
        self.r = rat
        self.i, self.j = [rat.byname[request[k]] for k in ("a", "b")]
        if self.i == self.j:
            raise ValueError("Choose two distinct recordings.")
        self.graph, view = context(request, max(3,len(rat.dates)-1) if getattr(rat, "run", None) else 3)
        self.notify = notify
        self.reviews = [dict(a=v["a"], b=v["b"], decision=v["decision"]) for v in request.get("reviews", [])
                        if v.get("a") in rat.byname and v.get("b") in rat.byname
                        and v.get("decision") in ("Different", "Unsure")]
        self.calls = []
        self.allowed = {request["a"], request["b"]}
        self.record = dict(version=m.VERSION, created=timestamp(), rat=rat.name, pair=[request["a"], request["b"]],
                           signature=rat.meta["signature"], settings=self.graph, view=view,
                           measurement_settings=rat.catalog["settings"], manual_hold_count=len(self.reviews),
                           local_hold_digest=hashlib.sha256(json.dumps(self.reviews, sort_keys=True).encode()).hexdigest(),
                           calls=self.calls, meaning=MEANING, assessment=None, provider=None)
        if getattr(rat, "run", None):
            self.record["screen_run"] = dict(run=rat.run,finished=rat.info["finished"],
                 signature=rat.info["fingerprint"],method=rat.info["method"])
            self.record["meaning"] += (" Scores use the all-session fit. q+ is recalibrated for 1, 2-3 and 4+"
                                      " recording steps separately. A missing observation does not establish MUA.")
        self.baseline = {}

    def _measure(self, name, args, fn):
        self.notify(name.replace("_", " ").capitalize())
        try:
            with m.LOCK:
                data = fn()
                json.dumps(data, allow_nan=False)
        except Exception as exc:
            # Keep filesystem paths, tracebacks and untrusted messages out of tool results.
            data = {"unavailable": f"{name} failed ({type(exc).__name__}). Check this source locally."}
        ref = "E" + str(len(self.calls) + 1)
        self.calls.append(dict(id=ref, tool=name, arguments=args, result=data))
        return data

    def prepare(self):
        r, i, j = self.r, self.i, self.j
        args = dict(first=r.names[i], second=r.names[j])
        self.baseline["pair"] = self._measure("compare_recordings", args, lambda: m.pair(r, i, j))
        self.baseline["activity"] = self._measure("compare_activity", args, lambda: m.activity(r, i, j))
        for label, x, y in [("A", i, j), ("B", j, i)]:
            params = dict(anchor=r.names[x], session=r.units[y]["date"], radius_um=self.graph["radius"])
            ranked = self._measure("rank_from_" + label, params, lambda: m.rank(r, x, y, self.graph["radius"]))
            self.baseline[label] = ranked
            for row in ranked.get("top", []) + [ranked.get("waveform_best")]:
                if row:
                    self.allowed.add(row["unit"])
        chain = self._measure("check_track_links", args, lambda: m.tracks(r, i, j, self.graph, self.reviews))
        self.baseline["tracks"] = chain
        for members in chain.get("original_tracks", {}).values():
            self.allowed.update(members)
        for link in chain.get("joins", []) + chain.get("conflicts", []):
            self.allowed.update([link["a"], link["b"], *link["conflict"]])
        self.record["allowed_recordings"] = sorted(self.allowed)
        panel = m.panel_rows()
        self.record["fig_2e_rows"] = [panel.get(name) for name in self.record["pair"]] if panel is not None else None
        return self.record

    def invoke(self, name, args):
        if name not in TOOL_INFO or not isinstance(args, dict) or set(args) != {"first", "second"}:
            raise ValueError("Unknown tool or arguments.")
        x, y = args["first"], args["second"]
        if x not in self.allowed or y not in self.allowed or x == y:
            raise ValueError("Tool arguments must be distinct members of this case.")
        fn = {"compare_recordings": m.pair, "compare_activity": m.activity,
              "inspect_waveform_history": m.fixed_history}[name]
        r = self.r
        self._measure(name, args, lambda: fn(r, r.byname[x], r.byname[y]))
        return self.calls[-1]

    def local(self, topic):
        if topic not in QUESTIONS:
            raise ValueError("Unknown local question.")
        self.record["question"] = QUESTIONS[topic]
        self.prepare()
        if topic in ("history", "drift", "challenge"):
            self.invoke("inspect_waveform_history", self.calls[0]["arguments"])
        if topic in ("challenge", "alternatives"):
            for side, name, other in [("A", self.r.names[self.i], self.r.names[self.j]),
                                      ("B", self.r.names[self.j], self.r.names[self.i])]:
                rival = next((v for v in self.baseline[side].get("top", []) if v["unit"] != other), None)
                if rival:
                    args = dict(first=name, second=rival["unit"])
                    self.invoke("compare_recordings", args)
                    self.invoke("compare_activity", args)
        return self.record

    def model_input(self):
        # Explicit allowlist. Reviewer votes, source paths and cache files remain local.
        return {k: self.record[k] for k in ("rat", "pair", "settings", "view", "measurement_settings",
                "meaning", "allowed_recordings", "calls", "question", "conversation")}


def validate_assessment(result, calls):
    if set(result) != set(SECTIONS + ["recommendation"]) or result["recommendation"] not in LABELS:
        raise ValueError("Unknown recommendation or missing section.")
    refs = {row["id"] for row in calls}
    for key in SECTIONS:
        section = result[key]
        if not isinstance(section, dict) or set(section) != {"text", "evidence"}:
            raise ValueError("Incomplete assessment.")
        if (not isinstance(section["evidence"], list) or not section["evidence"]
                or not set(section["evidence"]).issubset(refs)):
            raise ValueError("Unknown evidence reference.")
        # The renderer supplies the numbers. Never accept generated numeric claims.
        if not isinstance(section["text"], str) or not section["text"].strip() or re.search(r"[\d%]", section["text"]):
            raise ValueError("The model included an unverified number or an empty section.")
    return result
