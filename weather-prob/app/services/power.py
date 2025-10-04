import os
import requests
from typing import Dict, List

POWER_BASE = os.getenv("POWER_BASE", "https://power.larc.nasa.gov/api")
START_Y = int(os.getenv("DATA_START_YEAR", "1984"))
END_Y   = int(os.getenv("DATA_END_YEAR", "2020"))

# 參數對應：前端 var -> POWER 變數名（單位：°C, mm/day, m/s）
PARAMS_MAP = {
    "tmax": "T2M_MAX",
    "precip": "PRECTOTCORR",
    "wind": "WS10M"
}

def fetch_daily_point(lat: float, lon: float, params: List[str]) -> Dict[str, Dict[str, float]]:
    """
    回傳 { POWER_PARAM: { 'YYYYMMDD': value, ... }, ... }
    單點、逐日，時間範圍用環境變數（預設 1984-01-01 至 2020-12-31）
    """
    pnames = [PARAMS_MAP[p] for p in params if p in PARAMS_MAP]
    if not pnames:
        raise ValueError("No valid params")
    start = f"{START_Y}0101"
    end   = f"{END_Y}1231"
    url = (
        f"{POWER_BASE}/temporal/daily/point"
        f"?parameters={','.join(pnames)}"
        f"&latitude={lat}&longitude={lon}"
        f"&start={start}&end={end}"
        f"&community=RE&format=JSON"
    )
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    data = r.json()
    params_block = data.get("properties", {}).get("parameter", {})
    # 形如 {"T2M_MAX": {"19840101": 21.3, ...}, ...}
    return params_block