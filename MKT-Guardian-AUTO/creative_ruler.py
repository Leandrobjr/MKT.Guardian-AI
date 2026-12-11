"""Régua de qualidade do criativo — Fase 1, MKT Guardian AI.

Atualização 09/12/2026: virou 6 critérios. O 6º nasceu da auditoria
do criativo da Dona Helena no mesmo dia: o original, quadrado
1080x1080, com 24 e 40,7 segundos de uma foto parada, tirou 24/25
no texto — e a régua aprovou um vídeo que não devia publicar.
O texto sozinho não vê vídeo. O 6º critério vê.

Linguagem simples, para o LEANDRO avaliar sem saber marketing:
são 6 critérios, cada um de 0 a 5. Total de 0 a 30.

1. Gancho nos 3 primeiros segundos — a pessoa entende o perigo
   logo no começo, ou passa direto?
2. Clareza do golpe — dá para entender qual golpe é, quem está
   falando e o que o golpista quer?
3. Clareza do que fazer — está óbvio o que a pessoa deve fazer
   agora (ex: proteger o WhatsApp, baixar o app)?
4. Credibilidade — parece real e honesto, sem promessa exagerada
   (ex: "100% garantido", "ganhe dinheiro")?
5. CTA — o botão/chamada final é único, curto e claro?
6. Formato e movimento — é vertical 9:16, dura até 15 segundos,
   tem mais de 1 cena e tem movimento de verdade (não só foto
   parada com zoom)?

REGRA PARA PUBLICAR: total 22 ou mais (de 30) E nenhum critério
abaixo de 3. Um CTA zerado não passa, mesmo com o resto bom.
Um vídeo quadrado e longo também não passa, mesmo com texto 24/25.

Como a nota é calculada: por regras claras do texto e dos dados
do vídeo, sem pagar chamada de IA. Não é opinião: cada nota tem
motivo escrito.

Como a nota é calculada: por regras claras do texto, sem pagar
chamada de IA. Não é opinião: cada nota tem motivo escrito.
A QA técnica atual continua existindo — a régua vem DEPOIS dela
e não substitui. Um criativo pode passar na QA técnica e reprovar
na régua, e aí ele não publica.

Campos lidos do criativo (os mesmos que o orquestrador já usa):
gancho_atencao_inicial, desenvolvimento_copy, texto_card_notificacao,
texto_botao_conversao, chamada_para_acao_cta, narration_script,
golpe_id / publico_slug (quando disponíveis).
"""

from __future__ import annotations

import re

MIN_TOTAL = 22
MIN_PER_CRITERION = 3
MAX_TOTAL = 30

# Duração máxima de um Reels/TikTok curto neste projeto (segundos).
MAX_DURATION_SECONDS = 15

CRITERIA = [
    ("gancho_3s", "Gancho nos 3 primeiros segundos"),
    ("clareza_golpe", "Clareza do golpe"),
    ("clareza_acao", "Clareza do que fazer"),
    ("credibilidade", "Credibilidade"),
    ("cta", "CTA (chamada final)"),
    ("formato_movimento", "Formato e movimento (vídeo)"),
]

# Palavras que mostram urgência/perigo no gancho.
_HOOK_WORDS = {
    "urgente", "urgência", "agora", "cuidado", "alerta", "perigo",
    "golpe", "pix", "whatsapp", "filho", "filha", "mãe", "pai",
    "conta", "bloqueada", "bloqueado", "roubado", "roubada",
    "clonado", "clonada", "falso", "falsa", "não", "nao",
}
# Palavras que mostram que alguém quer dinheiro/dado.
_SCAM_WORDS = {
    "pix", "deposite", "deposita", "transfer", "transfira", "pague",
    "pagamento", "senha", "código", "codigo", "link", "whatsapp",
    "mensagem", "ligação", "ligacao", "central", "banco", "conta",
    "filho", "filha", "parente", "emprego", "investimento",
}
_ACTION_WORDS = {
    "proteja", "protege", "baixe", "baixar", "instale", "instalar",
    "teste", "ative", "ativar", "verifique", "verificar", "cuide",
    "não", "nao", "pare", "bloqueie", "denuncie", "saiba",
}
# Promessas exageradas que tiram credibilidade.
_EXAGGERATED = [
    r"100\s*%",
    r"garantido",
    r"ganhe dinheiro",
    r"fique rico",
    r"lucro certo",
    r"sem risco",
    r"grátis para sempre",
    r"nunca mais",
    r"todo mundo",
]


