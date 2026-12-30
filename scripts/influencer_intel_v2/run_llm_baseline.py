"""Stage 5: Execute the official 200-post prompted Gemini LLM baseline.

Rules:
- Uses ONLY data/processed/influencer_intel_llm_baseline_sample.csv (100 trained + 100 unseen).
- Uses reports/influencer_intel/llm_baseline_prompt_template.txt verbatim.
- NEVER passes creator names or future information.
- Uses gemini-3-flash-preview via .env GEMINI_API_KEY (never prints or logs key).
- Saves exact prompt, model ID, raw outputs, parsed predictions, tokens, and latency.
- Supports resume via JSONL checkpoint.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import threading
import time
from pathlib import Path
from dotenv import load_dotenv
import httpx
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
SAMPLE_CSV = BASE_DIR / "data" / "processed" / "influencer_intel_llm_baseline_sample.csv"
PROMPT_TPL_PATH = BASE_DIR / "reports" / "influencer_intel" / "llm_baseline_prompt_template.txt"
OUT_DIR = BASE_DIR / "reports" / "influencer_intel_v2"
OUT_DIR.mkdir(parents=True, exist_ok=True)
JSONL_PATH = OUT_DIR / "llm_baseline_raw_log.jsonl"
CSV_PATH = OUT_DIR / "llm_baseline_predictions.csv"

MODEL_ID = "gemini-3-flash-preview"
ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_ID}:generateContent"
SYSTEM_PROMPT = (
    "You are an objective quantitative forecasting assistant. "
    "Output ONLY a valid JSON object matching the requested schema: "
    '{"predicted_target": float, "low_80": float, "high_80": float}. '
    "Ensure low_80 <= predicted_target <= high_80."
)
_write_lock = threading.Lock()


def parse_json_prediction(text: str) -> dict[str, float]:
    cleaned = text.strip()
    m = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not m:
        raise ValueError("No JSON object found in response")
    obj = json.loads(m.group(0))
    pred = float(obj["predicted_target"])
    lo = float(obj["low_80"])
    hi = float(obj["high_80"])
    if not (np.isfinite(pred) and np.isfinite(lo) and np.isfinite(hi)):
        raise ValueError("Non-finite prediction values")
    if lo > hi:
        lo, hi = hi, lo
    return {"predicted_target": pred, "low_80": lo, "high_80": hi}


def call_gemini(api_key: str, prompt: str, client: httpx.Client) -> dict:
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    last_err = None
    for attempt in range(4):
        t0 = time.perf_counter()
        try:
            resp = client.post(ENDPOINT, headers=headers, json=payload, timeout=45.0)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            if resp.status_code in (429, 503, 500, 502, 504) and attempt < 3:
                time.sleep(2.0 * (2 ** attempt))
                continue
            if resp.status_code != 200:
                # Never leak headers or api key
                last_err = f"HTTP_{resp.status_code}: {resp.text[:200]}"
                if attempt < 3:
                    time.sleep(2.0 * (2 ** attempt))
                    continue
                return {"status": "ERROR", "error": last_err, "latency_ms": latency_ms}

            data = resp.json()
            cand = (data.get("candidates") or [{}])[0]
            parts = cand.get("content", {}).get("parts", [])
            raw_text = "".join(p.get("text", "") for p in parts).strip()
            usage = data.get("usageMetadata", {})
            parsed = parse_json_prediction(raw_text)
            return {
                "status": "OK",
                "raw_response": raw_text,
                "predicted_target": parsed["predicted_target"],
                "low_80": parsed["low_80"],
                "high_80": parsed["high_80"],
                "input_tokens": usage.get("promptTokenCount"),
                "output_tokens": usage.get("candidatesTokenCount"),
                "total_tokens": usage.get("totalTokenCount"),
                "latency_ms": latency_ms,
            }
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {str(exc)[:180]}"
            if attempt < 3:
                time.sleep(2.0 * (2 ** attempt))
                continue
            return {"status": "ERROR", "error": last_err, "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1)}
    return {"status": "ERROR", "error": last_err or "UNKNOWN", "latency_ms": None}


def build_prompt(tpl: str, row: pd.Series) -> str:
    caption = str(row["caption"]).replace("{", "(").replace("}", ")")
    return (
        tpl.replace("{domain}", str(row["domain"]))
        .replace("{prediction_date}", str(row["prediction_date"]))
        .replace("{caption}", caption)
        .replace("{earlier_10_views}", str(row["earlier_10_views"]))
        .replace("{usual_views}", str(row["usual_views"]))
    )


def main():
    load_dotenv(BASE_DIR / ".env")
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured in .env")

    sample_df = pd.read_csv(SAMPLE_CSV)
    assert "creator_name" not in sample_df.columns, "creator_name must not be present in LLM sample!"
    assert len(sample_df) == 200, f"Expected 200 sample rows, got {len(sample_df)}"
    tpl = PROMPT_TPL_PATH.read_text(encoding="utf-8")

    # Load already-completed OK records for resumability
    done_ids: dict[int, dict] = {}
    if JSONL_PATH.exists():
        with open(JSONL_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if rec.get("status") == "OK":
                    done_ids[int(rec["sample_id"])] = rec

    pending = [row for _, row in sample_df.iterrows() if int(row["sample_id"]) not in done_ids]
    print(f"LLM Baseline ({MODEL_ID}): total={len(sample_df)}, already_ok={len(done_ids)}, pending={len(pending)}")

    if pending:
        with httpx.Client() as client:
            def worker(row: pd.Series) -> dict:
                prompt = build_prompt(tpl, row)
                res = call_gemini(api_key, prompt, client)
                rec = {
                    "sample_id": int(row["sample_id"]),
                    "video_id": str(row["video_id"]),
                    "creator_split": str(row["creator_split"]),
                    "domain": str(row["domain"]),
                    "prediction_date": str(row["prediction_date"]),
                    "usual_views": float(row["usual_views"]),
                    "actual_views": int(row["actual_views"]),
                    "actual_target": float(row["actual_target"]),
                    "model_id": MODEL_ID,
                    "prompt": prompt,
                    **res,
                }
                with _write_lock:
                    with open(JSONL_PATH, "a", encoding="utf-8") as wf:
                        wf.write(json.dumps(rec, ensure_ascii=False) + "\n")
                return rec

            ok_cnt = 0
            err_cnt = 0
            with ThreadPoolExecutor(max_workers=3) as pool:
                futs = [pool.submit(worker, r) for r in pending]
                for i, fut in enumerate(as_completed(futs), 1):
                    rec = fut.result()
                    if rec["status"] == "OK":
                        done_ids[rec["sample_id"]] = rec
                        ok_cnt += 1
                    else:
                        err_cnt += 1
                    if i % 25 == 0 or i == len(pending):
                        print(f"Progress: {i}/{len(pending)} (ok={ok_cnt}, err={err_cnt})")

    # Build final CSV sorted by sample_id
    rows_out = []
    for _, row in sample_df.sort_values("sample_id").iterrows():
        sid = int(row["sample_id"])
        rec = done_ids.get(sid)
        if rec and rec.get("status") == "OK":
            yt = float(row["actual_target"])
            pt = float(rec["predicted_target"])
            lo = float(rec["low_80"])
            hi = float(rec["high_80"])
            rows_out.append({
                "sample_id": sid,
                "video_id": str(row["video_id"]),
                "creator_split": str(row["creator_split"]),
                "domain": str(row["domain"]),
                "prediction_date": str(row["prediction_date"]),
                "usual_views": float(row["usual_views"]),
                "actual_views": int(row["actual_views"]),
                "actual_target": yt,
                "model_id": MODEL_ID,
                "predicted_target": pt,
                "low_80": lo,
                "high_80": hi,
                "abs_err_llm": abs(yt - pt),
                "abs_err_baseline": abs(yt),
                "covered_80": bool(lo <= yt <= hi),
                "width_80": hi - lo,
                "input_tokens": rec.get("input_tokens"),
                "output_tokens": rec.get("output_tokens"),
                "total_tokens": rec.get("total_tokens"),
                "latency_ms": rec.get("latency_ms"),
                "status": "OK",
            })
        else:
            rows_out.append({
                "sample_id": sid,
                "video_id": str(row["video_id"]),
                "creator_split": str(row["creator_split"]),
                "domain": str(row["domain"]),
                "prediction_date": str(row["prediction_date"]),
                "usual_views": float(row["usual_views"]),
                "actual_views": int(row["actual_views"]),
                "actual_target": float(row["actual_target"]),
                "model_id": MODEL_ID,
                "predicted_target": np.nan,
                "low_80": np.nan,
                "high_80": np.nan,
                "abs_err_llm": np.nan,
                "abs_err_baseline": abs(float(row["actual_target"])),
                "covered_80": np.nan,
                "width_80": np.nan,
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
                "latency_ms": None,
                "status": "MISSING_OR_ERROR",
            })

    out_df = pd.DataFrame(rows_out)
    out_df.to_csv(CSV_PATH, index=False)
    ok_df = out_df[out_df["status"] == "OK"]
    print(f"\nSaved {CSV_PATH}: {len(ok_df)}/{len(out_df)} OK")
    if len(ok_df) > 0:
        for lbl, sub in [("ALL", ok_df), ("training_creator", ok_df[ok_df["creator_split"] == "training_creator"]), ("unseen_creator", ok_df[ok_df["creator_split"] == "unseen_creator"])]:
            print(
                f"  {lbl}: n={len(sub)}, llm_mae={sub['abs_err_llm'].mean():.5f}, "
                f"base_mae={sub['abs_err_baseline'].mean():.5f}, "
                f"cov80={sub['covered_80'].mean()*100:.2f}%, width80={sub['width_80'].mean():.4f}"
            )


if __name__ == "__main__":
    main()
