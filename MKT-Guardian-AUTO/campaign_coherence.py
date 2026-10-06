"""Coerência narrativa — card, roteiro, headline e variante do golpe alinhados."""

from __future__ import annotations

import re
import unicodedata

THEME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "fornecedor_cadastro": (
        "fornecedor", "fornecedores", "cadastro", "atualiz", "cnpj", "cadastral",
    ),
    "brinde_premio": (
        "brinde", "prêmio", "premio", "selecionado", "resgatar", "sorteio", "parabéns", "parabens",
    ),
    "encomenda": (
        "encomenda", "entrega", "retida", "correios", "rastreio", "rastreamento", "pacote",
    ),
    "apk_seguranca": (
        "apk", "aplicativo", "instal", "segurança", "seguranca", "atualização do whats",
    ),
    "cliente_comercial": (
        "cliente", "pedido", "comprovante", "business", "loja", "comerciante",
    ),
    "grooming": (
        "foto", "segredo", "bonit", "menor", "filho", "filha", "predador", "adolesc", "alici",
    ),
    "pix": ("pix", "transfer", "pagamento", "boleto", "qr code"),
}


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def infer_grooming_minor_gender(roteiro: str, card_message: str = "") -> str:
    """Infere o genero do menor vitima sem confundir com o pai ou a mae."""
    patterns = {
        "feminino": r"\b(filha|menina|garota)\b",
        "masculino": r"\b(filho|menino|garoto)\b",
    }
    for source in (roteiro, card_message):
        normalized = _norm(source)
        if not normalized:
            continue
        female_count = len(re.findall(patterns["feminino"], normalized))
        male_count = len(re.findall(patterns["masculino"], normalized))
        if female_count > male_count:
            return "feminino"
        if male_count > female_count:
            return "masculino"
    return ""