def _text(*values) -> str:
    return " ".join(str(v or "") for v in values).strip()


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-zà-ú]+", text.lower()))


def _score_hook(hook: str) -> tuple[int, str]:
    text = hook.strip()
    if not text:
        return 0, "Sem gancho: o começo está vazio."
    words = _words(text)
    signals = len(words & _HOOK_WORDS)
    has_question = "?" in text
    has_exclaim = "!" in text
    if len(text) >= 10 and signals >= 2:
        return 5, "Gancho claro: perigo/urgência logo no começo."
    if len(text) >= 10 and (signals >= 1 or has_question or has_exclaim):
        return 4, "Gancho bom: chama atenção, mas pode ser mais direto."
    if len(text) >= 10:
        return 3, "Gancho fraco: existe, mas não deixa o perigo claro."
    return 2, "Gancho muito curto: difícil entender o perigo em 3 segundos."


def _score_scam_clarity(copy: str, card: str, hook: str) -> tuple[int, str]:
    text = _text(copy, card, hook)
    words = _words(text)
    signals = len(words & _SCAM_WORDS)
    if not text:
        return 0, "Sem texto: não dá para entender o golpe."
    if signals >= 3 and len(text) >= 30:
        return 5, "Golpe claro: dá para entender quem fala e o que quer."
    if signals >= 2:
        return 4, "Golpe quase claro: falta um detalhe (quem pede o quê)."
    if signals >= 1:
        return 3, "Golpe confuso: dá para desconfiar, mas não entender."
    return 2, "Golpe não explicado: o texto não diz o que está acontecendo."


def _score_action_clarity(copy: str, cta: str, button: str) -> tuple[int, str]:
    text = _text(copy, cta, button)
    words = _words(text)
    signals = len(words & _ACTION_WORDS)
    if not text:
        return 0, "Sem orientação: não diz o que a pessoa deve fazer."
    if signals >= 2:
        return 5, "Ação clara: está óbvio o que fazer agora."
    if signals >= 1:
        return 4, "Ação boa: dá para entender, mas pode ser mais direta."
    return 2, "Ação confusa: o texto não diz o próximo passo."


def _score_credibility(text: str) -> tuple[int, str]:
    low = text.lower()
    for pattern in _EXAGGERATED:
        if re.search(pattern, low):
            return 2, f"Promessa exagerada encontrada ({pattern}): tira a confiança."
    if not text.strip():
        return 0, "Sem texto para avaliar a credibilidade."
    return 5, "Sem promessa exagerada: parece real e honesto."


def _score_cta(cta: str, button: str) -> tuple[int, str]:
    text = _text(cta, button).strip()
    if not text:
        return 0, "Sem CTA: não há botão ou chamada final."
    words = _words(text)
    signals = len(words & _ACTION_WORDS)
    if signals >= 1 and len(text) <= 80:
        return 5, "CTA único e claro: 1 ação, fácil de entender."
    if signals >= 1:
        return 4, "CTA claro, mas longo: encurte para 1 ação."
    if len(text) <= 80:
        return 3, "CTA existe, mas não diz a ação com verbo claro."
    return 2, "CTA confuso ou longo demais."


