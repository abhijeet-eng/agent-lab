from __future__ import annotations

import json
import re
from typing import Any

import httpx
from openai import AsyncOpenAI
from tenacity import retry, stop_after_attempt, wait_fixed

from app.agents.planner import deterministic_yield_plan
from app.agents.schemas import CanonicalIntent, PlanOutput, PromptUnderstanding, ReplayContract, ReplayVerifierResult
from app.config import Settings
from app.replay.canonicalizer import IntentCanonicalizer


JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


class LLMProviderError(RuntimeError):
    pass


def parse_json_object(text: str) -> dict[str, Any]:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = JSON_RE.search(text)
        if not match:
            raise
        repaired = match.group(0).replace("\n", " ").strip()
        return json.loads(repaired)


class LLMProvider:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.fallback_canonicalizer = IntentCanonicalizer()

    async def canonicalize_intent(self, query: str) -> CanonicalIntent:
        if self.settings.llm_provider == "ollama":
            return await self._ollama_canonicalize(query)
        if self.settings.openai_api_key:
            return await self._openai_canonicalize(query)
        return await self.fallback_canonicalizer.canonicalize(query)

    async def extract_parameters(self, query: str) -> dict[str, Any]:
        return (await self.canonicalize_intent(query)).parameters

    async def generate_structured_plan(self, intent: CanonicalIntent) -> PlanOutput:
        if intent.workflow_type == "yield_excursion_analysis":
            return deterministic_yield_plan(intent)
        return deterministic_yield_plan(intent)

    async def classify_prompt_understanding(
        self, query: str, intent: CanonicalIntent, baseline: PromptUnderstanding
    ) -> PromptUnderstanding:
        if not self.settings.enable_prompt_classifier:
            return baseline
        try:
            if self.settings.llm_provider == "ollama":
                return await self._ollama_prompt_understanding(query, intent, baseline)
            if self.settings.openai_api_key:
                return await self._openai_prompt_understanding(query, intent, baseline)
        except Exception:
            blocked = baseline.model_copy(deep=True)
            blocked.confidence = min(blocked.confidence, 0.5)
            blocked.ambiguities = [*blocked.ambiguities, "prompt_classifier_unavailable_or_malformed"]
            blocked.should_clarify = True
            blocked.risk_level = "medium" if blocked.risk_level == "low" else blocked.risk_level
            return blocked
        return baseline

    async def summarize_result(self, result: dict[str, Any]) -> dict[str, Any]:
        return {"summary": result.get("summary", "Workflow completed."), "result": result}

    async def verify_replay_compatibility(
        self, request_contract: ReplayContract, workflow_contract: ReplayContract
    ) -> ReplayVerifierResult:
        if self.settings.llm_provider == "ollama":
            return await self._ollama_verify_replay(request_contract, workflow_contract)
        if self.settings.openai_api_key:
            return await self._openai_verify_replay(request_contract, workflow_contract)
        return ReplayVerifierResult(
            compatible=True,
            reason="deterministic contract gates passed; verifier unavailable",
            risk="low",
            failed_constraints=[],
        )

    @retry(stop=stop_after_attempt(2), wait=wait_fixed(0.1))
    async def _openai_canonicalize(self, query: str) -> CanonicalIntent:
        client = AsyncOpenAI(api_key=self.settings.openai_api_key)
        prompt = (
            "Return only JSON with canonical_intent, workflow_type, parameters. "
            "No chain of thought. Normalize semiconductor yield excursion requests."
        )
        response = await client.chat.completions.create(
            model=self.settings.openai_model,
            temperature=0,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": query},
            ],
            response_format={"type": "json_object"},
        )
        data = parse_json_object(response.choices[0].message.content or "{}")
        fallback = await self.fallback_canonicalizer.canonicalize(query)
        return CanonicalIntent(
            canonical_intent=self._normalize_canonical_intent(
                data.get("canonical_intent"), fallback.canonical_intent
            ),
            workflow_type=self._normalize_workflow_type(data.get("workflow_type"), fallback.workflow_type),
            parameters=self._merge_parameters(fallback.parameters, data.get("parameters", {})),
        )

    @retry(stop=stop_after_attempt(2), wait=wait_fixed(0.1))
    async def _ollama_canonicalize(self, query: str) -> CanonicalIntent:
        payload = {
            "model": self.settings.ollama_model,
            "stream": False,
            "format": "json",
            "prompt": (
                "Return only JSON with canonical_intent, workflow_type, parameters. "
                f"Query: {query}"
            ),
            "options": {"temperature": 0},
        }
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(f"{self.settings.ollama_base_url}/api/generate", json=payload)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"Ollama request failed: {exc}") from exc
        payload = response.json()
        data = parse_json_object(payload.get("response") or payload.get("thinking") or "{}")
        fallback = await self.fallback_canonicalizer.canonicalize(query)
        return CanonicalIntent(
            canonical_intent=self._normalize_canonical_intent(
                data.get("canonical_intent"), fallback.canonical_intent
            ),
            workflow_type=self._normalize_workflow_type(data.get("workflow_type"), fallback.workflow_type),
            parameters=self._merge_parameters(fallback.parameters, data.get("parameters", {})),
        )

    def _normalize_canonical_intent(self, llm_value: str | None, fallback_value: str) -> str:
        if not llm_value:
            return fallback_value
        normalized = llm_value.replace("_", " ").strip().lower()
        if "yield" in normalized and "excursion" in normalized:
            return fallback_value
        return normalized

    def _merge_parameters(self, fallback: dict[str, Any], llm_params: dict[str, Any]) -> dict[str, Any]:
        merged = {**llm_params, **fallback}
        return {key: value.replace("_", " ") if isinstance(value, str) else value for key, value in merged.items()}

    def _normalize_workflow_type(self, llm_value: str | None, fallback_value: str) -> str:
        if not llm_value:
            return fallback_value
        normalized = llm_value.strip().lower().replace(" ", "_")
        if "yield" in normalized and ("excursion" in normalized or "analysis" in normalized):
            return "yield_excursion_analysis"
        return normalized

    async def _openai_verify_replay(
        self, request_contract: ReplayContract, workflow_contract: ReplayContract
    ) -> ReplayVerifierResult:
        client = AsyncOpenAI(api_key=self.settings.openai_api_key)
        response = await client.chat.completions.create(
            model=self.settings.openai_model,
            temperature=0,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Return only JSON with compatible, reason, risk, failed_constraints. "
                        "Be conservative. Do not approve medium or high risk replay."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "request_contract": request_contract.model_dump(mode="json"),
                            "workflow_contract": workflow_contract.model_dump(mode="json"),
                        }
                    ),
                },
            ],
            response_format={"type": "json_object"},
        )
        return ReplayVerifierResult(**parse_json_object(response.choices[0].message.content or "{}"))

    async def _openai_prompt_understanding(
        self, query: str, intent: CanonicalIntent, baseline: PromptUnderstanding
    ) -> PromptUnderstanding:
        client = AsyncOpenAI(api_key=self.settings.openai_api_key)
        response = await client.chat.completions.create(
            model=self.settings.openai_model,
            temperature=0,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Return only JSON matching PromptUnderstanding fields: intent_class, objective, "
                        "requested_operation, evidence_scope, output_type, actionability, risk_level, "
                        "confidence, ambiguities, should_clarify. Be conservative for factory operations."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "query": query,
                            "canonical_intent": intent.model_dump(mode="json"),
                            "baseline": baseline.model_dump(mode="json"),
                        }
                    ),
                },
            ],
            response_format={"type": "json_object"},
        )
        return PromptUnderstanding(**parse_json_object(response.choices[0].message.content or "{}"))

    async def _ollama_verify_replay(
        self, request_contract: ReplayContract, workflow_contract: ReplayContract
    ) -> ReplayVerifierResult:
        payload = {
            "model": self.settings.ollama_model,
            "stream": False,
            "format": "json",
            "prompt": (
                "Return only JSON with compatible, reason, risk, failed_constraints. "
                "Be conservative. Do not approve medium or high risk replay.\n"
                + json.dumps(
                    {
                        "request_contract": request_contract.model_dump(mode="json"),
                        "workflow_contract": workflow_contract.model_dump(mode="json"),
                    }
                )
            ),
            "options": {"temperature": 0},
        }
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(f"{self.settings.ollama_base_url}/api/generate", json=payload)
            response.raise_for_status()
        data = response.json()
        return ReplayVerifierResult(**parse_json_object(data.get("response") or data.get("thinking") or "{}"))

    async def _ollama_prompt_understanding(
        self, query: str, intent: CanonicalIntent, baseline: PromptUnderstanding
    ) -> PromptUnderstanding:
        payload = {
            "model": self.settings.ollama_model,
            "stream": False,
            "format": "json",
            "prompt": (
                "Return only JSON matching PromptUnderstanding fields: intent_class, objective, "
                "requested_operation, evidence_scope, output_type, actionability, risk_level, "
                "confidence, ambiguities, should_clarify. Be conservative for factory operations.\n"
                + json.dumps(
                    {
                        "query": query,
                        "canonical_intent": intent.model_dump(mode="json"),
                        "baseline": baseline.model_dump(mode="json"),
                    }
                )
            ),
            "options": {"temperature": 0},
        }
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(f"{self.settings.ollama_base_url}/api/generate", json=payload)
            response.raise_for_status()
        data = response.json()
        return PromptUnderstanding(**parse_json_object(data.get("response") or data.get("thinking") or "{}"))
