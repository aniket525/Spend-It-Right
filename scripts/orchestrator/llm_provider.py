from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
import os
import re
import time
from typing import Any
from pathlib import Path
from dotenv import load_dotenv
import httpx

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")


class LLMProviderError(RuntimeError):
    """Raised on missing credentials, invalid model, API failure, or malformed JSON."""


@dataclass
class LLMResponse:
    content: str
    parsed_json: dict[str, Any] | None
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    api_cost_usd: float | None
    latency_ms: float


def compute_api_cost(model: str, in_tok: int | None, out_tok: int | None, pricing_table: dict[str, dict[str, float]]) -> float | None:
    if in_tok is None or out_tok is None or model not in pricing_table:
        return None
    p = pricing_table[model]
    return round((in_tok / 1_000_000.0) * p["input"] + (out_tok / 1_000_000.0) * p["output"], 8)


class BaseLLMProvider(ABC):
    provider_name: str

    def __init__(self, model: str, pricing_table: dict[str, dict[str, float]] | None = None):
        if not model or not isinstance(model, str):
            raise LLMProviderError(f"Invalid model name: {model!r}")
        self.model = model
        self.pricing_table = pricing_table or {}

    @abstractmethod
    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        ...

    @abstractmethod
    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        ...


class GeminiHTTPProvider(BaseLLMProvider):
    provider_name = "gemini"

    def __init__(self, model: str | None = None, api_key: str | None = None, pricing_table: dict | None = None):
        load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")
        resolved_model = model or os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")
        super().__init__(resolved_model, pricing_table)
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            raise LLMProviderError("GEMINI_API_KEY is not set in .env or environment.")

    def list_available_models(self) -> list[str]:
        url = "https://generativelanguage.googleapis.com/v1beta/models"
        try:
            resp = httpx.get(url, headers={"x-goog-api-key": self.api_key}, timeout=15.0)
            resp.raise_for_status()
            data = resp.json()
            return [m["name"].replace("models/", "") for m in data.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
        except Exception as exc:
            raise LLMProviderError(f"Failed to list Gemini models: {type(exc).__name__}") from exc

    def _call(self, system_prompt: str, user_prompt: str, json_mode: bool) -> LLMResponse:
        t0 = time.perf_counter()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        gen_cfg: dict[str, Any] = {"temperature": 0.1}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
        data = None
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = httpx.post(
                    url,
                    headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                    json=payload,
                    timeout=30.0,
                )
                if resp.status_code in (429, 503) and attempt < 2:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                resp.raise_for_status()
                data = resp.json()
                break
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                raise LLMProviderError(f"Gemini API request failed: {type(exc).__name__}") from exc
        if data is None and last_exc is not None:
            raise LLMProviderError(f"Gemini API request failed: {type(last_exc).__name__}") from last_exc

        latency = (time.perf_counter() - t0) * 1000.0
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(f"Unexpected Gemini response structure: {exc}") from exc

        usage = data.get("usageMetadata", {})
        in_tok = usage.get("promptTokenCount")
        out_tok = usage.get("candidatesTokenCount")
        tot_tok = usage.get("totalTokenCount")
        parsed = None
        if json_mode:
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                raise LLMProviderError(f"Gemini returned invalid JSON: {exc}") from exc

        return LLMResponse(
            content=text, parsed_json=parsed, provider=self.provider_name, model=self.model,
            input_tokens=in_tok, output_tokens=out_tok, total_tokens=tot_tok,
            api_cost_usd=compute_api_cost(self.model, in_tok, out_tok, self.pricing_table),
            latency_ms=round(latency, 2),
        )

    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        return self._call(system_prompt, user_prompt, json_mode=True)

    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        return self._call(system_prompt, user_prompt, json_mode=False)


class OpenAICompatibleHTTPProvider(BaseLLMProvider):
    provider_name = "openai_compatible"

    def __init__(self, model: str = "gpt-4o-mini", api_key: str | None = None, base_url: str = "https://api.openai.com/v1", pricing_table: dict | None = None):
        super().__init__(model, pricing_table)
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.base_url = base_url.rstrip("/")
        if not self.api_key:
            raise LLMProviderError("OPENAI_API_KEY is not set in environment.")

    def _call(self, system_prompt: str, user_prompt: str, json_mode: bool) -> LLMResponse:
        t0 = time.perf_counter()
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            resp = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            raise LLMProviderError(f"OpenAI-compatible API request failed: {exc}") from exc

        latency = (time.perf_counter() - t0) * 1000.0
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(f"Unexpected API response structure: {exc}") from exc

        usage = data.get("usage", {})
        in_tok = usage.get("prompt_tokens")
        out_tok = usage.get("completion_tokens")
        tot_tok = usage.get("total_tokens")
        parsed = None
        if json_mode:
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                raise LLMProviderError(f"API returned invalid JSON: {exc}") from exc

        return LLMResponse(
            content=text, parsed_json=parsed, provider=self.provider_name, model=self.model,
            input_tokens=in_tok, output_tokens=out_tok, total_tokens=tot_tok,
            api_cost_usd=compute_api_cost(self.model, in_tok, out_tok, self.pricing_table),
            latency_ms=round(latency, 2),
        )

    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        return self._call(system_prompt, user_prompt, json_mode=True)

    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        return self._call(system_prompt, user_prompt, json_mode=False)


class MockLLMProvider(BaseLLMProvider):
    """
    Deterministic offline LLM provider for reproducible testing when live LLM credentials
    are unavailable. Parses natural-language campaign briefs & follow-ups into structured JSON
    and formats explanations strictly from Planner outputs.
    """
    provider_name = "mock"
    KNOWN_TOPICS = ["gaming", "technology", "tech", "finance", "education", "fitness", "food", "travel", "entertainment", "beauty", "lifestyle", "sports", "news", "review"]

    def __init__(self, model: str = "mock-deterministic-v1", pricing_table: dict | None = None,
                 simulate_failure: bool = False, simulate_invalid_json: bool = False):
        if model not in {"mock-deterministic-v1"}:
            raise LLMProviderError(f"Unavailable mock model: {model!r}")
        super().__init__(model, pricing_table)
        self.simulate_failure = simulate_failure
        self.simulate_invalid_json = simulate_invalid_json

    @staticmethod
    def _extract_budget(text: str) -> float | None:
        t = text.lower().replace(",", "")
        m_cr = re.search(r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*(?:crore|cr)\b", t)
        if m_cr:
            return float(m_cr.group(1)) * 10_000_000.0
        m_l = re.search(r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|l)\b", t)
        if m_l:
            return float(m_l.group(1)) * 100_000.0
        m_k = re.search(r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*k\b", t)
        if m_k:
            return float(m_k.group(1)) * 1_000.0
        m_num = re.search(r"(?:rs\.?|inr|₹)\s*(-?\d+(?:\.\d+)?)\b", t)
        if m_num:
            return float(m_num.group(1))
        m_bud = re.search(r"budget\s*(?:of|to|=|:)?\s*(-?\d+(?:\.\d+)?)\b", t)
        if m_bud:
            return float(m_bud.group(1))
        return None

    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        t0 = time.perf_counter()
        if self.simulate_failure:
            raise LLMProviderError("Simulated LLM API failure.")
        if self.simulate_invalid_json:
            raise LLMProviderError("Mock LLM returned invalid JSON: {malformed")

        low = user_prompt.lower()
        mode = "followup" if "MODE: FOLLOWUP" in system_prompt else "extract"

        if mode == "followup":
            data: dict[str, Any] = {"action": "revise", "modifications": {}}
            if "compare" in low and ("without trend" in low or "no trend" in low):
                data = {"action": "compare_no_trend", "modifications": {}}
            elif ("explain" in low or "why" in low) and "selected" in low:
                m_c = re.search(r"(?:why|explain)\s+(?:was\s+)?([a-z0-9\s\-&]+?)\s+(?:was\s+)?selected", low)
                data = {"action": "explain_creator", "creator_query": m_c.group(1).strip() if m_c else ""}
            elif "replace" in low:
                m_r = re.search(r"replace\s+([a-z0-9\s\-&]+?)(?:\s+with|\s*$)", low)
                data = {"action": "revise", "modifications": {"exclude_creators": [m_r.group(1).strip()] if m_r else []}}
            else:
                mods: dict[str, Any] = {}
                b = self._extract_budget(user_prompt)
                if b is not None:
                    mods["budget"] = b
                if "low trust" in low or "remove creators with low trust" in low:
                    mods["min_trust_score"] = 75.0
                if "reduce the number of creators" in low or "fewer creators" in low:
                    mods["max_creators"] = 6
                if "controversial" in low:
                    mods["avoid_add"] = ["controversy", "gambling", "scam"]
                found_topics = [kw for kw in self.KNOWN_TOPICS if re.search(rf"\b{re.escape(kw)}\b", low)]
                if found_topics:
                    mods["topics"] = [("technology" if kw == "tech" else kw) for kw in found_topics]
                data["modifications"] = mods
        else:
            budget = self._extract_budget(user_prompt)
            obj = None
            for kw, label in [
                ("launch", "Product Launch Awareness"),
                ("awareness", "Brand Awareness"),
                ("reach", "Maximize Reach"),
                ("engagement", "Engagement"),
                ("conversion", "Conversions"),
                ("promote", "Product Promotion"),
                ("campaign", "Brand Awareness"),
            ]:
                if kw in low and len(low.split()) >= 5:
                    obj = label
                    break
            if "unclear" in low or "something" in low and obj is None:
                obj = None
            topics = [kw for kw in self.KNOWN_TOPICS if re.search(rf"\b{re.escape(kw)}\b", low)]
            topics = [("technology" if kw == "tech" else kw) for kw in topics]
            avoid = []
            m_av = re.search(r"avoid\s+([a-z0-9,\s]+?)(?:\.|$)", low)
            if m_av:
                avoid = [x.strip() for x in re.split(r",|\band\b", m_av.group(1)) if x.strip()]
            data = {
                "campaign_objective": obj,
                "budget": budget,
                "topics": list(dict.fromkeys(topics)),
                "avoid": avoid,
                "campaign_brief": user_prompt.strip(),
            }

        text = json.dumps(data)
        in_tok = max(20, len(system_prompt.split()) + len(user_prompt.split()))
        out_tok = max(10, len(text.split()))
        return LLMResponse(
            content=text, parsed_json=data, provider=self.provider_name, model=self.model,
            input_tokens=in_tok, output_tokens=out_tok, total_tokens=in_tok + out_tok,
            api_cost_usd=0.0, latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        t0 = time.perf_counter()
        if self.simulate_failure:
            raise LLMProviderError("Simulated LLM API failure.")
        in_tok = max(20, len(system_prompt.split()) + len(user_prompt.split()))
        out_tok = max(20, len(user_prompt.split()) // 2)
        return LLMResponse(
            content=user_prompt, parsed_json=None, provider=self.provider_name, model=self.model,
            input_tokens=in_tok, output_tokens=out_tok, total_tokens=in_tok + out_tok,
            api_cost_usd=0.0, latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )


def create_provider(provider_name: str, model_name: str, pricing_table: dict | None = None, **kwargs: Any) -> BaseLLMProvider:
    p = (provider_name or "").strip().lower()
    if p == "mock":
        return MockLLMProvider(model=model_name, pricing_table=pricing_table, **kwargs)
    if p == "gemini":
        return GeminiHTTPProvider(model=model_name, pricing_table=pricing_table, **kwargs)
    if p == "openai_compatible":
        return OpenAICompatibleHTTPProvider(model=model_name, pricing_table=pricing_table, **kwargs)
    raise LLMProviderError(f"Unsupported LLM provider: {provider_name!r}")
