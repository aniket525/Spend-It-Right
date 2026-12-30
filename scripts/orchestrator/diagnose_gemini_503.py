import json
import os
import time
from pathlib import Path
from dotenv import load_dotenv
import httpx

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def probe_model(model: str, api_key: str, max_attempts: int = 3) -> list[dict]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {"contents": [{"role": "user", "parts": [{"text": "Reply with the word SUCCESS."}]}]}
    attempts = []
    for i in range(max_attempts):
        t0 = time.perf_counter()
        try:
            r = httpx.post(
                url,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=30.0,
            )
            ms = round((time.perf_counter() - t0) * 1000.0, 2)
            safe_headers = {
                k: v for k, v in r.headers.items()
                if k.lower() in {"date", "content-type", "server", "retry-after", "x-debug-tracking-id", "x-goog-safety-encoding"}
                or k.lower().startswith("x-guploader") or k.lower().startswith("x-goog")
            }
            body_text = r.text[:1000]
            try:
                body_json = r.json()
            except Exception:
                body_json = None
            attempts.append({
                "attempt": i + 1,
                "status_code": r.status_code,
                "latency_ms": ms,
                "headers": safe_headers,
                "body_json": body_json,
                "body_text_snippet": None if body_json is not None else body_text,
            })
            if r.status_code == 200:
                break
        except Exception as exc:
            ms = round((time.perf_counter() - t0) * 1000.0, 2)
            attempts.append({
                "attempt": i + 1,
                "status_code": None,
                "latency_ms": ms,
                "exception": type(exc).__name__,
                "detail": str(exc)[:300],
            })
        if i < max_attempts - 1:
            time.sleep(2.0 * (2 ** i))
    return attempts


def main():
    load_dotenv(BASE_DIR / ".env")
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found in .env or environment.")

    # 1. Inspect models endpoint
    m_resp = httpx.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": api_key},
        timeout=15.0,
    )
    m_data = m_resp.json() if m_resp.status_code == 200 else {}
    models_info = {
        m["name"].replace("models/", ""): {
            "version": m.get("version"),
            "displayName": m.get("displayName"),
            "supportedGenerationMethods": m.get("supportedGenerationMethods", []),
            "inputTokenLimit": m.get("inputTokenLimit"),
            "outputTokenLimit": m.get("outputTokenLimit"),
        }
        for m in m_data.get("models", [])
    }

    # 2. Probe gemini-3.8-flash (3 attempts, exponential backoff 2s, 4s)
    probe_38 = probe_model("gemini-3.8-flash", api_key, max_attempts=3)

    # 3. Single minimal probe on alternative flash models to isolate model-specific vs account/service issue
    alt_results = {}
    for alt in ["gemini-3.7-flash", "gemini-3-flash-preview", "gemini-2.5-flash"]:
        if alt in models_info:
            alt_results[alt] = probe_model(alt, api_key, max_attempts=1)[0]

    out = {
        "models_list_status": m_resp.status_code,
        "gemini_3_8_flash_metadata": models_info.get("gemini-3.8-flash"),
        "available_flash_models": [k for k in models_info if "flash" in k],
        "gemini_3_8_flash_probe_3_attempts": probe_38,
        "alternative_flash_single_probes": alt_results,
    }
    out_path = BASE_DIR / "reports" / "orchestrator" / "gemini_503_diagnostic.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Saved {out_path}")


if __name__ == "__main__":
    main()
