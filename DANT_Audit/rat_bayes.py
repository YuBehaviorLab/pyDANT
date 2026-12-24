"""Post-DANT three-feature naive Bayes. See van Beest et al., Nat Methods
22, 778-787 (2025), Eq. 29, doi:10.1038/s41592-024-02440-1 for the combination
of evidence. Training labels, features and histograms here are specific to this audit.
"""
import numpy as np
from scipy.special import expit, logit
from scipy.optimize import isotonic_regression
from scipy.stats import rankdata

RADIUS = 100.0
VERSION = 'rat-naive-bayes-v1'
CORRELATION = [0., .25, .50, .65, .75, .80, .85, .875, .90, .925, .95,
               .96, .97, .98, .985, .99, .995, .9975]
CUTS = [CORRELATION, CORRELATION, list(range(5, 100, 5))]


def indices(features):
    x = np.asarray(features, dtype=float)
    if x.ndim != 2 or x.shape[1] != 3 or not np.isfinite(x).all():
        raise ValueError('Expected complete waveform r, ACG r and distance.')
    if (np.abs(x[:, :2]) > 1.00001).any() or (x[:, 2] < 0).any() or (x[:, 2] >= RADIUS).any():
        raise ValueError('Metrics outside the model domain.')
    return [np.searchsorted(cuts,col,side='right') for cuts,col in zip(CUTS,x.T)]


def fit(features, y, background):
    """Each feature contributes a separate empirical likelihood ratio.
    Pool neighboring bins with reversed ratios. Weighting by the negative bin
    mass preserves normalization of both distributions in each pooled block.
    """
    y = np.asarray(y, dtype=bool)
    pos, neg = int(y.sum()), int((~y).sum())
    if min(pos, neg, background) < 20 or np.min(np.std(features,axis=0)) < 1e-8:
        raise ValueError('Insufficient training examples for this animal.')
    hist=[]
    for j,ix in enumerate(indices(features)):
        a,b = [np.bincount(ix[mask],minlength=len(CUTS[j])+1)+.5 for mask in (y,~y)]
        lr = isotonic_regression((a/a.sum())/(b/b.sum()), weights=b, increasing=j!=2).x
        hist.append(dict(chain=(a-.5).tolist(),control=(b-.5).tolist(),log_ratio=np.log(lr).tolist()))
    return dict(hist=hist, prior=float((pos+.5)/(pos+background+1)), chain=pos,
                controls=neg, background=int(background))


def predict(model, features):
    odds = sum(np.asarray(h['log_ratio'])[ix] for h,ix in zip(model['hist'],indices(features)))
    return expit(logit(model['prior'])+odds)




def validate(features, y, tracks, background, seed=20261216):
    """Three held-out track folds. Ignore pairs that straddle train and test."""
    pool = np.unique(np.concatenate((tracks.ravel(), background.ravel())))
    folds = np.random.default_rng(seed).permutation(len(pool)) % 3
    seen = folds[np.searchsorted(pool, tracks)]
    bg = folds[np.searchsorted(pool, background)]
    pred = np.full(len(y), np.nan)
    detail = []
    for fold in range(3):
        test = (seen == fold).all(axis=1)
        train = (seen != fold).all(axis=1)
        if np.intersect1d(tracks[test], tracks[train]).size:
            raise ValueError('Track leakage')
        m = fit(features[train], y[train], (bg != fold).all(axis=1).sum())
        pred[test] = predict(m, features[test])
        detail.append(dict(train=len(y[train]), test=int(test.sum()), npositive=int(y[test].sum())))
    check = np.isfinite(pred)
    p, t = pred[check], y[check]
    n, k = int(t.sum()), int((~t).sum())
    if not n or not k:
        raise ValueError('Missing held-out class')
    auc = (rankdata(p)[t].sum()-n*(n+1)/2)/(n*k)
    return dict(held_chain=n, held_controls=k, auc=float(auc), folds=detail, seed=seed,
                thresholds={str(c):dict(chain=int((p[t]>c).sum()), controls=int((p[~t]>c).sum()))
                            for c in (.8,.9,.95,.98,.99)})
