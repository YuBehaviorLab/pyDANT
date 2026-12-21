"""Descriptive all-pairs review. No membership edits or new model fitting."""

from itertools import combinations
from statistics import median

import numpy as np
from scipy.cluster.hierarchy import linkage, fcluster
from scipy.spatial.distance import squareform

from model import WEAK

HIGH = 0.90
COVERAGE = 0.80
SUPPORT = 0.50


def describe(values):
    valid = [v for v in values if v is not None]
    return dict(
        scored=len(valid),
        total=len(values),
        weak=sum(v < WEAK for v in valid),
        strong=sum(v > HIGH for v in valid),
        median=median(valid) if valid else None,
    )


def mostly_weak(d):
    return (
        d["scored"] > 0 and d["scored"] >= COVERAGE * d["total"] and d["weak"] >= COVERAGE * d["scored"]
    )


def review(matrix):
    n = len(matrix)
    pairs = list(combinations(range(n), 2))
    total = describe([matrix[i][j] for i, j in pairs])
    # Missing evidence cannot join two groups. A group requires complete
    # support at 0.5 and at least one strong comparison.
    blocks = []
    if n >= 4 and total["strong"] >= 2:
        dist = 1 - np.nan_to_num(np.asarray(matrix, float), nan=0.0)
        np.fill_diagonal(dist, 0.0)
        labels = fcluster(
            linkage(squareform(dist), method="complete"), 1 - SUPPORT, criterion="distance"
        )
        for label in dict.fromkeys(labels):
            group = np.flatnonzero(labels == label).tolist()
            if any(matrix[i][j] > HIGH for i, j in combinations(group, 2)):
                blocks.append(group)
    conflicts = []
    for a, b in combinations(blocks, 2):
        between = describe([matrix[i][j] for i in a for j in b])
        if mostly_weak(between):
            conflicts.append(dict(a=a, b=b, between=between))
    members = []
    for i, row in enumerate(matrix):
        d = describe(row[:i] + row[i + 1 :])
        others = describe([matrix[l][r] for l, r in pairs if l != i and r != i])
        d["peerMedian"] = others["median"]
        d["peerCount"] = others["scored"]
        d["isolated"] = bool(d["scored"] >= 3 and mostly_weak(d) and not d["strong"])
        d["outlier"] = bool(
            d["isolated"]
            and not conflicts
            and others["scored"] >= 3
            and others["scored"] >= COVERAGE * others["total"]
            and others["median"] > HIGH
        )
        members.append(d)
    return dict(matrix=matrix, stats=total, rows=members, conflicts=conflicts)


def analyze(model, ids):
    model.prime(combinations(ids, 2))
    mat = [[None] * len(ids) for _ in ids]
    for i, j in combinations(range(len(ids)), 2):
        mat[i][j] = mat[j][i] = model.pair(ids[i], ids[j])["p"]
    return review(mat)
