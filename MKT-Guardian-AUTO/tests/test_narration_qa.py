"""Testes do gate de narração (narration_qa.py), Fase 1."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from narration_qa import (
    audit_narration,
    check_diction,
    check_segment_loudness,
    normalize_word,
    sanitize_elevenlabs_text,
    strip_audio_tags,
)

SCRIPT = (
    "Uma voz clonada pode pedir PIX! Dona Helena, 72 anos, recebeu "
    "um áudio pedindo PIX. Era a voz clonada. O Guardian AI detectou "
    "e alertou! Teste grátis, proteja seu WhatsApp!"
)


def heard(text, prob=0.98):
    return [(word, prob) for word in text.split()]


class TestSanitize(unittest.TestCase):
    def test_remove_urgent_e_rushed_do_inicio(self):
        self.assertEqual(
            sanitize_elevenlabs_text("[urgent] Voz clonada pode pedir PIX!"),
            "Voz clonada pode pedir PIX!",
        )
        self.assertEqual(
            sanitize_elevenlabs_text("[rushed] [urgent] Alerta!"),
            "Alerta!",
        )

    def test_remove_slowly_em_qualquer_lugar(self):
        self.assertEqual(
            sanitize_elevenlabs_text("Era [slowly] a voz clonada."),
            "Era a voz clonada.",
        )

    def test_mantem_outras_marcas(self):
        self.assertIn(
            "[excited]",
            sanitize_elevenlabs_text("[excited] O Guardian AI detectou!"),
        )

    def test_strip_audio_tags(self):
        self.assertEqual(
            strip_audio_tags("[excited] O Guardian AI detectou!"),
            "O Guardian AI detectou!",
        )


class TestDiction(unittest.TestCase):
    def test_diccao_correta_passa(self):
        self.assertEqual(check_diction(SCRIPT, heard(SCRIPT)), [])

    def test_palavra_trocada_bloqueia(self):
        # O defeito real de 2026-12-11: "Voz clonada pode pedir"
        # ouvido como "Você clonada primeiro".
        garbled = SCRIPT.replace(
            "Uma voz clonada pode pedir", "Você clonada primeiro"
        )
        issues = check_diction(SCRIPT, heard(garbled))
        self.assertTrue(issues)
        self.assertIn("voz", {issue["esperado"] for issue in issues})

    def test_probabilidade_baixa_bloqueia(self):
        words = heard(SCRIPT)
        words = [
            (word, 0.40 if word == "clonada" else prob)
            for word, prob in words
        ]
        issues = check_diction(SCRIPT, words)
        self.assertTrue(
            any(issue["tipo"] == "probabilidade_baixa" for issue in issues)
        )

    def test_guardian_ai_e_excecao(self):
        # Transcritor em português ouve mal "Guardian AI" mesmo
        # com pronúncia certa: não bloqueia.
        words = [
            (word, 0.25 if word in {"Guardian", "AI"} else prob)
            for word, prob in heard(SCRIPT)
        ]
        self.assertEqual(check_diction(SCRIPT, words), [])

    def test_normalize_word(self):
        self.assertEqual(normalize_word("Áudio!"), "audio")
        self.assertEqual(normalize_word("grátis,"), "gratis")


class TestSegmentLoudness(unittest.TestCase):
    def test_frase_baixa_bloqueia(self):
        # Medição real de 2026-12-11 antes da correção.
        issues = check_segment_loudness(
            [
                ("gancho", -21.1),
                ("Era a voz clonada", -26.7),
                ("solucao", -19.6),
                ("cta", -20.0),
            ]
        )
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["trecho"], "Era a voz clonada")

    def test_frases_alinhadas_passam(self):
        # Depois da correção: -21,8 contra -20,1 de máximo.
        self.assertEqual(
            check_segment_loudness(
                [("gancho", -21.4), ("revelacao", -21.8), ("cta", -20.1)]
            ),
            [],
        )

    def test_sem_segmentos_nao_quebra(self):
        self.assertEqual(check_segment_loudness([]), [])


class TestAuditGraceful(unittest.TestCase):
    def test_arquivo_ausente_avisa_sem_quebrar(self):
        result = audit_narration("/nao/existe.mp3", SCRIPT)
        self.assertFalse(result["blocking"])
        self.assertTrue(result["warnings"])


if __name__ == "__main__":
    unittest.main()
