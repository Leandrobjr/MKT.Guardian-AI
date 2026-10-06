"""Contrato do stack de imagem Nano Banana Pro e Kling desligado."""

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mkt_agent_01 import env_flag, resolve_image_generation_config


class TestMediaImageStack(unittest.TestCase):
    def test_kling_desligado_por_padrao(self):
        env = os.environ.copy()
        env.pop("KLING_ENABLED", None)
        with patch.dict(os.environ, env, clear=True):
            self.assertFalse(env_flag("KLING_ENABLED", default=False))

    def test_kling_enabled_true(self):
        with patch.dict(os.environ, {"KLING_ENABLED": "true"}):
            self.assertTrue(env_flag("KLING_ENABLED", default=False))

    def test_kling_enabled_false(self):
        with patch.dict(os.environ, {"KLING_ENABLED": "false"}):
            self.assertFalse(env_flag("KLING_ENABLED", default=False))

    def test_imagem_pro_usa_aspecto_do_preset_e_2k(self):
        env = os.environ.copy()
        env.pop("GEMINI_IMAGE_ASPECT_RATIO", None)
        env["GEMINI_IMAGE_SIZE"] = "2K"
        with patch.dict(os.environ, env, clear=True):
            cfg = resolve_image_generation_config({"aspect_ratio": "9:16"})
        self.assertEqual(cfg.image_config.aspect_ratio, "9:16")
        self.assertEqual(cfg.image_config.image_size, "2K")
        self.assertEqual(cfg.response_modalities, ["TEXT", "IMAGE"])

    def test_imagem_pro_respeita_env_de_aspecto(self):
        with patch.dict(
            os.environ,
            {"GEMINI_IMAGE_ASPECT_RATIO": "16:9", "GEMINI_IMAGE_SIZE": "4K"},
        ):
            cfg = resolve_image_generation_config({"aspect_ratio": "9:16"})
        self.assertEqual(cfg.image_config.aspect_ratio, "16:9")
        self.assertEqual(cfg.image_config.image_size, "4K")


if __name__ == "__main__":
    unittest.main()
