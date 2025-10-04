from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Dict
from app.services.power import fetch_daily_point, PARAMS_MAP
from app.services.calc import filter_by_md, prob_exceed, avg
from app.services.cache import make_key, get_cache, set_cache, CACHE
import numpy as np
import io, zipfile
from fastapi.responses import StreamingResponse
import os
from openai import OpenAI
from dotenv import load_dotenv
import json

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
app = FastAPI(title="NASA Weather Probability API", version="0.1.0")

# CORS：先全開，之後再收斂
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)

def parse_thresh(thresh_q: str) -> Dict[str, float]:
    out = {}
    if not thresh_q:
        return out
    for part in thresh_q.split(","):
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        k = k.strip().lower()
        try:
            out[k] = float(v)
        except:
            pass
    return out

def percentile(values, p):
    if not values:
        return None
    return float(np.percentile(values, p))

@app.get("/health")
def health():
    return {"ok": True}

def parse_thresh(thresh_q: str) -> Dict[str, float]:
    """解析 thresh=tmax:32,precip:50,wind:10 → dict"""
    out = {}
    if not thresh_q:
        return out
    for part in thresh_q.split(","):
        if ":" not in part: continue
        k, v = part.split(":", 1)
        k = k.strip().lower()
        try:
            out[k] = float(v)
        except:
            pass
    return out

UNITS = {"tmax": "°C", "precip": "mm", "wind": "m/s"}
DEFAULT_THRESH = {"tmax": 32.0, "precip": 50.0, "wind": 10.0}

@app.get("/probability")
def probability(
    lat: float, lon: float,
    md: str = Query(..., pattern=r"^\d{2}-\d{2}$", description="MM-DD"),
    vars: List[str] = Query(["tmax", "precip", "wind"]),
    thresh: str = "",
    mode: str = Query("pctl", description="pctl (預設) | threshold")
):
    key = make_key(lat, lon, md, ",".join(vars), f"{thresh}_{mode}")
    cached = get_cache(key)
    if cached:
        return cached

    try:
        var_list = [v.strip().lower() for v in vars if v.strip()]
        params_block = fetch_daily_point(lat, lon, var_list)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"POWER fetch failed: {e}")

    thresh_map = DEFAULT_THRESH | parse_thresh(thresh)

    metrics = {}
    samples_ref = None
    for v in var_list:
        pwr_name = PARAMS_MAP.get(v)
        if not pwr_name or pwr_name not in params_block:
            continue

        series = params_block[pwr_name]
        by_md = filter_by_md(series, md)
        values = [val for _, val in by_md]
        mean_val = avg(values)

        n = 0  # <<< 預設，避免沒有值時未定義

        if mode == "threshold":
            prob, n = prob_exceed(values, thresh_map.get(v, DEFAULT_THRESH.get(v, 0)))
            metrics[v] = {
                "prob": round(prob, 4),
                "mean": None if mean_val != mean_val else round(mean_val, 2),
                "unit": UNITS.get(v, ""),
                "thresh": thresh_map.get(v),
            }
        elif mode == "pctl":
            p90 = percentile(values, 90)
            prob, n = prob_exceed(values, p90)
            metrics[v] = {
                "prob": round(prob, 4),
                "mean": None if mean_val != mean_val else round(mean_val, 2),
                "unit": UNITS.get(v, ""),
                "p90": round(p90, 2) if p90 else None,
            }

        if n > 0:  # 避免空值時更新
            samples_ref = n if samples_ref is None else min(samples_ref, n)

    result = {
        "location": {"lat": lat, "lon": lon},
        "date_key": md,
        "samples": samples_ref or 0,
        "metrics": metrics,
        "source": "NASA POWER daily (aggregated by day-of-year)"
    }

    set_cache(key, result)
    return result

@app.get("/trend")
def trend(
    lat: float, lon: float,
    md: str = Query(..., pattern=r"^\d{2}-\d{2}$"),
    var: str = Query(..., description="tmax|precip|wind")
):
    var = var.strip().lower()
    if var not in PARAMS_MAP:
        raise HTTPException(status_code=400, detail="Unknown var")
    try:
        params_block = fetch_daily_point(lat, lon, [var])
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"POWER fetch failed: {e}")

    pwr_name = PARAMS_MAP[var]
    series = params_block.get(pwr_name, {})
    pairs = filter_by_md(series, md)  # [(year, value)]
    payload = [{"year": y, "value": round(v, 2)} for y, v in pairs]
    return {"series": payload, "unit": UNITS.get(var, "")}

