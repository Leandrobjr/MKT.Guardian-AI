import unittest

from mkt_agent_01 import MediaFactory
from tts_narration import (
    build_narration_script,
    narration_matches_headline,
    narration_quality_errors,
    narration_sales_contract_errors,
)


class TestNarrationContract(unittest.TestCase):
    @staticmethod
    def _trim(text, _preset):
        return text

    def test_roteiro_tts_comeca_pela_headline_corrigida(self):
        headline = "SUA FILHA RECEBEU 'OI, SUMIDA' DE UM N?MERO DESCONHECIDO."
        script = build_narration_script(
            headline,
            "Um estranho elogiou a filha de Seu Rafael e pediu foto.",
            self._trim,
            {},
        )
        self.assertTrue(narration_matches_headline(script, headline))
        self.assertNotIn("NO GRUPO", script.upper())
        self.assertNotIn("SEU FILHO", script.upper())
        self.assertEqual(narration_quality_errors(script), [])
        self.assertEqual(narration_sales_contract_errors(script), [])
        self.assertIn("alerta imediato", script.casefold())
        self.assertIn("antes que fosse tarde", script.casefold())
        self.assertIn("assine agora", script.casefold())
        self.assertNotIn("..", script)

    def test_bloqueia_narracao_sem_proposta_de_valor(self):
        errors = narration_sales_contract_errors(
            "SUA FILHA RECEBEU UMA MENSAGEM. Clique no link abaixo e assine agora."
        )
        self.assertIn("produto Guardian AI ausente", errors)
        self.assertTrue(any("alerta" in error for error in errors))


    def test_bloqueia_audio_antigo_com_headline_removida(self):
        headline = "SUA FILHA RECEBEU 'OI, SUMIDA' DE UM N?MERO DESCONHECIDO."
        stale_script = "NO GRUPO, N?O! SEU FILHO RECEBEU OI SUMIDO."
        self.assertFalse(narration_matches_headline(stale_script, headline))

    def test_detecta_pontuacao_duplicada_e_fragmento(self):
        errors = narration_quality_errors(
            "HEADLINE.. Hist?ria correta. O. Clique no link abaixo."
        )
        self.assertIn("pontua\u00e7\u00e3o duplicada", errors)
        self.assertIn("palavra isolada por truncamento", errors)


    def test_fabrica_guarda_exatamente_o_roteiro_enviado_ao_tts(self):
        factory = MediaFactory.__new__(MediaFactory)
        factory.preset_midia = {}
        headline = "SUA FILHA RECEBEU UMA MENSAGEM SUSPEITA"
        script = factory._build_narration_for_tts(
            {
                "gancho_atencao_inicial": headline,
                "desenvolvimento_copy": "Um estranho chamou a filha de Rafael.",
            }
        )
        self.assertEqual(factory.last_narration_script, script)
        self.assertTrue(narration_matches_headline(script, headline))



if __name__ == "__main__":
    unittest.main()
