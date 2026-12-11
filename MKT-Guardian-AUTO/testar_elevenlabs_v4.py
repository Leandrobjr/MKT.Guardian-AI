#!/usr/bin/env python3
"""Teste da narracao Dona Helena no ElevenLabs v4 com audio tags.

O que este script faz:
- Envia o texto da Dona Helena para o modelo eleven_v4, com marcas de
  direcao em texto ([excited]) — [urgent]/[rushed] no inicio e
  [slowly] sao removidos pelo narration_qa (diccao e volume) — na v4
  o modelo interpreta tom, ritmo e emocao no contexto, em vez de so
  ler palavra por palavra. SSML de pausa foi desativado na v4.
- Salva o audio em criativo_refeito/narracao_elevenlabs_v4_teste.mp3.

Texto: a versao REDUZIDA aprovada pelo LEANDRO em 2026-12-10
(168 caracteres falados), a mesma da revisao B3 do Chirp — nao o
texto longo original, que nao cabia em 15s sem acelerar o inicio
e o fim. Direcao: gancho urgente, revelacao lenta, solucao e CTA
animados, SEM [rushed] (ele pediu ritmo uniforme, sem aceleracao
no comeco nem no final) e voz feminina. O "AI" tem que sair em
ingles ("ei-ai"); conferir por transcricao antes de entregar.

Custo: cerca de 168 caracteres falados por tomada. O plano
gratuito serve para ouvir e comparar, mas o audio dele NAO tem
licenca comercial e nao pode ser publicado; para publicar precisa
do plano Starter (US$ 6/mes no mensal). Nao colar a chave no chat:
salvar pelo link seguro. Alternativa sem chave: conectar a conta
ElevenLabs pelo conector do Muse e gerar a fala por la. Sem a
chave, o script so avisa e nao gasta nada.
"""

from __future__ import annotations

import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

try:
    from env_loader import load_project_env

    load_project_env()
except Exception:
    pass

import requests  # noqa: E402

# Texto e direção aprovados em 2026-12-11: SEM [urgent] no início
# (embaralhava a dicção) e SEM [slowly] (derrubava o volume).
TEXT = (
    "Uma voz clonada pode pedir PIX! "
    "Dona Helena, 72 anos, recebeu um áudio pedindo PIX. "
    "Era a voz clonada. "
    "[excited] O Guardian AI detectou e alertou! "
    "Teste grátis, proteja seu WhatsApp!"
)

MODEL_ID = os.getenv("ELEVENLABS_MODEL_ID", "eleven_v4")


def main() -> int:
    key = (
        os.getenv("ELEVENLABS_API_KEY")
        or os.getenv("ELEVEN_LABS_API_KEY")
        or os.getenv("ELEVENLABS_KEY")
        or ""
    ).strip()
    voice_id = (
        os.getenv("ELEVENLABS_VOICE_ID")
        or os.getenv("ELEVEN_LABS_VOICE_ID")
        or "QttbagfgqUCm9K0VgUyT"  # voz que o LEANDRO ja usava (2026-12-11)
    ).strip()
    if not key:
        print("ELEVENLABS_API_KEY ausente no .env ou no ambiente.")
        print("Sem a chave nao da para testar — nada foi gasto.")
        print("Para criar: elevenlabs.io > conta > API key.")
        print("Nao cole a chave no chat — salve pelo link seguro,")
        print("ou conecte a conta ElevenLabs pelo conector do Muse.")
        print("Lembrete: o audio do plano gratuito serve para ouvir e comparar,")
        print("mas nao pode ser publicado — para publicar precisa do Starter.")
        return 1

    out = os.path.join(
        os.path.dirname(BASE), "criativo_refeito", "narracao_elevenlabs_v4_teste.mp3"
    )
    os.makedirs(os.path.dirname(out), exist_ok=True)
    print(f"Modelo: {MODEL_ID} | voz: {voice_id}")
    print(f"Caracteres enviados: {len(TEXT)} (~{len(TEXT)} creditos)")
    print("Custo estimado: 0 no plano gratuito (10 mil creditos/mes).")

    response = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        headers={
            "Accept": "audio/mpeg",
            "Content-Type": "application/json",
            "xi-api-key": key,
        },
        json={
            "text": TEXT,
            "model_id": MODEL_ID,
            "voice_settings": {
                "stability": 0.65,
                "similarity_boost": 0.9,
                "style": 0.25,
            },
        },
        timeout=120,
    )
    if response.status_code != 200 or len(response.content) < 1000:
        print(f"Falhou: HTTP {response.status_code} — {response.text[:300]}")
        return 1
    with open(out, "wb") as f:
        f.write(response.content)
    print(f"OK — {len(response.content) // 1024} KB salvos em {out}")
    print("Ouve e compara com a versao gratuita atual e com o teste do Chirp.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
