"""A régua vira gate na auditoria: reprovar na régua bloqueia a campanha."""

import os
import shutil
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from creative_asset_audit import audit_creative_assets


class TestCreativeRulerGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.image = os.path.join(self.tmp, "campanha.jpg")
        Image.new("RGB", (1080, 1080), "white").save(self.image)
        self.config = {
            "publico_slug": "pais",
            "golpe_id": "falso_parente",
            "midia": "Imagem Estática Square (1080x1080)",
        }
        self.creative = {
            "gancho_atencao_inicial": "PIX URGENTE DO FILHO?",
            "desenvolvimento_copy": "Seu filho recebeu uma mensagem urgente no WhatsApp.",
            "texto_card_notificacao": "Deposite agora para iniciar a cirurgia.",
            "texto_botao_conversao": "TESTE GRÁTIS — PROTEJA SEU WHATSAPP AGORA!",
            "preset_midia": {"width": 1080, "height": 1080},
        }

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_regua_aprovada_nao_bloqueia(self):
        result = audit_creative_assets(
            self.creative,
            self.config,
            {"basename": "campanha", "static_image_file": self.image},
        )
        self.assertTrue(result.metrics["creative_ruler_passed"])
        self.assertTrue(result.ok)

    def test_regua_reprovada_bloqueia_com_codigo_proprio(self):
        creative = {
            **self.creative,
            "gancho_atencao_inicial": "",
            "desenvolvimento_copy": "",
            "texto_card_notificacao": "",
            "texto_botao_conversao": "",
        }
        result = audit_creative_assets(
            creative,
            self.config,
            {"basename": "campanha", "static_image_file": self.image},
        )
        self.assertFalse(result.ok)
        self.assertIn(
            "regua_criativa_abaixo_minimo",
            {issue.code for issue in result.blocking},
        )
        self.assertFalse(result.metrics["creative_ruler_passed"])


if __name__ == "__main__":
    unittest.main()
