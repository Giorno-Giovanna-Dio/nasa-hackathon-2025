import time
from typing import Any, Dict

CACHE: Dict[str, Dict[str, Any]] = {}
TTL = 6 * 3600  # 6 小時

def make_key(lat: float, lon: float, md: str, vars: str, thresh: str = "") -> str:
    return f"{lat:.2f}_{lon:.2f}_{md}_{vars}_{thresh}"

def get_cache(key: str):
    now = time.time()
    if key in CACHE:
        record = CACHE[key]
        if record["expiry"] > now:
            return record["data"]
        else:
            # 過期刪掉
            CACHE.pop(key, None)
    return None

def set_cache(key: str, data: Any):
    CACHE[key] = {"data": data, "expiry": time.time() + TTL}