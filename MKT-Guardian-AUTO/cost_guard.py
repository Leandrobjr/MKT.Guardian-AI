"""Trava de custo da Fase 1 — MKT Guardian AI.

Ideia simples, para quem não é programador:
- Todo criativo tem um custo estimado, em reais.
- O mês tem um teto: R$ 200 por padrão (MKT_MONTHLY_BUDGET_BRL).
- Vídeo caro (Kling) NÃO é padrão: só com aprovação explícita
  do LEANDRO, para um criativo vencedor.
- Narração oficial (aprovada em 2026-12-11): ElevenLabs v4,
  voz QttbagfgqUCm9K0VgUyT, cerca de US$ 0,013 por criativo.
  Chirp é a alternativa gratuita/explícita.
- O padrão é: imagem + vídeo simples feito no computador
  (FFmpeg/Pillow, sem pagar API de vídeo), com cache.
  Se o mesmo texto/imagem já foi gerado, reutiliza — não paga de novo.

Os preços abaixo são ESTIMATIVAS de referência, não fatura.
Ajuste em `cost_prices.json` (mesma pasta) ou por variável de
ambiente. O controle de custo serve para decidir e para registrar,
não para prometer o preço exato do fornecedor.

Sem dependências externas: só biblioteca padrão do Python.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# --- Metas da Fase 1 (combinadas com o LEANDRO) ---
MONTHLY_BUDGET_BRL = float(os.getenv("MKT_MONTHLY_BUDGET_BRL", "200"))
STATIC_MAX_BRL = 0.20
SIMPLE_VIDEO_MAX_BRL = 1.00

# Preços estimados, em reais, por 1 chamada. Referência, não fatura.
DEFAULT_PRICES_BRL = {
    "gemini_image_1k": 0.15,
    "gemini_image_2k_pro": 0.65,
    "gemini_text_copy": 0.05,
    "gemini_qa_vision": 0.08,
    # Modelo principal desde 2026-12-11: Haiku 5.5 via OpenCode
    # (US$ 0,10/US$ 0,50 por milhão de tokens, mesma faixa do Luna).
    # Valor conservador por chamada de roteiro/QA, não fatura.
    "opencode_text": 0.10,
    "opencode_vision": 0.15,
    # Lapidação de vencedor com Sonnet 5.5 (~US$ 2/US$ 10 por
    # milhão): medido US$ 0,01487 num roteiro do teste cego de
    # 2026-12-11, cerca de R$ 0,08 a ~R$ 5,50/US$. Só com aprovação.
    "opencode_polish_text": 0.08,
    "chirp_tts_1000_chars": 0.09,
    # Estimativa: US$ 0,08 por 1.000 caracteres (v4) x ~R$ 5,50/US$.
    "elevenlabs_tts_1000_chars": 0.44,
    "kling_video_5s": 3.50,
    "still_video_ffmpeg": 0.00,  # feito no computador, sem API
    "image_local_composition": 0.00,
}


def load_prices() -> dict[str, float]:
    """Lê cost_prices.json se existir, senão usa os padrões acima."""
    prices = dict(DEFAULT_PRICES_BRL)
    path = BASE_DIR / "cost_prices.json"
    try:
        if path.exists():
            custom = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(custom, dict):
                for key, value in custom.items():
                    prices[str(key)] = float(value)
    except (OSError, ValueError, TypeError):
        pass
    return prices


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "sim", "on"}


def ledger_path() -> Path:
    """Arquivo onde o custo de cada criativo é registrado (1 linha por item)."""
    custom = os.getenv("MKT_COST_LEDGER_PATH", "").strip()
    if custom:
        return Path(custom)
    return BASE_DIR / "custo_criativos.jsonl"


def cache_dir() -> Path:
    """Pasta de cache local. Está no .gitignore: não vai para o Git."""
    path = Path(os.getenv("MKT_CACHE_DIR", "") or (BASE_DIR / ".cache_geracao"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_key(*parts: str) -> str:
    """Chave do cache: mesmo texto + mesmas opções = mesma chave."""
    raw = "\n".join(str(p) for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def cached_path(key: str, suffix: str) -> Path:
    return cache_dir() / f"{key}{suffix}"


def is_cached(key: str, suffix: str) -> bool:
    return cached_path(key, suffix).exists()


def expensive_video_allowed(campaign_id: str = "") -> bool:
    """Kling só com aprovação explícita.

    Precisa de TUDO isto:
    - KLING_ENABLED=true (já era o padrão desligado), E
    - MKT_ALLOW_KLING=true, E
    - o id da campanha estar em MKT_KLING_APPROVED_IDS
      (lista separada por vírgula), ou
      MKT_KLING_APPROVED_FOR=<id da campanha>.
    Sem isso, o vídeo caro não é chamado: usa o vídeo simples.
    """
    if not _env_bool("KLING_ENABLED", False):
        return False
    if not _env_bool("MKT_ALLOW_KLING", False):
        return False
    approved = os.getenv("MKT_KLING_APPROVED_IDS", "")
    approved_ids = {item.strip() for item in approved.split(",") if item.strip()}
    if campaign_id and campaign_id in approved_ids:
        return True
    if campaign_id and os.getenv("MKT_KLING_APPROVED_FOR", "").strip() == campaign_id:
        return True
    return False


def elevenlabs_allowed() -> bool:
    """ElevenLabs é a narração oficial aprovada (2026-12-11).

    Custo estimado de US$ 0,013 por criativo de ~168 caracteres,
    dentro do orçamento. Para desligar, MKT_ALLOW_ELEVENLABS=false.
    """
    return _env_bool("MKT_ALLOW_ELEVENLABS", True)


def tts_default_mode() -> str:
    """Modo de narração padrão: 'elevenlabs' (aprovado em 2026-12-11)."""
    mode = os.getenv("AUDIO_TTS_MODE", "elevenlabs").strip().lower()
    return mode if mode in {"chirp", "elevenlabs", "auto"} else "elevenlabs"


def estimate_cost(item: str, quantity: float = 1.0, prices: dict | None = None) -> float:
    """Custo estimado em reais de um item (ex: 'kling_video_5s', 1)."""
    table = prices or load_prices()
    return round(float(table.get(item, 0.0)) * float(quantity), 4)


def record_cost(
    campaign_id: str,
    item: str,
    estimated_brl: float,
    *,
    provider: str = "",
    cached: bool = False,
    note: str = "",
) -> dict:
    """Registra 1 linha de custo no arquivo custo_criativos.jsonl.

    Se o item veio do cache, o custo registrado é 0 — porque não
    foi pago de novo. O arquivo é local e está no .gitignore.
    """
    entry = {
        "quando": datetime.now().isoformat(timespec="seconds"),
        "mes": datetime.now().strftime("%Y-%m"),
        "campanha": campaign_id or "",
        "item": item,
        "fornecedor": provider or "",
        "custo_estimado_brl": 0.0 if cached else round(float(estimated_brl), 4),
        "veio_do_cache": bool(cached),
        "observacao": note or "",
    }
    path = ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def monthly_total(month: str | None = None) -> float:
    """Soma o custo estimado do mês (formato 'AAAA-MM', padrão: mês atual)."""
    target = month or datetime.now().strftime("%Y-%m")
    path = ledger_path()
    if not path.exists():
        return 0.0
    total = 0.0
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            if entry.get("mes") == target:
                total += float(entry.get("custo_estimado_brl") or 0.0)
    except (OSError, ValueError, TypeError):
        return total
    return round(total, 2)


def budget_status(month: str | None = None) -> dict:
    """Quanto já gastou no mês, quanto falta, e se já estourou."""
    spent = monthly_total(month)
    budget = float(os.getenv("MKT_MONTHLY_BUDGET_BRL", str(MONTHLY_BUDGET_BRL)))
    return {
        "mes": month or datetime.now().strftime("%Y-%m"),
        "orcamento_brl": budget,
        "gasto_estimado_brl": spent,
        "falta_brl": round(budget - spent, 2),
        "estourou": spent > budget,
    }


def within_budget(estimated_brl: float, month: str | None = None) -> bool:
    """True se, somando este custo estimado, o mês continua no teto."""
    status = budget_status(month)
    return (status["gasto_estimado_brl"] + float(estimated_brl)) <= status["orcamento_brl"]


def check_static_budget(estimated_brl: float) -> tuple[bool, str]:
    """Verifica a meta do criativo estático: abaixo de R$ 0,20."""
    if estimated_brl <= STATIC_MAX_BRL:
        return True, f"OK: R$ {estimated_brl:.2f} dentro da meta de R$ {STATIC_MAX_BRL:.2f}."
    return False, (
        f"ACIMA DA META: R$ {estimated_brl:.2f} passa de R$ {STATIC_MAX_BRL:.2f} "
        "para um criativo estático. Use imagem 1K e 1 candidata."
    )


def check_simple_video_budget(estimated_brl: float) -> tuple[bool, str]:
    """Verifica a meta do vídeo simples: abaixo de R$ 1,00."""
    if estimated_brl <= SIMPLE_VIDEO_MAX_BRL:
        return True, f"OK: R$ {estimated_brl:.2f} dentro da meta de R$ {SIMPLE_VIDEO_MAX_BRL:.2f}."
    return False, (
        f"ACIMA DA META: R$ {estimated_brl:.2f} passa de R$ {SIMPLE_VIDEO_MAX_BRL:.2f} "
        "para um vídeo simples. Use vídeo estático (FFmpeg); a narração ElevenLabs custa ~R$ 0,07."
    )
