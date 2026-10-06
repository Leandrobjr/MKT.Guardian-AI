"""Reframe determinístico: headline nao cobre rosto nem celular."""

import os
import sys
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from overlay_safe_frame import (
    card_top_from_template,
    estimate_face_box,
    headline_band_from_template,
    reframe_subject_for_overlay,
)


def _closeup(width: int = 1080, height: int = 1080) -> Image.Image:
    image = Image.new("RGB", (width, height), (230, 230, 235))
    draw = ImageDraw.Draw(image)
    draw.ellipse((380, 20, 700, 280), fill=(196, 142, 110))
    draw.rectangle((500, 260, 580, 430), fill=(196, 142, 110))
    draw.rounded_rectangle((520, 390, 620, 560), radius=18, fill=(30, 30, 30))
    return image


class TestOverlaySafeFrame(unittest.TestCase):
    def test_desce_rosto_para_baixo_da_headline(self):
        source = _closeup()
        before = estimate_face_box(source)
        self.assertIsNotNone(before)
        self.assertLess(before[1], int(1080 * 0.08))

        framed = reframe_subject_for_overlay(
            source, 1080, 1080, headline_band=0.22, card_top=0.66
        )
        after = estimate_face_box(framed)
        self.assertIsNotNone(after)
        self.assertGreaterEqual(after[1], int(1080 * 0.20))
        self.assertLess(after[3], int(1080 * 0.66))

    def test_nao_distorce_quando_a_imagem_e_vertical(self):
        source = _closeup(1080, 1920)
        framed = reframe_subject_for_overlay(source, 1080, 1080, 0.22, 0.66)
        self.assertEqual(framed.size, (1080, 1080))

    def test_template_expoe_faixa_da_headline(self):
        self.assertEqual(headline_band_from_template({"headline_band": 0.24}), 0.24)
        self.assertEqual(
            card_top_from_template({"card_regions": [[0.04, 0.665, 0.96, 0.755]]}),
            0.665,
        )


if __name__ == "__main__":
    unittest.main()