def _preserve_case(replacement: str, original: str) -> str:
    if original.isupper():
        return replacement.upper()
    if original[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def align_grooming_headline_gender(
    headline: str,
    roteiro: str,
    card_message: str = "",
) -> str:
    """Alinha termos do menor na headline ao genero explicitado no roteiro."""
    text = (headline or "").strip()
    target_gender = infer_grooming_minor_gender(roteiro, card_message)
    if not text or not target_gender:
        return text

    if target_gender == "feminino":
        replacements = (
            ("do seu filho", "da sua filha"),
            ("o seu filho", "a sua filha"),
            ("seu filho", "sua filha"),
            ("do filho", "da filha"),
            ("o filho", "a filha"),
            ("filho", "filha"),
            ("menino", "menina"),
            ("garoto", "garota"),
            ("sumido", "sumida"),
            ("lindo", "linda"),
        )
        greeting = "oi, sumida"
    else:
        replacements = (
            ("da sua filha", "do seu filho"),
            ("a sua filha", "o seu filho"),
            ("sua filha", "seu filho"),
            ("da filha", "do filho"),
            ("a filha", "o filho"),
            ("filha", "filho"),
            ("menina", "menino"),
            ("garota", "garoto"),
            ("sumida", "sumido"),
            ("linda", "lindo"),
        )
        greeting = "oi, sumido"

    for source, replacement in replacements:
        pattern = re.compile(rf"\b{re.escape(source)}\b", re.IGNORECASE)
        text = pattern.sub(
            lambda match, value=replacement: _preserve_case(value, match.group(0)),
            text,
        )

    text = re.sub(
        r"\boi\s*,?\s+sumid[oa]\b",
        lambda match: _preserve_case(greeting, match.group(0)),
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\bde\s+n[\u00fau]mero\s+desconhecido\b",
        lambda match: _preserve_case(
            "de um n\u00famero desconhecido", match.group(0)
        ),
        text,
        flags=re.IGNORECASE,
    )
    return text


def is_grooming_headline_gender_coherent(
    headline: str,
    roteiro: str,
    card_message: str = "",
) -> bool:
    return align_grooming_headline_gender(
        headline, roteiro, card_message
    ) == (headline or "").strip()


def detect_themes(text: str) -> set[str]:
    t = _norm(text)
    found: set[str] = set()
    for theme, keywords in THEME_KEYWORDS.items():
        if any(k in t for k in keywords):
            found.add(theme)
    return found or {"generico"}


def theme_overlap(a: str, b: str) -> float:
    ta, tb = detect_themes(a), detect_themes(b)
    if "generico" in ta or "generico" in tb:
        return 0.5
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


def keyword_overlap(roteiro: str, frase: str) -> float:
    words_frase = {w for w in re.findall(r"[\wÀ-ÿ]{4,}", _norm(frase))}
    words_roteiro = {w for w in re.findall(r"[\wÀ-ÿ]{4,}", _norm(roteiro))}
    if not words_frase:
        return 1.0
    hits = len(words_frase & words_roteiro)
    return hits / max(len(words_frase), 1)


def nexo_score(roteiro: str, frase: str, headline: str = "") -> float:
    """0–1 — quanto roteiro/headline compartilham o mesmo 'golpe' da frase do card."""
    if not frase or not roteiro:
        return 0.0
    theme = theme_overlap(roteiro, frase)
    kw = keyword_overlap(roteiro, frase)
    head = theme_overlap(headline, frase) if headline else 0.5
    return theme * 0.45 + kw * 0.35 + head * 0.20


def is_coherent(roteiro: str, frase: str, headline: str = "", min_score: float = 0.35) -> bool:
    return nexo_score(roteiro, frase, headline) >= min_score


def is_coherent_for_campaign(
    roteiro: str,
    frase: str,
    headline: str = "",
    canonical_type_id: str = "",
) -> bool:
    """Aplica nexo semântico específico quando a variante tem vocabulário variável."""
    if canonical_type_id in {
        "boleto_falso",
        "qr_code_pix",
        "falsa_cobranca_empresarial",
    }:
        phrase = _norm(frase)
        story = _norm(f"{roteiro} {headline}")
        for sender in ("fornecedor", "cliente", "financeiro", "secretaria"):
            if sender in phrase and sender not in story:
                return False
        pretexts = (
            ("desconto", ("desconto", "oferta", "promocao")),
            ("estorno", ("estorno", "reembolso")),
            ("mensalidade", ("mensalidade", "matricula")),
            ("nota fiscal", ("nota fiscal",)),
            (
                "cobranca",
                ("cobranca", "cnpj", "negativacao", "protesto"),
            ),
        )
        for phrase_marker, required_terms in pretexts:
            if phrase_marker in phrase:
                return any(term in story for term in required_terms)
        return (
            any(term in phrase for term in ("qr code", "pix", "boleto"))
            and any(term in story for term in ("qr code", "pix", "boleto", "pagamento"))
        )
    if canonical_type_id == "grooming":
        text = _norm(f"{roteiro} {frase} {headline}")
        if any(term in text for term in ("pix", "dinheiro", "ajuda financeira", "pagamento", "transfer")):
            return False
        has_minor = any(term in text for term in ("filho", "filha", "menor", "adolesc", "criança", "crianca"))
        has_aliciamento = any(term in text for term in ("foto", "segredo", "predador", "adulto", "alici", "estranho"))
        has_private_chat = any(term in text for term in ("whatsapp", "privado", "conversa", "chat"))
        return has_minor and has_aliciamento and has_private_chat
    if is_coherent(roteiro, frase, headline):
        return True
    if canonical_type_id == "voz_clonada":
        text = _norm(f"{roteiro} {frase} {headline}")
        has_voice_signal = any(
            term in text
            for term in ("voz clonada", "audio", "áudio", "imitando a voz", "deepfake")
        )
        has_pix_signal = any(term in text for term in ("pix", "dinheiro", "transfer"))
        return has_voice_signal and has_pix_signal
    if canonical_type_id != "falso_pix_familiar":
        return False
    text = _norm(f"{roteiro} {headline}")
    return (
        "pix" in text
        and "whatsapp" in text
        and any(term in text for term in ("pedir", "pedido", "enviar", "transfer"))
    )


def is_ambiguous_pix_headline(headline: str) -> bool:
    """Bloqueia headlines que atribuem à vítima a prática do golpe."""
    normalized = _norm(headline)
    return bool(
        re.search(
            r"\bpix\s+que\s+voce\s+fizer\b.*\b(pode\s+ser\s+um\s+golpe|cair\s+na\s+conta)\b",
            normalized,
        )
    )


def infer_recipient_gender(message: str) -> str:
    """Infere o gênero do protagonista pelo vocativo da mensagem recebida."""
    text = (message or "").lower()
    feminine = r"\b(mãe|mae|vó|avó|vovó|tia|irmã|irma|amiga|filha|senhora)\b"
    masculine = r"\b(pai|vô|avô|vovô|tio|irmão|irmao|amigo|filho|senhor)\b"
    feminine_match = re.search(feminine, text)
    masculine_match = re.search(masculine, text)
    if feminine_match and not masculine_match:
        return "feminino"
    if masculine_match and not feminine_match:
        return "masculino"
    return ""


def is_recipient_role_coherent(
    message: str,
    publico_slug: str,
    golpe_id: str = "",
) -> bool:
    """Valida o vínculo do destinatário com o público e o golpe selecionados."""
    if golpe_id != "falso_parente":
        return True
    text = (message or "").lower()
    if publico_slug == "idosos":
        return not bool(re.search(r"\bchefe\b", text))
    if publico_slug == "pais":
        return not bool(
            re.search(
                r"\b(vó|vovó|avó|vô|vovô|avô|neto|neta|chefe)\b",
                text,
            )
        )
    if publico_slug == "empresarios":
        return not bool(
            re.search(r"\b(mãe|mae|pai|filho|filha|vó|vô|avó|avô|neto|neta)\b", text)
        )
    return True


def pick_coherent_gancho(ganchos: list[str], frase: str, start_idx: int = 0) -> tuple[str | None, int]:
    """Escolhe gancho com melhor nexo com a frase_golpista (rotação como desempate)."""
    if not ganchos:
        return None, -1
    scored: list[tuple[float, int, str]] = []
    for i, g in enumerate(ganchos):
        score = nexo_score(g, frase, g)
        rot_bonus = -((i - start_idx) % len(ganchos)) * 0.01
        scored.append((score + rot_bonus, i, g))
    scored.sort(key=lambda x: (-x[0], x[1]))
    _, idx, gancho = scored[0]
    return gancho, idx


SEU_POSSESSIVE = frozenset({
    "whatsapp", "celular", "telefone", "dinheiro", "patrimonio", "patrimônio",
    "pix", "link", "conta", "app", "aplicativo", "privado", "grupo", "numero",
    "número", "banco", "cartao", "cartão", "email", "e-mail", "computador",
    "aporte", "investimento", "cadastro", "nome", "filho", "filha", "filhos",
})


def _gender_from_personagem_field(gp: str) -> str:
    if not gp:
        return ""
    if re.search(r"\b(idosa|mulher|feminino|senhora|aposentada)\b", gp):
        return "feminino"
    if re.search(r"\b(idoso|homem|masculino|senhor|aposentado)\b", gp):
        return "masculino"
    return ""


def _gender_from_roteiro(roteiro: str) -> str:
    if not roteiro:
        return ""
    r = roteiro.lower()
    if re.search(r"\bdona\s+\w+", r):
        return "feminino"
    m = re.search(r"\b(?:o\s+)?seu\s+(\w+)", r)
    if m and m.group(1).lower() not in SEU_POSSESSIVE:
        return "masculino"
    if re.search(r"\bm[ãa]e\b|\bvó\b|\bvovó\b|\bavó\b|\btitia\b|\bsogra\b", r):
        return "feminino"
    if re.search(r"\bpai\b|\bvô\b|\bvovô\b|\bavô\b|\btitio\b|\bsogro\b", r):
        return "masculino"
    tem_dela = bool(re.search(r"\bdela\b|\bela\b", r))
    tem_dele = bool(re.search(r"\bdele\b", r))
    if tem_dela and not tem_dele:
        return "feminino"
    if tem_dele and not tem_dela:
        return "masculino"
    return ""


def infer_protagonist_gender(creative_data: dict) -> str:
    """Infere gênero do protagonista — ROTEIRO prevalece sobre personagem/campo auxiliar."""
    from_roteiro = _gender_from_roteiro(creative_data.get("desenvolvimento_copy", ""))
    if from_roteiro:
        return from_roteiro

    from_field = _gender_from_personagem_field(
        (creative_data.get("genero_personagem_visual") or "").lower()
    )
    if from_field:
        return from_field

    aux = (
        creative_data.get("gancho_atencao_inicial", "") + " "
        + creative_data.get("texto_card_notificacao", "")
    ).lower()
    if re.search(r"\bm[ãa]e\b|\bdona\s+\w+", aux):
        return "feminino"
    if re.search(r"\bpai\b", aux):
        return "masculino"

    gc = creative_data.get("genero_campanha", "")
    return gc if gc in ("feminino", "masculino") else ""


def align_headline_gender_with_roteiro(headline: str, roteiro: str) -> str:
    """Corrige pronome de sujeito da manchete conforme o protagonista do roteiro."""
    text = (headline or "").strip()
    target_gender = _gender_from_roteiro(roteiro or "")
    if not text or not target_gender:
        return text

    expected = "ela" if target_gender == "feminino" else "ele"
    replacement = "ELA" if expected.isupper() else expected
    pattern = re.compile(r"^(\s*[\"'“”‘’(\[—–-]*\s*)(ele|ela)\b", re.IGNORECASE)
    match = pattern.match(text)
    if not match or match.group(2).casefold() == expected:
        return text

    original = match.group(2)
    if original.isupper():
        replacement = expected.upper()
    elif original[:1].isupper():
        replacement = expected.capitalize()
    else:
        replacement = expected
    return f"{text[:match.start(2)]}{replacement}{text[match.end(2):]}"


def is_gender_coherent(creative_data: dict) -> bool:
    """True se genero_campanha/cena batem com o protagonista nomeado no roteiro."""
    roteiro_gender = _gender_from_roteiro(creative_data.get("desenvolvimento_copy", ""))
    if not roteiro_gender:
        return True
    campanha = creative_data.get("genero_campanha", "")
    return campanha == roteiro_gender


def describe_protagonist(creative_data: dict) -> str:
    """Resumo legível do protagonista inferido do roteiro."""
    roteiro = creative_data.get("desenvolvimento_copy", "") or ""
    m_dona = re.search(r"\bdona\s+(\w+)", roteiro, re.I)
    if m_dona:
        return f"feminino — Dona {m_dona.group(1).capitalize()}"
    m_seu = re.search(r"\b(?:o\s+)?seu\s+(\w+)", roteiro, re.I)
    if m_seu and m_seu.group(1).lower() not in SEU_POSSESSIVE:
        return f"masculino — Seu {m_seu.group(1).capitalize()}"
    g = _gender_from_roteiro(roteiro)
    if g == "feminino":
        return "feminino — protagonista feminina no roteiro"
    if g == "masculino":
        return "masculino — protagonista masculino no roteiro"
    return "neutro — roteiro sem protagonista nomeado"


def format_nexo_prompt_block(frase: str, variant_titulo: str = "") -> str:
    titulo = variant_titulo or "golpe selecionado"
    return (
        "COERÊNCIA OBRIGATÓRIA DA CAMPANHA (NEXO — NÃO VIOLAR):\n"
        f"- Variante do golpe: {titulo}\n"
        f"- A mensagem EXATA do golpista no WhatsApp (card) será:\n"
        f'  «{frase.strip()}»\n'
        "- O roteiro (desenvolvimento_copy) DEVE contar a história DESTE mesmo golpe — "
        "mesmo pretexto, mesma isca (cadastro OU brinde OU encomenda — nunca misturar).\n"
        "- A manchete (gancho_atencao_inicial) DEVE refletir o MESMO pretexto da frase acima.\n"
        "- PROIBIDO: roteiro sobre 'atualização de cadastro de fornecedor' com card sobre "
        "'prêmio/brinde/resgatar', ou vice-versa.\n"
        "- texto_card_notificacao: copie a frase acima com no máximo ajuste informal mínimo.\n"
    )


_COMPLETED_LOSS = (
    r"fez o pix",
    r"enviou o pix",
    r"enviou um pix",
    r"enviou r\$",
    r"transferiu r\$",
    r"transferiu o valor",
    r"perdeu r\$",
    r"perdeu o valor",
    r"sofreu um golpe",
    r"caiu no golpe",
)
_HEDGE = re.compile(
    r"\b(quase|ia|iria|estava prestes|antes de|pode|podem|podia)\b"
)
_PREVENTION = re.compile(
    r"\b(detectou|detecta|alerta|alertou|evitou|antes que fosse tarde|nao chegou a)\b"
)


def _has_hedge(prefix: str) -> bool:
    return bool(_HEDGE.search(prefix[-56:]))


def completed_loss_spans(text: str) -> list[str]:
    normalized = _norm(text)
    found: list[str] = []
    for pattern in _COMPLETED_LOSS:
        for match in re.finditer(pattern, normalized):
            if _has_hedge(normalized[: match.start()]):
                continue
            found.append(match.group(0))
    return found


def prevention_story_errors(roteiro: str) -> list[str]:
    """O descritivo nao pode narrar o golpe como ja consumado."""
    if not (roteiro or "").strip():
        return []
    hits = completed_loss_spans(roteiro)
    if not hits:
        return []
    return [
        "Roteiro narra perda ja consumada ("
        + ", ".join(dict.fromkeys(hits))
        + "); a campanha deve mostrar que o Guardian AI evitou o prejuizo."
    ]


def story_narration_outcome_errors(roteiro: str, narration: str) -> list[str]:
    """Falha se o audio previne a perda e o descritivo afirma que ela ja ocorreu."""
    errors = prevention_story_errors(roteiro)
    if not errors:
        return []
    if narration and _PREVENTION.search(_norm(narration)):
        return [
            "Descritivo e narracao discordam do desfecho: o audio diz que o "
            "Guardian AI evitou a perda, mas o roteiro afirma que a vitima ja "
            "enviou o dinheiro ou sofreu o golpe."
        ]
    return errors


def rewrite_completed_loss_to_prevention(text: str) -> str:
    """Converte perda consumada em quase-golpe, sem inventar outro pretexto."""
    if not text:
        return text
    rewritten = text
    replacements = (
        (r"\bfez o PIX urgente\b", "quase fez o PIX urgente"),
        (r"\b(ela|ele)\s+fez o PIX\b", r"\1 quase fez o PIX"),
        (r"\bfez o PIX\b", "quase fez o PIX"),
        (r"\benviou o PIX\b", "quase enviou o PIX"),
        (r"\benviou um PIX\b", "quase enviou um PIX"),
        (r"\btransferiu R\$\b", "quase transferiu R$"),
        (r"\btransferiu o valor\b", "quase transferiu o valor"),
        (r"\bsofreu um golpe\b", "quase sofreu um golpe"),
        (r"\bcaiu no golpe\b", "quase caiu no golpe"),
        (r"\bperdeu R\$\b", "ia perder R$"),
        (r"\bperdeu o valor transferido\b", "ia perder o valor transferido"),
        (r"\bperdeu o valor enviado\b", "ia perder o valor enviado"),
        (r"\bperdeu apenas o valor enviado\b", "ia perder apenas o valor enviado"),
    )
    for pattern, replacement in replacements:
        rewritten = re.sub(pattern, replacement, rewritten, flags=re.IGNORECASE)
    rewritten = re.sub(r"(?i)\b(?:quase\s+)+", "quase ", rewritten)
    if prevention_story_errors(rewritten):
        return rewritten
    if rewritten != text and not _PREVENTION.search(_norm(rewritten)):
        rewritten = (
            rewritten.rstrip(" .")
            + ". O Guardian AI detectou a ameaca e enviou um alerta imediato, "
            "antes que o dinheiro saisse da conta."
        )
    return rewritten
