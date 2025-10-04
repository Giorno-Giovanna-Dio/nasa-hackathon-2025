from typing import List, Dict, Tuple
import math
from statistics import mean
import numpy as np

SENTINEL = -999.0

def _is_valid(x):
    return (x is not None) and (not isinstance(x, str)) and (x > -900)

def filter_by_md(series: Dict[str, float], md: str) -> List[Tuple[int, float]]:
    """從 YYYYMMDD:value 過濾出指定 MM-DD 的所有年份資料，回傳 [(year, value), ...]"""
    out = []
    for ds, val in series.items():
        if len(ds) != 8:  # 防衛
            continue
        if f"{ds[4:6]}-{ds[6:8]}" != md:
            continue
        if _is_valid(val):
            out.append((int(ds[0:4]), float(val)))
    return sorted(out, key=lambda t: t[0])

def prob_exceed(values: List[float], thresh: float) -> Tuple[float, int]:
    if not values:
        return (0.0, 0)
    valid = [v for v in values if _is_valid(v)]
    if not valid:
        return (0.0, 0)
    n = len(valid)
    hit = sum(1 for v in valid if v >= thresh)
    return (hit / n, n)

def avg(values: List[float]) -> float:
    valid = [v for v in values if _is_valid(v)]
    return float(mean(valid)) if valid else float("nan")

def percentile(values, p):
    if not values:
        return None
    return float(np.percentile(values, p))
