"""Resumo de custo por criativo — Fase 1.

Lê o arquivo custo_criativos.jsonl (criado pelo cost_guard.py)
e mostra, em linguagem simples:
- quanto já gastou no mês, quanto falta para R$ 200
- custo por campanha e por item (imagem, vídeo, narração...)
- quantos criativos vieram do cache (custo zero)

Uso:
  python3 custo_resumo.py              # resumo do mês atual
  python3 custo_resumo.py 2026-12      # resumo de dezembro/2026
  python3 custo_resumo.py --csv        # também gera custo_resumo.csv

Se o arquivo de custo ainda não existir, o resumo é zero — é
normal antes da primeira campanha da Fase 1.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LEDGER = BASE_DIR / "custo_criativos.jsonl"


def load_entries(month: str) -> list[dict]:
    if not LEDGER.exists():
        return []
    entries = []
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("mes") == month:
            entries.append(entry)
    return entries


def main() -> int:
    month = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else datetime.now().strftime("%Y-%m")
    entries = load_entries(month)
    total = sum(float(e.get("custo_estimado_brl") or 0) for e in entries)
    cached = sum(1 for e in entries if e.get("veio_do_cache"))
    by_campaign: dict[str, float] = defaultdict(float)
    by_item: dict[str, float] = defaultdict(float)
    for entry in entries:
        by_campaign[str(entry.get("campanha") or "(sem id)")] += float(entry.get("custo_estimado_brl") or 0)
        by_item[str(entry.get("item") or "(sem item)")] += float(entry.get("custo_estimado_brl") or 0)

    print(f"Custo estimado — {month}")
    print(f"  Total no mês: R$ {total:.2f} de R$ 200,00 — falta R$ {200 - total:.2f}")
    print(f"  Registros: {len(entries)} — {cached} vieram do cache (custo zero)")
    print("  Por campanha:")
    for name, value in sorted(by_campaign.items(), key=lambda x: -x[1]):
        print(f"    {name}: R$ {value:.2f}")
    print("  Por item:")
    for name, value in sorted(by_item.items(), key=lambda x: -x[1]):
        print(f"    {name}: R$ {value:.2f}")
    if total > 200:
        print("  ATENÇÃO: passou do teto de R$ 200 do mês.")
    if "--csv" in sys.argv:
        out = BASE_DIR / "custo_resumo.csv"
        with out.open("w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(["mes", "campanha", "item", "fornecedor", "custo_estimado_brl", "veio_do_cache"])
            for entry in entries:
                writer.writerow([
                    entry.get("mes", month),
                    entry.get("campanha", ""),
                    entry.get("item", ""),
                    entry.get("fornecedor", ""),
                    entry.get("custo_estimado_brl", 0),
                    entry.get("veio_do_cache", False),
                ])
        print(f"CSV salvo em: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
