"""Testes do roteamento OpenCode (Haiku padrao) com fallback Gemini."""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from opencode_client import (
    DEFAULT_OPENCODE_MODEL,
    DEFAULT_OPENCODE_POLISH_MODEL,
    OPENCODE_CHAT_URL,
    OPENCODE_ZEN_CHAT_URL,
    AIResponse,
    HybridAIClient,
    OpenCodeClient,
    OpenCodeClientError,
)


class _FakeHTTPResponse:
    def __init__(self, payload, status_code=200, text=""):
        self.payload = payload
        self.status_code = status_code
        self.text = text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")
        return None

    def json(self):
        return self.payload


class _FakeGeminiModels:
    def __init__(self):
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text='{"overall_score": 9}')


class _FakeGeminiClient:
    def __init__(self):
        self.models = _FakeGeminiModels()


class _DisabledOpenCode:
    enabled = False


class _FailingOpenCode:
    enabled = True

    def complete(self, *_args, **_kwargs):
        raise OpenCodeClientError("indisponivel")


def _client(model: str) -> OpenCodeClient:
    client = OpenCodeClient.__new__(OpenCodeClient)
    client.api_key = "secret"
    client.base_url = "https://opencode.example/v1/chat/completions"
    client.responses_url = "https://opencode.example/v1/responses"
    client.model = model
    client.polish_model = DEFAULT_OPENCODE_POLISH_MODEL
    client.session_id = "test-session"
    client.timeout = 120
    return client


