"""Montagem do roteiro TTS — sem URL falada; fechamento visual via card."""

from __future__ import annotations

import re
import unicodedata

NARRATION_CLOSING = "Clique no link abaixo e assine agora"
NARRATION_SOLUTION = (
    "O Guardian AI detectou a amea\u00e7a e enviou um alerta imediato, "
    "antes que fosse tarde"
)
# Texto fixo no card 2 — não depende do Gemini, nunca diz "bloqueou"
CARD_SOLUCAO_PADRAO = "Guardian AI detectou ameaça e enviou um ALERTA imediato ao usuário!"
CTA_OVERLAY_FALLBACK = "TESTE GRÁTIS — PROTEJA SEU WHATSAPP AGORA!"


def strip_written_site_urls(text: str, domain: str = "guardian-ai.app") -> str:
    """Remove URLs/domínio do texto — conversão fica no card visual."""
    if not text:
        return text
    dom = re.escape(domain)
    patterns = [
        rf"https?://(?:www\.)?{dom}",
        rf"(?:www\.)?{dom}",
        r"guardian\s*[-]?\s*ai\s*\.\s*app",
        r"guardian\s+ai\s+app",
        rf"em\s+{dom}",
        rf"no\s+{dom}",
        r"baixe\s+gr[aá]tis\s+em\s+[^.]*\.?\s*$",
        r"acesse\s+[^.]*\.?\s*$",
        r"visite\s+[^.]*\.?\s*$",
        r"clique\s+em\s+[^.]*\.?\s*$",
    ]
    result = text
    for pat in patterns:
        result = re.sub(pat, "", result, flags=re.IGNORECASE)
    result = re.sub(r"\s{2,}", " ", result)
    return result.strip(" .,;")


def _fix_app_name_pronunciation(text: str) -> str:
    """Força a voz pt-BR a pronunciar 'AI' em inglês (ay-eye).

    Grafia fonética: uma voz portuguesa lê "A.I." como "á-í" (errado). Escrevendo
    "Êi Ái" a mesma voz produz o som inglês das letras A ("ay") e I ("eye").
    """
    return re.sub(
        r"Guardian\s+A\.?\s*I\.?", "Guardian Êi Ái", text, flags=re.IGNORECASE
    )


def build_narration_script(
    headline: str,
    body: str,
    trim_fn,
    preset: dict,
    closing: str = NARRATION_CLOSING,
    solution: str = NARRATION_SOLUTION,
) -> str:
    """Monta TTS comercial completo: headline, risco, solu??o e CTA."""
    headline_clean = (headline or "").strip().rstrip(" .!?;")
    body_clean = strip_written_site_urls(body or "")
    body_clean = re.sub(
        r"(?i)\s*(?:o\s+)?guardian\s+ai\s+detectou[^.!?]*(?:[.!?]|$)",
        " ",
        body_clean,
    )
    body_clean = re.sub(
        r"(?i)\s*(baixe|acesse|visite|download|clique)[^.]*$",
        "",
        body_clean,
    )
    body_clean = re.sub(r"\s{2,}", " ", body_clean).strip(" .,;")

    sentences = [
        sentence.strip().rstrip(" .!?;")
        for sentence in re.split(r"(?<=[.!?])\s+", body_clean)
        if sentence.strip(" .!?;")
    ]
    risk = sentences[0] if sentences else body_clean
    max_chars = int((preset or {}).get("copy_max_chars") or 0)
    reserved = len(headline_clean) + len(solution) + len(closing) + 8
    risk_budget = max(60, max_chars - reserved) if max_chars else 180
    if len(risk) > max(180, risk_budget * 2):
        risk = trim_fn(risk, {"copy_max_chars": max(80, risk_budget)})
    risk = risk.strip().rstrip(" .!?;")

    parts = [headline_clean, risk, solution.strip().rstrip(" .!?;"), closing.strip().rstrip(" .!?;")]
    script = ". ".join(part for part in parts if part) + "."
    script = re.sub(r"(?:\.\s*){2,}", ". ", script).strip()
    script = re.sub(r"\s+\b[A-Za-z\u00c0-\u00ff]\.(?:\s|$)", " ", script)
    script = re.sub(r"\s{2,}", " ", script).strip()
    return _fix_app_name_pronunciation(script)


def _semantic_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text or "")
    without_accents = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    return " ".join(re.findall(r"[a-z0-9]+", without_accents.casefold()))


def narration_matches_headline(script: str, headline: str) -> bool:
    """Garante que o TTS foi montado a partir da headline exibida no card."""
    expected = _semantic_text(headline)
    spoken = _semantic_text(script)
    return bool(expected and spoken.startswith(expected))


def narration_quality_errors(script: str) -> list[str]:
    text = (script or "").strip()
    errors: list[str] = []
    if not text:
        return ["roteiro de narra\u00e7\u00e3o vazio"]
    if re.search(r"\.\s*\.", text):
        errors.append("pontua\u00e7\u00e3o duplicada")
    if re.search(r"\s+\b[A-Za-z\u00c0-\u00ff]\.(?:\s|$)", text):
        errors.append("palavra isolada por truncamento")
    return errors


def narration_sales_contract_errors(script: str) -> list[str]:
    normalized = _semantic_text(script).replace("guardian ei ai", "guardian ai")
    requirements = (
        ("guardian ai", "produto Guardian AI ausente"),
        ("detect", "capacidade de detec\u00e7\u00e3o ausente"),
        ("alerta", "alerta ao usu\u00e1rio ausente"),
        ("antes que fosse tarde", "benef\u00edcio preventivo ausente"),
        ("clique no link", "orienta\u00e7\u00e3o para o link ausente"),
        ("assine agora", "chamada para assinatura ausente"),
    )
    errors = [message for term, message in requirements if term not in normalized]
    solution_index = normalized.find("guardian ai")
    cta_index = normalized.find("clique no link")
    if solution_index >= 0 and cta_index >= 0 and solution_index > cta_index:
        errors.append("proposta de valor aparece depois da chamada para assinatura")
    return errors


def card_solucao_text() -> str:
    """Sempre o mesmo texto no card Guardian — capacidade real do produto."""
    return CARD_SOLUCAO_PADRAO


def normalize_card_solucao(text: str) -> str:
    return card_solucao_text()


def resolve_overlay_cta(creative_data: dict) -> str:
    """Botão verde inferior: usa texto_botao_conversao (ICP), nunca CTA genérico do Gemini."""
    cta = (creative_data.get("texto_botao_conversao") or "").strip()
    if cta:
        return cta
    return CTA_OVERLAY_FALLBACK
