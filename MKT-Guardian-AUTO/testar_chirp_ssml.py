#!/usr/bin/env python3
"""Teste da narracao Dona Helena no Google Chirp 3 HD com SSML.

O que este script faz:
- Envia o texto da Dona Helena com marcacao SSML (ritmo, tom e pausas
  diferentes em cada trecho), numa requisicao sincrona — e justamente
  em requisicoes sincronas que o Chirp 3 HD aceita SSML, segundo a
  documentacao do Google Cloud (tags suportadas: speak, say-as, p, s,
  phoneme, sub, break, audio, prosody e voice; streaming nao aceita SSML).
- Salva o audio em criativo_refeito/narracao_chirp_ssml_teste.mp3.

Custo: o texto com as marcas tem cerca de 700 caracteres. O Chirp 3 HD
cobra US$ 30 por 1 milhao de caracteres, com o primeiro 1 milhao de cada
mes gratuito. No volume do LEANDRO (1 criativo por dia), o custo fica
zero. Para rodar, basta ter GOOGLE_CLOUD_TTS_API_KEY no ambiente ou no
.env do projeto (o projeto precisa ter o faturamento ativado no Google
Cloud; sem a chave, o script so avisa e nao gasta nada).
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

SSML = """<speak>
<prosody rate="fast" pitch="+2st" volume="loud">Voz clonada pode pedir PIX em nome de um familiar!</prosody>
<break time="400ms"/>
<prosody rate="medium">Dona Helena, 72 anos, recebeu um áudio do filho pedindo PIX urgente.</prosody>
<break time="600ms"/>
<prosody rate="slow" pitch="-2st">Era a voz clonada.</prosody>
<break time="400ms"/>
<prosody rate="medium" pitch="+1st">O Guardian AI detectou e alertou na hora!</prosody>
<break time="300ms"/>
<prosody rate="fast" volume="loud">Teste grátis, proteja seu WhatsApp agora!</prosody>
</speak>"""

VOICE = os.getenv("GOOGLE_CLOUD_TTS_VOICE", "pt-BR-Chirp3-HD-Aoede")
ENDPOINT = "https://texttospeech.googleapis.com/v1/text:synthesize"


def main() -> int:
    key = (os.getenv("GOOGLE_CLOUD_TTS_API_KEY") or "").strip()
    if not key:
        print("GOOGLE_CLOUD_TTS_API_KEY ausente no .env ou no ambiente.")
        print("Sem a chave nao da para testar — nada foi gasto.")
        print("Para criar: Google Cloud > Text-to-Speech > gerar chave de API,")
        print("e colocar GOOGLE_CLOUD_TTS_API_KEY=<sua chave> no .env do projeto.")
        return 1

    out = os.path.join(
        os.path.dirname(BASE), "criativo_refeito", "narracao_chirp_ssml_teste.mp3"
    )
    os.makedirs(os.path.dirname(out), exist_ok=True)
    print(f"Voz: {VOICE}")
    print(f"Caracteres enviados (texto + marcas SSML): {len(SSML)}")
    print("Custo estimado: US$ 0,00 — dentro do 1 milhao de caracteres gratis/mes.")

    response = requests.post(
        ENDPOINT,
        headers={"Content-Type": "application/json", "X-Goog-Api-Key": key},
        json={
            "input": {"ssml": SSML},
            "voice": {"languageCode": "pt-BR", "name": VOICE},
            "audioConfig": {"audioEncoding": "MP3"},
        },
        timeout=120,
    )
    if response.status_code != 200:
        print(f"Falhou: HTTP {response.status_code} — {response.text[:300]}")
        return 1
    import base64

    audio = base64.b64decode(response.json().get("audioContent") or "")
    if len(audio) < 1000:
        print("Resposta sem audio valido.")
        return 1
    with open(out, "wb") as f:
        f.write(audio)
    print(f"OK — {len(audio) // 1024} KB salvos em {out}")
    print("Ouve e compara com a versao gratuita atual: a entonacao muda por trecho.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