class TestOpenCodeClient(unittest.TestCase):
    def test_modelo_legado_usa_chat_completions(self):
        client = _client("deepseek-v4-flash-vision-exp")
        with patch(
            "opencode_client.requests.post",
            return_value=_FakeHTTPResponse(
                {"choices": [{"message": {"content": '{"ok": true}'}}]}
            ),
        ) as post:
            result = client.complete(
                "Avalie a imagem.",
                images=[(b"image-bytes", "image/jpeg")],
            )

        self.assertEqual(result.provider, "opencode")
        self.assertEqual(result.text, '{"ok": true}')
        payload = post.call_args.kwargs["json"]
        self.assertEqual(post.call_args.args[0], client.base_url)
        self.assertEqual(payload["model"], "deepseek-v4-flash-vision-exp")
        self.assertEqual(post.call_args.kwargs["headers"]["x-opencode-session"], "test-session")
        self.assertEqual(payload["messages"][0]["role"], "user")
        self.assertTrue(
            payload["messages"][0]["content"][1]["image_url"]["url"].startswith(
                "data:image/jpeg;base64,"
            )
        )

    def test_gpt6_luna_usa_responses_api(self):
        client = _client("gpt-6-luna")
        with patch(
            "opencode_client.requests.post",
            return_value=_FakeHTTPResponse({"output_text": '{"ok": true}'}),
        ) as post:
            result = client.complete(
                "Avalie a imagem.",
                system_instruction="Seja preciso.",
                images=[(b"image-bytes", "image/jpeg")],
            )

        self.assertEqual(result.provider, "opencode")
        self.assertEqual(result.model, "gpt-6-luna")
        self.assertEqual(result.text, '{"ok": true}')
        self.assertEqual(post.call_args.args[0], client.responses_url)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["model"], "gpt-6-luna")
        self.assertEqual(payload["instructions"], "Seja preciso.")
        parts = payload["input"][0]["content"]
        self.assertEqual(parts[0]["type"], "input_text")
        self.assertEqual(parts[1]["type"], "input_image")
        self.assertTrue(parts[1]["image_url"].startswith("data:image/jpeg;base64,"))

    def test_responses_le_output_aninhado(self):
        client = _client("gpt-6-luna")
        with patch(
            "opencode_client.requests.post",
            return_value=_FakeHTTPResponse(
                {
                    "output": [
                        {
                            "content": [
                                {"type": "output_text", "text": "nota 9"},
                            ]
                        }
                    ]
                }
            ),
        ):
            result = client.complete("QA da peca.")
        self.assertEqual(result.text, "nota 9")

    def test_padrao_haiku_e_polish_sonnet(self):
        self.assertEqual(DEFAULT_OPENCODE_MODEL, "claude-haiku-5-5")
        self.assertEqual(DEFAULT_OPENCODE_POLISH_MODEL, "claude-sonnet-5-5")
        with patch("opencode_client.load_project_env", return_value=None), patch.dict(
            os.environ, {"OPENCODE_API_KEY": "secret"}, clear=True
        ):
            client = OpenCodeClient()
        self.assertEqual(client.model, "claude-haiku-5-5")
        self.assertEqual(client.polish_model, "claude-sonnet-5-5")
        self.assertEqual(client.base_url, OPENCODE_CHAT_URL)

    def test_override_env_modelo_e_polish(self):
        env = {
            "OPENCODE_API_KEY": "secret",
            "OPENCODE_MODEL": "gpt-6-luna",
            "OPENCODE_POLISH_MODEL": "claude-sonnet-5-5",
        }
        with patch("opencode_client.load_project_env", return_value=None), patch.dict(
            os.environ, env, clear=True
        ):
            client = OpenCodeClient()
        self.assertEqual(client.model, "gpt-6-luna")
        self.assertEqual(client.polish_model, "claude-sonnet-5-5")

    def test_fallback_go_para_zen_modelo_nao_incluido(self):
        client = _client("claude-sonnet-5-5")
        client.base_url = OPENCODE_CHAT_URL
        erro_go = _FakeHTTPResponse(
            {},
            status_code=400,
            text="Model claude-sonnet-5-5 isn't included in OpenCode Go.",
        )
        ok_zen = _FakeHTTPResponse(
            {"choices": [{"message": {"content": "lapidado"}}]}
        )
        with patch(
            "opencode_client.requests.post", side_effect=[erro_go, ok_zen]
        ) as post:
            result = client.complete("Lapidate o roteiro vencedor.")
        self.assertEqual(result.text, "lapidado")
        self.assertEqual(result.model, "claude-sonnet-5-5")
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args_list[0].args[0], OPENCODE_CHAT_URL)
        self.assertEqual(post.call_args_list[1].args[0], OPENCODE_ZEN_CHAT_URL)

    def test_haiku_usa_chat_no_go_sem_fallback(self):
        client = _client("claude-haiku-5-5")
        client.base_url = OPENCODE_CHAT_URL
        with patch(
            "opencode_client.requests.post",
            return_value=_FakeHTTPResponse(
                {"choices": [{"message": {"content": "roteiro"}}]}
            ),
        ) as post:
            result = client.complete("Crie o roteiro.")
        self.assertEqual(result.text, "roteiro")
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[0], OPENCODE_CHAT_URL)
        self.assertEqual(post.call_args.kwargs["json"]["model"], "claude-haiku-5-5")

    def test_fallback_gemini_quando_opencode_falha(self):
        gemini = _FakeGeminiClient()
        router = HybridAIClient(
            gemini,
            gemini_text_model="gemini-3.1-flash-lite",
            gemini_vision_model="gemini-3.6-flash",
            opencode_client=_FailingOpenCode(),
        )

        result = router.generate_vision("Avalie.", [(b"image", "image/jpeg")])

        self.assertEqual(result, AIResponse(
            text='{"overall_score": 9}',
            provider="gemini",
            model="gemini-3.6-flash",
        ))
        self.assertEqual(gemini.models.calls[0]["model"], "gemini-3.6-flash")

    def test_fallback_gemini_quando_opencode_nao_configurado(self):
        gemini = _FakeGeminiClient()
        router = HybridAIClient(
            gemini,
            gemini_text_model="gemini-3.1-flash-lite",
            gemini_vision_model="gemini-3.6-flash",
            opencode_client=_DisabledOpenCode(),
        )

        result = router.generate_text("Crie um JSON.", fallback_config=None)

        self.assertEqual(result.provider, "gemini")
        self.assertEqual(gemini.models.calls[0]["model"], "gemini-3.1-flash-lite")


if __name__ == "__main__":
    unittest.main()