# Movimento de verdade: vídeo real ou captura do app. Zoom lento
# numa foto parada (Ken Burns) conta como movimento fraco, não real.
_REAL_MOTION = {"video_real", "video", "captura_app", "app_real", "real", "gravacao_real"}
_ZOOM_ONLY = {"zoom", "zoom_lento", "pan", "ken_burns", "foto_com_zoom", "zoom_pan"}
_STATIC = {"foto_parada", "estatico", "estatica", "static", "foto", "imagem_parada"}


def _as_float(value) -> float | None:
    try:
        return float(value) if value is not None and str(value).strip() != "" else None
    except (TypeError, ValueError):
        return None


def _as_int(value) -> int | None:
    number = _as_float(value)
    return int(number) if number is not None else None


def _score_format_motion(creative: dict) -> tuple[int, str]:
    """6º critério: formato, duração, cenas e movimento do vídeo.

    Campos lidos (todos opcionais, em português ou inglês):
    duracao_segundos / duration_seconds, largura / width,
    altura / height (ou preset_midia com width/height),
    numero_cenas / scene_count, tipo_movimento / motion_type
    ("video_real", "captura_app", "zoom_lento" ou "foto_parada")
    e tem_movimento_real / has_real_motion (verdadeiro/falso).

    Pontos: +2 vertical 9:16, +1 até 15 segundos, +1 com 3 ou
    mais cenas, +1 com movimento de verdade. Sem ser vertical,
    a nota fica no máximo 2 — quadrado não serve para Reels/TikTok.

    Sem nenhum dado de vídeo, a nota é 3 (neutra) quando há texto
    para avaliar — a régua de texto continua valendo — e 0 quando
    o criativo está vazio. Imagem estática de feed, sem duração
    nem cenas, também cai aqui: não é vídeo, não é avaliada aqui.
    """
    duration = _as_float(
        creative.get("duracao_segundos")
        or creative.get("duration_seconds")
        or creative.get("duracao_video_segundos")
    )
    width = _as_float(creative.get("largura") or creative.get("width"))
    height = _as_float(creative.get("altura") or creative.get("height"))
    preset = creative.get("preset_midia") or {}
    if isinstance(preset, dict):
        if width is None:
            width = _as_float(preset.get("width"))
        if height is None:
            height = _as_float(preset.get("height"))
    scenes = _as_int(
        creative.get("numero_cenas")
        or creative.get("scene_count")
        or creative.get("cenas")
    )
    motion = str(
        creative.get("tipo_movimento")
        or creative.get("motion_type")
        or ""
    ).strip().lower()
    has_real = creative.get("tem_movimento_real")
    if has_real is None:
        has_real = creative.get("has_real_motion")
    if motion in _REAL_MOTION or has_real is True:
        motion_kind = "real"
    elif motion in _ZOOM_ONLY or has_real is False:
        motion_kind = "zoom"
    elif motion in _STATIC:
        motion_kind = "parado"
    elif motion:
        motion_kind = "zoom"
    else:
        motion_kind = ""

    has_video_info = duration is not None or scenes is not None or motion_kind != ""
    if not has_video_info:
        has_text = bool(
            _text(
                creative.get("gancho_atencao_inicial"),
                creative.get("desenvolvimento_copy"),
                creative.get("texto_card_notificacao"),
                creative.get("chamada_para_acao_cta"),
                creative.get("texto_botao_conversao"),
                creative.get("narration_script"),
            )
        )
        if not has_text:
            return 0, "Sem dados: criativo vazio, sem texto nem vídeo."
        return (
            3,
            "Sem dados de vídeo: formato e movimento não avaliados — "
            "confirme 9:16 e até 15 segundos antes de publicar.",
        )

    vertical = False
    square = False
    if width and height:
        ratio = width / height
        vertical = abs(ratio - 9 / 16) < 0.02
        square = abs(ratio - 1.0) < 0.02

    score = 0
    details: list[str] = []
    if vertical:
        score += 2
        details.append("vertical 9:16")
    elif square:
        details.append("quadrado 1:1 (errado para Reels/TikTok)")
    elif width and height:
        details.append(f"{int(width)}x{int(height)} (não é 9:16)")
    if duration is not None:
        if duration <= MAX_DURATION_SECONDS:
            score += 1
            details.append(f"{duration:g}s")
        else:
            details.append(f"{duration:g}s (longo demais, máximo 15s)")
    if scenes is not None:
        if scenes >= 3:
            score += 1
            details.append(f"{scenes} cenas")
        else:
            details.append(f"{scenes} cena(s) só")
    if motion_kind == "real":
        score += 1
        details.append("vídeo real")
    elif motion_kind == "zoom":
        details.append("só zoom lento, sem vídeo real")
    elif motion_kind == "parado":
        details.append("foto parada")
    if not vertical and width and height:
        score = min(score, 2)
    score = max(0, min(5, score))
    return score, "Formato/movimento: " + ", ".join(details) + "."


