"""Migração das trilhas sonoras do Git para o Supabase Storage — Fase 1.

O que este script faz (em linguagem simples):
- Lista os 6 MP3 em trilhas_sonoras/ (27 MB no total).
- Calcula o tamanho e o código de verificação (SHA-256) de cada um.
- Gera um arquivo trilhas_manifest.json com essa lista.
- Em modo normal (o padrão), NÃO envia nada e NÃO apaga nada.
  É só um relatório, para você conferir antes.

Para enviar de verdade, precisa:
1. Criar o bucket `mkt-trilhas-sonoras` no painel do Supabase
   (plano pago, Storage, bucket privado).
2. Ter SUPABASE_URL e SUPABASE_SERVICE_ROLE_KEY no .env
   (nunca coloque essas chaves no chat nem no Git).
3. Rodar: python3 migrate_trilhas_supabase.py --upload
   Isso usa a biblioteca `supabase` se ela estiver instalada.
   Sem ela, o script só gera o manifesto e explica o passo manual.

Depois do upload E da conferência (baixar 1 arquivo e comparar o
SHA-256), aí sim, com aprovação do LEANDRO, rodar:
  git rm --cached MKT-Guardian-AUTO/trilhas_sonoras/musicas_suspense/*.mp3 \
                   MKT-Guardian-AUTO/trilhas_sonoras/musicas_corporativo/*.mp3
  git commit -m "Fase 1: trilhas sonoras fora do Git, no Supabase Storage"
Isso tira os MP3 do Git, mas NÃO apaga o histórico antigo do Git
e NÃO apaga os arquivos do seu computador. Apagar o histórico
antigo é outro passo, com risco, e precisa de decisão separada.

Uso:
  python3 migrate_trilhas_supabase.py            # só relatório
  python3 migrate_trilhas_supabase.py --upload   # envia (precisa de chaves)
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
TRILHAS_DIR = BASE_DIR / "trilhas_sonoras"
MANIFEST = BASE_DIR / "trilhas_manifest.json"
BUCKET = os.getenv("SUPABASE_TRILHAS_BUCKET", "mkt-trilhas-sonoras")

# Os 6 arquivos que estão no Git hoje. Não invente outros.
EXPECTED = [
    "musicas_suspense/alex-morgan-dark-suspense-thriller-528314.mp3",
    "musicas_suspense/johan_benitez99co-mistery-intro-285699.mp3",
    "musicas_suspense/paulyudin-tension-tension-music-491416.mp3",
    "musicas_corporativo/jonasblakewood-inspiring-517928.mp3",
    "musicas_corporativo/jonasblakewood-mothers-day-524147.mp3",
    "musicas_corporativo/jonasblakewood-technology-533871(1).mp3",
]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest() -> dict:
    files = []
    missing = []
    total_bytes = 0
    for rel in EXPECTED:
        path = TRILHAS_DIR / rel
        if not path.exists():
            missing.append(rel)
            continue
        size = path.stat().st_size
        total_bytes += size
        files.append(
            {
                "arquivo": rel,
                "tamanho_bytes": size,
                "tamanho_mb": round(size / 1024 / 1024, 2),
                "sha256": sha256_of(path),
                "destino_supabase": f"{BUCKET}/{rel}",
            }
        )
    return {
        "bucket": BUCKET,
        "total_arquivos": len(files),
        "total_mb": round(total_bytes / 1024 / 1024, 2),
        "arquivos": files,
        "faltando_no_computador": missing,
        "licencas": "As licenças em trilhas_sonoras/LICENÇAS AUDIO/ ficam no Git (são texto, pequenas). Só os MP3 saem.",
    }


def main() -> int:
    upload = "--upload" in sys.argv
    manifest = build_manifest()
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Trilhas encontradas: {manifest['total_arquivos']}/6 — {manifest['total_mb']} MB")
    for item in manifest["arquivos"]:
        print(f"  {item['arquivo']} — {item['tamanho_mb']} MB — sha256 {item['sha256'][:16]}...")
    if manifest["faltando_no_computador"]:
        print("Faltando:", manifest["faltando_no_computador"])
    print(f"Manifesto salvo em: {MANIFEST}")

    if not upload:
        print("\nModo relatório (padrão): nada foi enviado e nada foi apagado.")
        print("Para enviar: crie o bucket no Supabase e rode com --upload.")
        return 0

    # --- Upload: só com chaves no ambiente, nunca no código ---
    url = os.getenv("SUPABASE_URL", "").strip()
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not key:
        print("\nERRO: faltam SUPABASE_URL e SUPABASE_SERVICE_ROLE_KEY no ambiente.")
        print("Não vou pedir senha/chave no chat. Coloque no .env e rode de novo.")
        return 2
    try:
        from supabase import create_client  # type: ignore
    except ImportError:
        print("\nBiblioteca 'supabase' não instalada. Instale com:")
        print("  pip install supabase")
        print("Ou faça o upload manual pelo painel do Supabase, usando o manifesto.")
        return 3
    client = create_client(url, key)
    for item in manifest["arquivos"]:
        path = TRILHAS_DIR / item["arquivo"]
        print(f"Enviando {item['arquivo']} ...")
        with path.open("rb") as file:
            client.storage.from_(BUCKET).upload(
                item["arquivo"], file.read(), {"upsert": "true"}
            )
    print("\nUpload concluído. Confira no painel do Supabase antes de tirar os MP3 do Git.")
    print("Depois da conferência, com aprovação, use o git rm --cached do cabeçalho deste arquivo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
