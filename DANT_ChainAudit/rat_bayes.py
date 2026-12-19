"""Post-DANT three-feature naive Bayes. See van Beest et al., Nat Methods
22, 778-787 (2025), Eq. 29, doi:10.1038/s41592-024-02440-1 for the combination
of evidence. Training labels, features and histograms here are specific to this audit.
"""

import numpy as np
from scipy.special import expit, logit
from scipy.optimize import isotonic_regression

RADIUS = 100.0
VERSION = "chain-naive-bayes-v1"
CORRELATION = [
    0.0,
    0.25,
    0.50,
    0.65,
    0.75,
    0.80,
    0.85,
    0.875,
    0.90,
    0.925,
    0.95,
    0.96,
    0.97,
    0.98,
    0.985,
    0.99,
    0.995,
    0.9975,
]
CUTS = [CORRELATION, CORRELATION, list(range(5, 100, 5))]


def indices(features):
    x = np.asarray(features, dtype=float)
    if x.ndim != 2 or x.shape[1] != 3 or not np.isfinite(x).all():
        raise ValueError("Expected complete waveform r, ACG r and distance.")
    if (np.abs(x[:, :2]) > 1.00001).any() or (x[:, 2] < 0).any() or (x[:, 2] >= RADIUS).any():
        raise ValueError("Metrics outside the model domain.")
    return [np.searchsorted(cuts, col, side="right") for cuts, col in zip(CUTS, x.T)]


def fit(features, y, background):
    """Each feature contributes a separate empirical likelihood ratio.
    Pool neighboring bins with reversed ratios. Weighting by the negative bin
    mass preserves normalization of both distributions in each pooled block.
    """
    y = np.asarray(y, dtype=bool)
    pos, neg = int(y.sum()), int((~y).sum())
    if min(pos, neg, background) < 20 or np.min(np.std(features, axis=0)) < 1e-8:
        raise ValueError("Insufficient training examples for this animal.")
    hist = []
    for j, ix in enumerate(indices(features)):
        a, b = [np.bincount(ix[mask], minlength=len(CUTS[j]) + 1) + 0.5 for mask in (y, ~y)]
        lr = isotonic_regression((a / a.sum()) / (b / b.sum()), weights=b, increasing=j != 2).x
        hist.append(
            dict(chain=(a - 0.5).tolist(), control=(b - 0.5).tolist(), log_ratio=np.log(lr).tolist())
        )
    return dict(
        hist=hist,
        prior=float((pos + 0.5) / (pos + background + 1)),
        chain=pos,
        controls=neg,
        background=int(background),
    )


def predict(model, features):
    odds = sum(np.asarray(h["log_ratio"])[ix] for h, ix in zip(model["hist"], indices(features)))
    return expit(logit(model["prior"]) + odds)