def evaluate_creative_ruler(creative_data: dict | None) -> dict:
    """Avalia um criativo e devolve notas, total e se passou.

    Retorno (exemplo):
    {
      "scores": {"gancho_3s": 5, ...},
      "total": 27, "max_total": 30,
      "passed": True,
      "min_total": 22, "min_per_criterion": 3,
      "reasons": {"gancho_3s": "...", ...},
      "blocking_code": "",
    }
    Não chama nenhuma API: custo zero.
    """
    creative = creative_data or {}
    hook = str(creative.get("gancho_atencao_inicial") or "")
    copy = str(creative.get("desenvolvimento_copy") or "")
    card = str(creative.get("texto_card_notificacao") or "")
    cta = str(creative.get("chamada_para_acao_cta") or "")
    button = str(creative.get("texto_botao_conversao") or "")
    narration = str(creative.get("narration_script") or "")
    all_text = _text(hook, copy, card, cta, button, narration)

    scores: dict[str, int] = {}
    reasons: dict[str, str] = {}
    scores["gancho_3s"], reasons["gancho_3s"] = _score_hook(hook)
    scores["clareza_golpe"], reasons["clareza_golpe"] = _score_scam_clarity(copy, card, hook)
    scores["clareza_acao"], reasons["clareza_acao"] = _score_action_clarity(copy, cta, button)
    scores["credibilidade"], reasons["credibilidade"] = _score_credibility(all_text)
    scores["cta"], reasons["cta"] = _score_cta(cta, button)
    scores["formato_movimento"], reasons["formato_movimento"] = _score_format_motion(creative)

    total = sum(scores.values())
    failed = [name for name, score in scores.items() if score < MIN_PER_CRITERION]
    passed = total >= MIN_TOTAL and not failed
    if passed:
        blocking = ""
    elif failed:
        blocking = f"regua_criativa_abaixo_minimo: {', '.join(failed)} abaixo de {MIN_PER_CRITERION}"
    else:
        blocking = f"regua_criativa_abaixo_minimo: total {total}/{MAX_TOTAL} abaixo de {MIN_TOTAL}"
    return {
        "scores": scores,
        "total": total,
        "max_total": MAX_TOTAL,
        "passed": passed,
        "min_total": MIN_TOTAL,
        "min_per_criterion": MIN_PER_CRITERION,
        "reasons": reasons,
        "blocking_code": blocking,
    }


def ruler_summary(result: dict) -> str:
    """Uma linha por critério, em linguagem simples, para o LEANDRO ler."""
    names = dict(CRITERIA)
    lines = [f"Régua do criativo: {result['total']}/{result['max_total']} — {'APROVADO' if result['passed'] else 'REPROVADO'}"]
    for key, _label in CRITERIA:
        lines.append(f"  {names[key]}: {result['scores'][key]}/5 — {result['reasons'][key]}")
    return "\n".join(lines)
