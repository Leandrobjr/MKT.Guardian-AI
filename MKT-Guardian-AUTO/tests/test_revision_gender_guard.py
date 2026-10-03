import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from campaign_catalog import CampaignCatalog
from campaign_revision_service import CampaignRevisionService


class TestRevisionGenderGuard(unittest.TestCase):
    def test_revisao_corrige_headline_atual_da_filha_de_rafael(self):
        campaign = {
            "golpe": "grooming",
            "roteiro": (
                "Um estranho elogiou a filha de Seu Rafael no chat do WhatsApp "
                "e pediu foto."
            ),
            "metadata": {
                "headline": "SEU FILHO RECEBEU 'OI SUMIDO' DE N\u00daMERO DESCONHECIDO."
            },
        }
        result = CampaignRevisionService._resolve_headline(
            campaign,
            {},
            {"headline_escolhida": "HEADLINE ANTIGA"},
            card_message="Oi, sumido",
        )
        self.assertEqual(
            result,
            "SUA FILHA RECEBEU 'OI, SUMIDA' DE UM N\u00daMERO DESCONHECIDO.",
        )

    def test_catalogo_bloqueia_headline_incoerente(self):
        catalog = CampaignCatalog(tempfile.mkdtemp())
        config = {
            "_campaign_id": "camp_gender_guard",
            "publico_slug": "pais",
            "golpe_id": "grooming",
        }
        catalog.create(config)
        with self.assertRaisesRegex(ValueError, "g?nero da headline"):
            catalog.update(
                "camp_gender_guard",
                "AGUARDANDO_APROVACAO_FINAL",
                config,
                {
                    "gancho_atencao_inicial": "SEU FILHO RECEBEU UMA MENSAGEM",
                    "desenvolvimento_copy": "Um estranho chamou a filha de Rafael.",
                },
                {},
            )


    def test_catalogo_permite_aprovacao_humana_mesmo_com_headline_antiga(self):
        catalog = CampaignCatalog(tempfile.mkdtemp())
        config = {
            "_campaign_id": "camp_gender_approve",
            "publico_slug": "pais",
            "golpe_id": "grooming",
            "_approved_by": "11111111-1111-1111-1111-111111111111",
        }
        catalog.create(config)
        catalog.update(
            "camp_gender_approve",
            "AGUARDANDO_APROVACAO_FINAL",
            config,
            {
                "gancho_atencao_inicial": "SUA FILHA RECEBEU UMA MENSAGEM",
                "desenvolvimento_copy": "Um estranho chamou a filha de Rafael.",
            },
            {},
        )
        record = catalog.update(
            "camp_gender_approve",
            "APROVADA",
            config,
            {
                "gancho_atencao_inicial": "SEU FILHO RECEBEU UMA MENSAGEM",
                "desenvolvimento_copy": "Um estranho chamou a filha de Rafael.",
            },
            {},
        )
        self.assertEqual(record["status"], "APROVADA")



if __name__ == "__main__":
    unittest.main()
