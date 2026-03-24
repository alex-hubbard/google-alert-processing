import asyncio
import json
import re
from datetime import datetime, timedelta
from typing import Any

from aiolimiter import AsyncLimiter
from openai import AsyncOpenAI

from app.config import settings
from app.extraction.prompts import SYSTEM_PROMPT, user_prompt
from app.extraction.validate import validate_extraction


def _strip_json_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    return t.strip()


class CborgExtractor:
    def __init__(self) -> None:
        if not settings.cborg_api_key:
            raise RuntimeError("CBORG_API_KEY is not set")
        self._client = AsyncOpenAI(
            api_key=settings.cborg_api_key,
            base_url=settings.cborg_base_url.rstrip("/"),
        )
        self._model = settings.cborg_model
        rpm = max(1, settings.cborg_requests_per_minute)
        self._limiter = AsyncLimiter(rpm, timedelta(minutes=1).total_seconds())

    async def extract(
        self,
        subject: str,
        body_text: str,
        source_urls: list[str],
    ) -> tuple[dict[str, Any] | None, str, str | None]:
        """
        Returns (parsed dict or None, raw model output, validation_error).
        """
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": user_prompt(subject, body_text, source_urls),
            },
        ]
        async with self._limiter:
            resp = await self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                temperature=0.0,
            )
        raw = resp.choices[-1].message.content or ""
        cleaned = _strip_json_fence(raw)
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as e:
            return None, raw, f"JSON parse error: {e}"

        if not isinstance(data, dict):
            return None, raw, "Model output was not a JSON object"

        ok, err = validate_extraction(data)
        if not ok:
            return None, raw, err
        return data, raw, None

    async def extract_batch(
        self,
        items: list[tuple[str, str, str, list[str]]],
    ) -> list[tuple[str, dict[str, Any] | None, str, str | None]]:
        """
        Each item: (alert_id, subject, body, urls).
        Returns list of (alert_id, parsed, raw, validation_error).
        """
        sem = asyncio.Semaphore(3)

        async def one(
            item: tuple[str, str, str, list[str]],
        ) -> tuple[str, dict[str, Any] | None, str, str | None]:
            aid, subj, body, urls = item
            async with sem:
                parsed, raw, verr = await self.extract(subj, body, urls)
                return aid, parsed, raw, verr

        return await asyncio.gather(*[one(i) for i in items])
