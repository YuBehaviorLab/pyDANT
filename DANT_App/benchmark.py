"""Compare co-membership on the intersection of UnitNames. Reference IDs are local."""

from itertools import combinations
import pandas as pd
from arrays import required


def compare(table, reference, rat, output):
    frame = pd.read_csv(reference, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    required(
        {"UnitName", "ClusterID", "RatName"} <= set(frame),
        "Reference needs UnitName, ClusterID, RatName.",
    )
    frame = frame[frame.RatName == rat].copy()
    required(len(frame) and frame.UnitName.is_unique, "No unique reference catalog for this rat.")
    reference_names, new_names = set(frame.UnitName), set(table.UnitName)
    overlap = new_names & reference_names
    required(overlap, "No UnitName in common with reference.")

    def links(df):
        selected = df[df.UnitName.isin(overlap)]
        ids = pd.to_numeric(selected.ClusterID, errors="coerce")
        required(ids.notna().all(), "Expected numeric ClusterID in reference.")
        return {
            p
            for _, g in selected[ids > 0].groupby("ClusterID")
            for p in combinations(sorted(g.UnitName), 2)
        }

    src, new = links(frame), links(table)
    rows = [(a, b, (a, b) in src, (a, b) in new) for a, b in sorted(src | new)]
    pd.DataFrame(rows, columns=["UnitA", "UnitB", "Reference", "pyDANT"]).to_csv(
        output / "ReferencePairs.csv", index=False
    )
    names = [(k, k in reference_names, k in new_names) for k in sorted(reference_names | new_names)]
    pd.DataFrame(names, columns=["UnitName", "Reference", "pyDANT"]).to_csv(
        output / "ReferenceUnits.csv", index=False
    )
    return dict(
        common=len(overlap),
        both=len(src & new),
        only_reference=len(src - new),
        only_python=len(new - src),
    )
