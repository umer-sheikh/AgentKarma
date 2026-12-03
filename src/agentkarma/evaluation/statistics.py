"""Bootstrap utilities (task/cluster-level resampling; 10k resamples by default)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def bootstrap_ci(values: Sequence[float], n_boot: int = 10_000, alpha: float = 0.05, seed: int = 0,
                 clusters: Sequence[str] | None = None) -> tuple[float, float, float]:
    """Mean and percentile CI. With `clusters`, resample whole clusters (e.g. world/scenario IDs)."""
    v = np.asarray(values, dtype=float)
    if len(v) == 0:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    if clusters is None:
        idx = rng.integers(0, len(v), size=(n_boot, len(v)))
        means = v[idx].mean(axis=1)
    else:
        keys = sorted(set(clusters))
        groups = [v[[i for i, c in enumerate(clusters) if c == k]] for k in keys]
        sums = np.array([g.sum() for g in groups])
        counts = np.array([len(g) for g in groups])
        pick = rng.integers(0, len(keys), size=(n_boot, len(keys)))
        means = sums[pick].sum(axis=1) / counts[pick].sum(axis=1)
    lo, hi = np.percentile(means, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return float(v.mean()), float(lo), float(hi)


def paired_bootstrap_diff(a: Sequence[float], b: Sequence[float], n_boot: int = 10_000, alpha: float = 0.05,
                          seed: int = 0, clusters: Sequence[str] | None = None) -> tuple[float, float, float]:
    """CI of mean(b - a) over paired observations."""
    d = np.asarray(b, dtype=float) - np.asarray(a, dtype=float)
    return bootstrap_ci(d, n_boot=n_boot, alpha=alpha, seed=seed, clusters=clusters)
