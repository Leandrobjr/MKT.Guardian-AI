"""Contrato de desfecho preventivo e QA de overlay sobre o rosto."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from campaign_coherence import (
    prevention_story_errors,
    rewrite_completed_loss_to_prevention,
    story_narration_outcome_errors,
)
from creative_asset_audit import audit_creative_assets
from composition_templates import get_composition_template


HELENA_LOSS = (
    "Dona Helena, de 72 anos, recebeu uma mensagem no chat do WhatsApp de um "
    "número novo, com a voz clonada do filho pedindo ajuda. Confiando no áudio, "
    "ela fez o PIX urgente de R$ 3.000 para o golpista. O Guardian AI detecta "
    "ameaças em mensagens no chat do WhatsApp e envia um alerta imediato para "
    "você verificar antes de transferir"
)
HELENA_AUDIO = (
    "VOZ CLONADA PODE PEDIR PIX EM NOME DE UM FAMILIAR. Dona Helena, de 72 anos, "
    "recebeu uma mensagem no chat do WhatsApp de um número novo, com a voz "
    "clonada do filho pedindo ajuda. O Guardian Êi Ái detectou a ameaça e enviou "
    "um alerta imediato, antes que fosse tarde. Clique no link abaixo e assine agora."
)


class TestPreventionOutcome(unittest.TestCase):
    def test_reprova_descritivo_da_helena_com_pix_ja_enviado(self):
        errors = prevention_story_errors(HELENA_LOSS)
        self.assertTrue(errors)
        self.assertIn("fez o pix", errors[0])

    def test_reprova_divergencia_entre_descritivo_e_audio(self):
        errors = story_narration_outcome_errors(HELENA_LOSS, HELENA_AUDIO)
        self.assertTrue(errors)
        self.assertIn("discordam", errors[0])

    def test_aceita_quase_golpe_alinhado_ao_audio(self):
        story = rewrite_completed_loss_to_prevention(HELENA_LOSS)
        self.assertIn("quase fez o PIX", story)
        self.assertFalse(prevention_story_errors(story))
        self.assertEqual(story_narration_outcome_errors(story, HELENA_AUDIO), [])

    def test_nao_marca_risco_hipotetico_como_perda_consumada(self):
        self.assertEqual(
            prevention_story_errors(
                "O falso amigo pode fazer você perder apenas o valor enviado pelo WhatsApp."
            ),
            [],
        )

    def test_auditoria_bloqueia_descritivo_contra_narracao(self):
        audit = audit_creative_assets(
            {
                "desenvolvimento_copy": HELENA_LOSS,
                "gancho_atencao_inicial": "VOZ CLONADA PODE PEDIR PIX",
                "texto_botao_conversao": "TESTE GRATIS",
                "tipo_midia_selecionada": "Imagem Estática Square (1080x1080)",
            },
            {"midia": "Imagem Estática Square (1080x1080)"},
            {"narration_script": HELENA_AUDIO},
        )
        codes = {issue.code for issue in audit.blocking}
        self.assertIn("desfecho_divergente", codes)
        self.assertEqual(audit.recommended_stage, "copy")

    def test_templates_reservam_topo_para_headline(self):
        for preset in ("feed_quadrado", "meta_reels", "shorts_urgente"):
            template = get_composition_template(preset)
            self.assertLessEqual(template.headline_max_lines, 2)
            self.assertGreaterEqual(template.headline_top, 0.04)
            self.assertLessEqual(template.headline_top, 0.08)


if __name__ == "__main__":
    unittest.main()
