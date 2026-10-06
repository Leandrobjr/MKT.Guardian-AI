"""Roteamento de raciocinio multimodal via OpenCode com fallback Gemini."""

from __future__ import annotations

import base64
import os
import uuid
from dataclasses import dataclass
from typing import Any, Iterable

import requests

from env_loader import load_project_env

OPENCODE_CHAT_URL = "https://opencode.ai/zen/go/v1/chat/completions"
OPENCODE_RESPONSES_URL = "https://opencode.ai/zen/v1/responses"
DEFAULT_OPENCODE_MODEL = "gpt-6-luna"
_RESPONSES_PREFIXES = ("gpt-6", "gpt-5", "grok-", "muse-spark")


@dataclass(frozen=True)
class AIResponse:
    text: str
    provider: str
    model: str


class OpenCodeClientError(RuntimeError):
    """Falha segura ao consultar o provedor OpenCode."""


class OpenCodeClient:
    """Cliente OpenCode Zen: GPT-6 Luna (Responses) e chat/completions legado."""

    def __init__(self) -> None:
        load_project_env()
        self.api_key = os.getenv("OPENCODE_API_KEY", "").strip()
        self.base_url = os.getenv("OPENCODE_BASE_URL", OPENCODE_CHAT_URL).strip()
        self.responses_url = os.getenv(
            "OPENCODE_RESPONSES_URL", OPENCODE_RESPONSES_URL
        ).strip()
        self.model = os.getenv("OPENCODE_MODEL", DEFAULT_OPENCODE_MODEL).strip()
        self.session_id = os.getenv("OPENCODE_SESSION_ID", "").strip() or uuid.uuid4().hex
        self.timeout = max(
            10,
            min(int(os.getenv("OPENCODE_TIMEOUT_SECONDS", "120")), 180),
        )

    @property
    def enabled(self) -> bool:
        return bool(self.api_key and self.model and (self.base_url or self.responses_url))

    def _uses_responses_api(self) -> bool:
        model = self.model.casefold()
        return any(model.startswith(prefix) for prefix in _RESPONSES_PREFIXES)

    @staticmethod
    def _content_text(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(
                item.get("text", "")
                for item in content
                if isinstance(item, dict)
            )
        return ""

    @classmethod
    def _responses_text(cls, payload: dict[str, Any]) -> str:
        direct = str(payload.get("output_text") or "").strip()
        if direct:
            return direct
        chunks: list[str] = []
        for item in payload.get("output") or []:
            if not isinstance(item, dict):
                continue
            for part in item.get("content") or []:
                if not isinstance(part, dict):
                    continue
                if part.get("type") in {"output_text", "text"}:
                    chunks.append(str(part.get("text") or ""))
        if chunks:
            return "".join(chunks).strip()
        choices = payload.get("choices") or []
        message = choices[0].get("message") if choices else {}
        return cls._content_text((message or {}).get("content"))

    def complete(
        self,
        prompt: str,
        *,
        system_instruction: str = "",
        images: Iterable[tuple[bytes, str]] = (),
    ) -> AIResponse:
        if not self.enabled:
            raise OpenCodeClientError("OpenCode nao configurado.")
        media = list(images)
        if self._uses_responses_api():
            return self._complete_responses(prompt, system_instruction, media)
        return self._complete_chat(prompt, system_instruction, media)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "x-opencode-session": self.session_id,
        }

    def _complete_chat(
        self,
        prompt: str,
        system_instruction: str,
        images: list[tuple[bytes, str]],
    ) -> AIResponse:
        if not self.base_url.startswith("https://"):
            raise OpenCodeClientError("OPENCODE_BASE_URL deve usar HTTPS.")
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for data, mime_type in images:
            encoded = base64.b64encode(data).decode("ascii")
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{encoded}"},
                }
            )
        messages: list[dict[str, Any]] = []
        if system_instruction.strip():
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": content})
        try:
            response = requests.post(
                self.base_url,
                headers=self._headers(),
                json={
                    "model": self.model,
                    "messages": messages,
                    "temperature": 0.0,
                    "stream": False,
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
            choices = payload.get("choices") or []
            message = choices[0].get("message") if choices else {}
            text = self._content_text((message or {}).get("content"))
        except (OSError, ValueError, requests.RequestException) as exc:
            raise OpenCodeClientError(f"Falha na chamada OpenCode: {exc}") from exc
        if not text.strip():
            raise OpenCodeClientError("OpenCode retornou resposta vazia.")
        return AIResponse(text=text, provider="opencode", model=self.model)

    def _complete_responses(
        self,
        prompt: str,
        system_instruction: str,
        images: list[tuple[bytes, str]],
    ) -> AIResponse:
        if not self.responses_url.startswith("https://"):
            raise OpenCodeClientError("OPENCODE_RESPONSES_URL deve usar HTTPS.")
        parts: list[dict[str, Any]] = [{"type": "input_text", "text": prompt}]
        for data, mime_type in images:
            encoded = base64.b64encode(data).decode("ascii")
            parts.append(
                {
                    "type": "input_image",
                    "image_url": f"data:{mime_type};base64,{encoded}",
                }
            )
        payload: dict[str, Any] = {
            "model": self.model,
            "input": [{"role": "user", "content": parts}],
            "temperature": 0.0,
        }
        if system_instruction.strip():
            payload["instructions"] = system_instruction
        try:
            response = requests.post(
                self.responses_url,
                headers=self._headers(),
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
            body = response.json()
            text = self._responses_text(body if isinstance(body, dict) else {})
        except (OSError, ValueError, requests.RequestException) as exc:
            raise OpenCodeClientError(f"Falha na chamada OpenCode Responses: {exc}") from exc
        if not text.strip():
            raise OpenCodeClientError("OpenCode retornou resposta vazia.")
        return AIResponse(text=text, provider="opencode", model=self.model)


class HybridAIClient:
    """Usa GPT-6 Luna no OpenCode primeiro e Gemini como fallback controlado."""

    def __init__(
        self,
        gemini_client: Any,
        *,
        gemini_text_model: str,
        gemini_vision_model: str,
        opencode_client: OpenCodeClient | None = None,
    ) -> None:
        self.gemini_client = gemini_client
        self.gemini_text_model = gemini_text_model
        self.gemini_vision_model = gemini_vision_model
        self.opencode = opencode_client or OpenCodeClient()
        self.last_provider = ""

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str = "",
        fallback_config: Any = None,
        force_gemini: bool = False,
    ) -> AIResponse:
        if self.opencode.enabled and not force_gemini:
            try:
                result = self.opencode.complete(
                    prompt,
                    system_instruction=system_instruction,
                )
                self.last_provider = result.provider
                return result
            except OpenCodeClientError:
                pass

        response = self.gemini_client.models.generate_content(
            model=self.gemini_text_model,
            contents=prompt,
            config=fallback_config,
        )
        result = AIResponse(
            text=getattr(response, "text", "") or "",
            provider="gemini",
            model=self.gemini_text_model,
        )
        self.last_provider = result.provider
        return result

    def generate_vision(
        self,
        prompt: str,
        media_files: Iterable[tuple[bytes, str]],
        *,
        force_gemini: bool = False,
    ) -> AIResponse:
        if self.opencode.enabled and not force_gemini:
            try:
                result = self.opencode.complete(prompt, images=media_files)
                self.last_provider = result.provider
                return result
            except OpenCodeClientError:
                pass

        from google.genai import types

        parts = [
            types.Part.from_bytes(data=data, mime_type=mime_type)
            for data, mime_type in media_files
        ]
        response = self.gemini_client.models.generate_content(
            model=self.gemini_vision_model,
            contents=[prompt, *parts],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            ),
        )
        result = AIResponse(
            text=getattr(response, "text", "") or "",
            provider="gemini",
            model=self.gemini_vision_model,
        )
        self.last_provider = result.provider
        return result
