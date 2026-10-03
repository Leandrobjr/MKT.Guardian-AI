import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from campaign_orchestrator import CampaignOrchestrator


class TestCampaignOrchestratorFlow(unittest.TestCase):
    def test_desktop_nao_bloqueia_worker_em_input_de_historia(self):
        orchestrator = CampaignOrchestrator.__new__(CampaignOrchestrator)
        original = os.environ.get("STORY_APPROVAL")
        os.environ["STORY_APPROVAL"] = "true"
        try:
            self.assertFalse(
                orchestrator._story_approval_enabled({"aprovacao_desktop": True})
            )
            self.assertTrue(
                orchestrator._story_approval_enabled({"aprovacao_terminal": True})
            )
        finally:
            if original is None:
                os.environ.pop("STORY_APPROVAL", None)
            else:
                os.environ["STORY_APPROVAL"] = original

    def test_corrige_headline_grooming_com_genero_da_filha(self):
        orchestrator = CampaignOrchestrator.__new__(CampaignOrchestrator)
        creative = {
            "gancho_atencao_inicial": "GRUPO N\u00c3O: OI SUMIDO NO PRIVADO DA SUA FILHA",
            "desenvolvimento_copy": "Um estranho enviou uma mensagem para a filha de Rafael.",
            "texto_card_notificacao": "Oi, sumido",
        }
        config = {"_campaign_contract": {"canonical_type_id": "grooming"}}

        result = orchestrator._sanitize_headline_semantics(creative, {}, config)

        self.assertEqual(
            result["gancho_atencao_inicial"],
            "ESTRANHO CHAMOU SUA FILHA NO PRIVADO \u2014 N\u00c3O NO GRUPO",
        )
        self.assertNotIn("SUMIDO", result["gancho_atencao_inicial"])


    def test_corrige_caso_real_sem_depender_do_contrato(self):
        orchestrator = CampaignOrchestrator.__new__(CampaignOrchestrator)
        creative = {
            "gancho_atencao_inicial": (
                "SEU FILHO RECEBEU 'OI SUMIDO' DE N\u00daMERO DESCONHECIDO."
            ),
            "desenvolvimento_copy": (
                "Um estranho elogiou a filha de Seu Rafael no chat do WhatsApp "
                "e pediu foto."
            ),
            "texto_card_notificacao": "Oi, sumido",
        }

        result = orchestrator._sanitize_headline_semantics(
            creative, {}, {"golpe_id": "grooming"}
        )

        self.assertEqual(
            result["gancho_atencao_inicial"],
            "SUA FILHA RECEBEU 'OI, SUMIDA' DE UM N\u00daMERO DESCONHECIDO.",
        )



if __name__ == "__main__":
    unittest.main()
