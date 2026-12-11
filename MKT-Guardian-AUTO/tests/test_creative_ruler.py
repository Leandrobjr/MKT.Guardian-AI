"""Testes da régua de qualidade do criativo (creative_ruler.py)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from creative_ruler import evaluate_creative_ruler


GOOD_CREATIVE = {
    "gancho_atencao_inicial": "PIX URGENTE DO FILHO?",
    "desenvolvimento_copy": "Seu filho recebeu uma mensagem urgente no WhatsApp pedindo PIX.",
    "texto_card_notificacao": "Deposite agora para iniciar a cirurgia.",
    "texto_botao_conversao": "TESTE GRÁTIS — PROTEJA SEU WHATSAPP AGORA!",
    "chamada_para_acao_cta": "Proteja seu WhatsApp agora.",
}


class TestCreativeRuler(unittest.TestCase):
    def test_criativo_bom_passa(self):
        result = evaluate_creative_ruler(GOOD_CREATIVE)
        self.assertTrue(result["passed"])
        self.assertGreaterEqual(result["total"], 18)
        for score in result["scores"].values():
            self.assertGreaterEqual(score, 3)

    def test_sem_cta_reprova(self):
        creative = {**GOOD_CREATIVE, "texto_botao_conversao": "", "chamada_para_acao_cta": ""}
        result = evaluate_creative_ruler(creative)
        self.assertFalse(result["passed"])
        self.assertEqual(result["scores"]["cta"], 0)

    def test_sem_gancho_reprova(self):
        creative = {**GOOD_CREATIVE, "gancho_atencao_inicial": ""}
        result = evaluate_creative_ruler(creative)
        self.assertFalse(result["passed"])
        self.assertLess(result["scores"]["gancho_3s"], 3)

    def test_promessa_exagerada_tira_credibilidade(self):
        creative = {**GOOD_CREATIVE, "desenvolvimento_copy": "Ganhe dinheiro com 100% garantido."}
        result = evaluate_creative_ruler(creative)
        self.assertLess(result["scores"]["credibilidade"], 3)

    def test_criativo_vazio_reprova(self):
        result = evaluate_creative_ruler({})
        self.assertFalse(result["passed"])
        # Sem texto nem vídeo, o 6º critério vale 0, não 3 neutro.
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["scores"]["formato_movimento"], 0)

    def test_sem_dados_de_video_formato_neutro(self):
        # Régua de texto antiga continua valendo: sem dado de vídeo,
        # o 6º critério é neutro (3) e não bloqueia sozinho.
        result = evaluate_creative_ruler(GOOD_CREATIVE)
        self.assertEqual(result["scores"]["formato_movimento"], 3)
        self.assertTrue(result["passed"])

    def test_original_dona_helena_reprova(self):
        # O caso real de 09/12/2026: texto 24/25, mas quadrado,
        # 40,7s, 1 cena, foto parada. Com o 6º critério, reprova.
        creative = {
            **GOOD_CREATIVE,
            "duracao_segundos": 40.7,
            "largura": 1080,
            "altura": 1080,
            "numero_cenas": 1,
            "tipo_movimento": "foto_parada",
        }
        result = evaluate_creative_ruler(creative)
        self.assertEqual(result["scores"]["formato_movimento"], 0)
        self.assertFalse(result["passed"])
        self.assertIn("formato_movimento", result["blocking_code"])

    def test_original_24s_quadrado_tambem_reprova(self):
        creative = {
            **GOOD_CREATIVE,
            "duracao_segundos": 24.0,
            "largura": 1080,
            "altura": 1080,
            "numero_cenas": 1,
            "tipo_movimento": "foto_parada",
        }
        result = evaluate_creative_ruler(creative)
        self.assertEqual(result["scores"]["formato_movimento"], 0)
        self.assertFalse(result["passed"])

    def test_remake_dona_helena_passa(self):
        # O remake de 09/12/2026: vertical 9:16, 15s, 3 cenas,
        # só zoom lento — 4/5 no formato, passa no total 22/30.
        creative = {
            **GOOD_CREATIVE,
            "duracao_segundos": 15.0,
            "largura": 1080,
            "altura": 1920,
            "numero_cenas": 3,
            "tipo_movimento": "zoom_lento",
        }
        result = evaluate_creative_ruler(creative)
        self.assertEqual(result["scores"]["formato_movimento"], 4)
        self.assertTrue(result["passed"])
        self.assertGreaterEqual(result["total"], 22)
        self.assertEqual(result["max_total"], 30)

    def test_video_real_ideal_tira_5_no_formato(self):
        creative = {
            **GOOD_CREATIVE,
            "duracao_segundos": 14.0,
            "largura": 1080,
            "altura": 1920,
            "numero_cenas": 3,
            "tipo_movimento": "video_real",
        }
        result = evaluate_creative_ruler(creative)
        self.assertEqual(result["scores"]["formato_movimento"], 5)
        self.assertTrue(result["passed"])


if __name__ == "__main__":
    unittest.main()