@app.get("/download")
def download_zip(
    lat: float,
    lon: float,
    md: str = Query(..., pattern=r"^\d{2}-\d{2}$"),
    vars: List[str] = Query(["tmax", "precip", "wind"])
):
    # 建立一個記憶體中的 ZIP
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:

        # 逐一處理每個變數，存成 CSV
        for var in vars:
            var = var.strip().lower()
            if var not in PARAMS_MAP:
                continue
            try:
                params_block = fetch_daily_point(lat, lon, [var])
            except Exception as e:
                raise HTTPException(status_code=502, detail=f"POWER fetch failed: {e}")

            pwr_name = PARAMS_MAP[var]
            series = params_block.get(pwr_name, {})
            pairs = filter_by_md(series, md)

            # CSV 內容
            lines = ["year,value"]
            for y, v in pairs:
                lines.append(f"{y},{v}")
            csv_text = "\n".join(lines)

            fname = f"{var}_{lat:.3f}_{lon:.3f}_{md}.csv"
            zf.writestr(fname, csv_text)

        # 加入 meta.txt
        meta = f"""Source: NASA POWER
Location: lat={lat}, lon={lon}
Date: {md}
Vars: {', '.join(vars)}
"""
        zf.writestr("meta.txt", meta)

    zip_buffer.seek(0)

    return StreamingResponse(
        zip_buffer,
        media_type="application/x-zip-compressed",
        headers={"Content-Disposition": f'attachment; filename="data_{lat:.3f}_{lon:.3f}_{md}.zip"'}
    )

@app.get("/explain")
def explain(
    lat: float,
    lon: float,
    md: str = Query(..., pattern=r"\d{2}-\d{2}$"),
    vars: List[str] = Query(["tmax", "precip", "wind"]),
    mode: str = Query("llm", description="pctl | threshold | llm")
):
    # 先拿 probability 結果
    prob_result = probability(lat=lat, lon=lon, md=md, vars=vars, mode=mode)
    metrics = prob_result.get("metrics", {})
    samples = prob_result.get("samples", 0)

    # fallback 保險
    if not metrics or samples < 10:
        return {
            "location": prob_result["location"],
            "date_key": md,
            "summary": "該日期資料不足，無法生成摘要。",
            "source": prob_result["source"]
        }

    if mode == "llm":
        # 準備 prompt
        metrics_text = json.dumps(metrics, ensure_ascii=False, indent=2)
        prompt = f"""
            You are a witty climate storyteller.
            Your job: explain the weather patterns below in a light, humorous,
            and locally flavored way (like travel writing with jokes).
            Mix hard numbers with lifestyle details, traditions, local slang, or geography shaped by this climate.

            Data:
            Date: {md}
            Location: lat={lat}, lon={lon}
            Metrics: {metrics_text}

            Guidelines:
            - Tone: playful, vivid, humorous, with occasional local sayings or nicknames for the weather.
            - Length: 120–180 words.
            - Show how the weather affects local life, festivals, food, or landscape.
            - Add quirky metaphors: e.g., “running a sweat marathon,” “umbrellas as city uniforms.”
            - Avoid generic textbook tone or excessive NASA promotion.
            - End with a fun twist or joke
            """

        try:
            resp = client.chat.completions.create(
                model="gpt-4o-mini",   # 輕量快的模型，demo 夠用
                messages=[{"role": "user", "content": prompt}],
                max_tokens=200,
                temperature=0.7
            )
            text = resp.choices[0].message.content.strip()
        except Exception as e:
            import traceback
            traceback.print_exc()
            return {
                "location": prob_result["location"],
                "date_key": md,
                "summary": f"LLM 生成失敗，錯誤：{str(e)}",
                "source": prob_result["source"]
            }
    else:
        # 模板版
        parts = []
        if "tmax" in metrics:
            tmax = metrics["tmax"]
            if "p90" in tmax:
                parts.append(
                    f"在 {md}，平均最高溫約 {tmax['mean']}°C，第90百分位為 {tmax['p90']}°C。"
                )
            else:
                parts.append(
                    f"在 {md}，此地平均最高溫約 {tmax['mean']}°C，超過 {tmax['thresh']}°C 的機率約 {round(tmax['prob']*100,1)}%。"
                )
        if "precip" in metrics:
            p = metrics["precip"]
            if "p90" in p:
                parts.append(
                    f"降雨日均量約 {p['mean']}mm，第90百分位為 {p['p90']}mm。"
                )
            else:
                parts.append(
                    f"降雨日均量約 {p['mean']}mm，超過 {p['thresh']}mm 的機率只有 {round(p['prob']*100,1)}%。"
                )
        if "wind" in metrics:
            w = metrics["wind"]
            if "p90" in w:
                parts.append(
                    f"平均風速 {w['mean']} m/s，第90百分位為 {w['p90']} m/s。"
                )
            else:
                parts.append(
                    f"平均風速 {w['mean']} m/s，強風(>{w['thresh']} m/s) 幾乎沒有發生。"
                )

        text = " ".join(parts) if parts else "該日期資料不足，無法生成摘要。"

    return {
        "location": prob_result["location"],
        "date_key": md,
        "summary": text,
        "source": prob_result["source"]
    }

@app.get("/cache/stats")
def cache_stats():
    return {
        "entries": len(CACHE),
        "keys": list(CACHE.keys())[:5]  # 只顯示前 5 個，避免太長
    }

