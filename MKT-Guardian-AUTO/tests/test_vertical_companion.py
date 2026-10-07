"""Contrato do companion vertical 9:16 gerado junto com a campanha square."""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from campaign_catalog import CampaignCatalog
from channel_presets import resolve_channel_preset, resolve_vertical_companion_preset
from mkt_agent_01 import MediaFactory


class TestVerticalCompanion(unittest.TestCase):
    def test_preset_vertical_e_9x16(self):
        preset = resolve_vertical_companion_preset()
        self.assertEqual(preset["preset_id"], "meta_reels")
        self.assertEqual(preset["width"], 1080)
        self.assertEqual(preset["height"], 1920)
        self.assertEqual(preset["aspect_ratio"], "9:16")

    def test_factory_emite_companion_so_no_square(self):
        factory = MediaFactory.__new__(MediaFactory)
        factory.preset_midia = resolve_channel_preset(
            "Meta Ads (Instagram/Facebook)",
            "Imagem Estática Square (1080x1080)",
        )
        self.assertTrue(factory._should_emit_vertical_companion())
        factory.preset_midia = resolve_vertical_companion_preset()
        self.assertFalse(factory._should_emit_vertical_companion())

    def test_catalogo_guarda_path_vertical(self):
        tmp = tempfile.mkdtemp()
        catalog = CampaignCatalog(tmp)
        config = {
            "publico_slug": "idosos",
            "golpe_id": "falso_parente",
            "canal": "Meta Ads",
            "midia": "Imagem Estática Square (1080x1080)",
            "preset_midia": resolve_channel_preset(
                "Meta Ads (Instagram/Facebook)",
                "Imagem Estática Square (1080x1080)",
            ),
        }
        campaign_id = catalog.create(config)
        vertical = os.path.join(tmp, "peca_9x16.mp4")
        with open(vertical, "wb") as file:
            file.write(b"0000")
        catalog.update(
            campaign_id,
            "AGUARDANDO_APROVACAO_FINAL",
            config,
            {"gancho_atencao_inicial": "ALERTA", "desenvolvimento_copy": "quase fez o PIX"},
            {
                "static_image_file": os.path.join(tmp, "peca.jpg"),
                "commercial_video_file": os.path.join(tmp, "peca.mp4"),
                "vertical_video_file": vertical,
                "vertical_image_file": os.path.join(tmp, "peca_9x16.jpg"),
            },
        )
        current = catalog.get(campaign_id)
        self.assertTrue(current["vertical_asset_path"].endswith("peca_9x16.mp4"))
        self.assertTrue(current["media_generation"]["vertical_available"])

    def test_produce_vertical_grava_jpg_1080x1920(self):
        tmp = tempfile.mkdtemp()
        base = os.path.join(tmp, "base.jpg")
        Image.new("RGB", (1080, 1920), (80, 40, 30)).save(base, "JPEG")
        factory = MediaFactory.__new__(MediaFactory)
        factory.output_dir = tmp
        factory.work_dir = tmp
        factory.preset_midia = resolve_channel_preset(
            "Meta Ads (Instagram/Facebook)",
            "Imagem Estática Square (1080x1080)",
        )
        factory.canvas_width = 1080
        factory.canvas_height = 1080
        factory.card_body_font_size = 19
        factory.cta_font_size_override = None
        factory.url_font_size_override = None
        factory.url_bottom_padding_override = None

        def fake_layout(_src, dst, *_args, **_kwargs):
            Image.new(
                "RGB",
                (factory.canvas_width, factory.canvas_height),
                (10, 10, 10),
            ).save(dst, "JPEG")

        factory._apply_pillow_layout = fake_layout
        names = {
            "vertical_image": os.path.join(tmp, "out_9x16.jpg"),
            "vertical_video": os.path.join(tmp, "out_9x16.mp4"),
            "vertical_overlay_png": os.path.join(tmp, "ov_9x16.png"),
        }
        with patch.object(factory, "_audio_ok", return_value=False):
            produced = factory._produce_vertical_companion(
                base_image=base,
                audio="",
                names=names,
                headline="VOZ CLONADA PODE PEDIR PIX",
                alerta="Mãe, preciso de PIX urgente",
                solucao="Guardian AI detecta ameaças e envia um alerta imediato",
                cta="TESTE GRÁTIS",
                url="https://guardian-ai.app",
                frases=["PIX urgente"],
            )
        self.assertTrue(os.path.isfile(produced["vertical_image_file"]))
        with Image.open(produced["vertical_image_file"]) as image:
            self.assertEqual(image.size, (1080, 1920))
        self.assertEqual(factory.canvas_width, 1080)
        self.assertEqual(factory.canvas_height, 1080)


class TestDesktopVerticalExportContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "desktop", "app.js"), encoding="utf-8") as file:
            cls.source = file.read()
        with open(os.path.join(root, "desktop", "index.html"), encoding="utf-8") as file:
            cls.html = file.read()

    def test_desktop_exporta_vertical_e_publica_feed(self):
        self.assertIn("function verticalStoragePath", self.source)
        self.assertIn("function canExportVertical", self.source)
        self.assertIn("vertical_storage_path", self.source)
        self.assertIn("export-vertical-button", self.source)
        self.assertIn("Exportar 9:16 Reels/TikTok", self.html)
        self.assertIn("export-vertical-button", self.html)


if __name__ == "__main__":
    unittest.main()
