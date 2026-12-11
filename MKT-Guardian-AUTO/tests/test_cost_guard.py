"""Testes da trava de custo da Fase 1 (cost_guard.py)."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cost_guard import (
    budget_status,
    cache_key,
    check_simple_video_budget,
    check_static_budget,
    elevenlabs_allowed,
    estimate_cost,
    expensive_video_allowed,
    tts_default_mode,
    monthly_total,
    record_cost,
)


class TestCostGuard(unittest.TestCase):
    def test_kling_bloqueado_por_padrao(self):
        # Sem MKT_ALLOW_KLING, vídeo caro nunca é liberado.
        os.environ.pop("MKT_ALLOW_KLING", None)
        os.environ.pop("MKT_KLING_APPROVED_IDS", None)
        os.environ.pop("MKT_KLING_APPROVED_FOR", None)
        self.assertFalse(expensive_video_allowed("campanha-123"))

    def test_kling_liberado_so_com_aprovacao_explicita(self):
        os.environ["KLING_ENABLED"] = "true"
        os.environ["MKT_ALLOW_KLING"] = "true"
        os.environ["MKT_KLING_APPROVED_IDS"] = "campanha-123,campanha-999"
        try:
            self.assertTrue(expensive_video_allowed("campanha-123"))
            self.assertFalse(expensive_video_allowed("campanha-outra"))
        finally:
            os.environ.pop("KLING_ENABLED", None)
            os.environ.pop("MKT_ALLOW_KLING", None)
            os.environ.pop("MKT_KLING_APPROVED_IDS", None)

    def test_meta_estatico_e_video_simples(self):
        ok, _msg = check_static_budget(0.15)
        self.assertTrue(ok)
        ok, _msg = check_static_budget(0.65)
        self.assertFalse(ok)
        ok, _msg = check_simple_video_budget(0.90)
        self.assertTrue(ok)
        ok, _msg = check_simple_video_budget(3.50)
        self.assertFalse(ok)

    def test_cache_tem_mesma_chave_para_mesmo_texto(self):
        self.assertEqual(cache_key("mesmo texto", "1K"), cache_key("mesmo texto", "1K"))
        self.assertNotEqual(cache_key("texto A", "1K"), cache_key("texto B", "1K"))

    def test_registro_e_soma_do_mes(self):
        with tempfile.TemporaryDirectory() as directory:
            os.environ["MKT_COST_LEDGER_PATH"] = os.path.join(directory, "custo.jsonl")
            try:
                record_cost("camp-1", "gemini_image_1k", 0.15, provider="gemini")
                record_cost("camp-1", "chirp_tts_1000_chars", 0.09, provider="chirp")
                # Item do cache custa zero, mesmo com preço estimado.
                record_cost("camp-1", "gemini_image_1k", 0.15, provider="gemini", cached=True)
                self.assertAlmostEqual(monthly_total(), 0.24)
                status = budget_status()
                self.assertEqual(status["orcamento_brl"], 200.0)
                self.assertFalse(status["estourou"])
            finally:
                os.environ.pop("MKT_COST_LEDGER_PATH", None)


    def test_elevenlabs_e_narracao_oficial_aprovada(self):
        # Aprovado em 2026-12-11: padrão ligado, modo elevenlabs,
        # custo estimado realista (~US$ 0,08/1k chars x R$ 5,50).
        os.environ.pop("MKT_ALLOW_ELEVENLABS", None)
        os.environ.pop("AUDIO_TTS_MODE", None)
        self.assertTrue(elevenlabs_allowed())
        self.assertEqual(tts_default_mode(), "elevenlabs")
        self.assertAlmostEqual(
            estimate_cost("elevenlabs_tts_1000_chars", prices={"elevenlabs_tts_1000_chars": 0.44}),
            0.44,
        )


if __name__ == "__main__":
    unittest.main()
