"""Per-feature value transforms applied before per-entity z-scoring (model v3+).

Request volume is multiplicative: a flash crowd doubles or triples qps while every
other signal stays healthy. On a linear scale such a surge lands many IQRs above the
training median and the autoencoder reports it as an anomaly (model v2 raised 35 false
alerts on azure:teastore-persistence during bot / flash-crowd traffic, run
20261127_teastore_random-users_run01). On a log scale a 2x surge is a fixed, small
shift, while a collapse to zero traffic (upstream outage) stays a large deviation.

The transforms used to fit a model are stored inside its entity_baselines.json under
TRANSFORMS_KEY, so preprocessing, the live detector and offline replay always apply the
same ones. Baseline files without the key (model v1/v2) are used unchanged.
"""

import math

import numpy as np

TRANSFORMS_KEY = "__feature_transforms__"


def _log1p(value):
    return math.log1p(max(float(value), 0.0))


SCALAR = {"log1p": _log1p}


def validate(transforms):
    unknown = {name: kind for name, kind in (transforms or {}).items() if kind not in SCALAR}
    if unknown:
        raise ValueError(f"Unknown feature transforms {unknown}; supported: {sorted(SCALAR)}")
    return dict(transforms or {})


def from_baselines(baselines):
    """Transforms recorded in a baselines dict ({} for v1/v2 files)."""
    return validate(baselines.get(TRANSFORMS_KEY, {})) if isinstance(baselines, dict) else {}


def apply_to_dict(raw, transforms):
    """Copy of a raw feature dict with transforms applied (None/NaN values are left alone)."""
    if not transforms:
        return raw
    out = dict(raw)
    for name, kind in transforms.items():
        val = out.get(name)
        if val is None:
            continue
        try:
            fval = float(val)
        except (TypeError, ValueError):
            continue
        if math.isnan(fval) or math.isinf(fval):
            continue
        out[name] = SCALAR[kind](fval)
    return out


def apply_to_frame(df, transforms):
    """Copy of a DataFrame with transformed feature columns."""
    if not transforms:
        return df
    out = df.copy()
    for name, kind in transforms.items():
        if name in out.columns and kind == "log1p":
            out[name] = np.log1p(out[name].astype(np.float64).clip(lower=0.0))
    return out
