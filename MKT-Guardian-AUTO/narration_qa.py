"""QA de narração da Fase 1 — dicção e volume por frase.

Lições aprendidas com o criativo da Dona Helena (2026-12-11),
aprovado pelo LEANDRO com ElevenLabs v4:

- A marca ``[urgent]`` logo no início embaralhou a dicção:
  "Voz clonada pode pedir PIX" saiu como "Você clonada...
  primeiro PIX" (ouvido pelo LEANDRO e confirmado por
  transcrição). ``[rushed]`` tem o mesmo risco.
- A marca ``[slowly]`` derrubou o volume do trecho em cerca
  de 7 dB ("Era a voz clonada" a -26,7 LUFS contra cerca de
  -20 LUFS do resto). Por isso ``[slowly]`` também é removida.
- O volume geral pode estar certo e uma frase estar baixa:
  medir LUFS por frase, não só o total.
- Transcritor pequeno (tiny) não enxerga defeito de dicção.
  Usar Whisper ``small`` com probabilidade por palavra.

Regras de bloqueio:
- Dicção: palavra de conteúdo ouvida como outra palavra, ou
  com probabilidade abaixo de ~0,60, bloqueia. Exceção:
  termos estrangeiros da marca ("Guardian", "AI", "WhatsApp",
  "PIX"), que o transcritor em português ouve mal mesmo
  quando a pronúncia está certa ("AI" tem que sair em inglês,
  "ei-ai" — quem confirma é o ouvido do LEANDRO).
- Volume por frase: frase mais de 3 dB abaixo da frase mais
  alta bloqueia.

Sem dependências obrigatórias: o núcleo é só biblioteca
padrão. ``faster-whisper`` e ``ffmpeg``/``ffprobe`` são
usados quando disponíveis; sem eles, o resultado traz
avisos (warnings) em vez de quebrar — ambiente sem Whisper
não reprova narração, só não consegue conferir a dicção.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

# Configuração aprovada pelo LEANDRO em 2026-12-11.
APPROVED_VOICE_ID = "QttbagfgqUCm9K0VgUyT"
APPROVED_MODEL_ID = "eleven_v4"
APPROVED_STABILITY = 0.65
APPROVED_SIMILARITY_BOOST = 0.9
APPROVED_STYLE = 0.25

MIN_WORD_PROBABILITY = 0.60
MAX_SEGMENT_DROP_DB = 3.0
TARGET_LUFS = -20.0

# Termos que o transcritor em português ouve mal mesmo com a
# pronúncia certa. Não bloqueiam por dicção.
DICTION_EXCEPTIONS = {"guardian", "ai", "whatsapp", "pix"}

# Palavras funcionais curtas: probabilidade baixa nelas é
# comum e não indica defeito de dicção.
FUNCTION_WORDS = {
    "a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do",
    "da", "dos", "das", "em", "no", "na", "nos", "nas", "e", "ou",
    "que", "se", "por", "para", "com", "sem", "ao", "aos",
}

_TAG_RE = re.compile(r"\[[^\]]*\]")
_WORD_RE = re.compile(r"[0-9]+|[^\W\d_]+", re.UNICODE)
_LUFS_RE = re.compile(r'"input_i"\s*:\s*"(-?\d+(?:\.\d+)?)"')


def strip_audio_tags(text: str) -> str:
    """Remove marcas de direção [urgent], [excited] etc."""
    return re.sub(r"\s+", " ", _TAG_RE.sub(" ", str(text or ""))).strip()


def sanitize_elevenlabs_text(text: str) -> str:
    """Remove marcas que comprovadamente estragam a narração.

    - ``[urgent]`` / ``[rushed]`` no início: embaralham a
      dicção do gancho (evidência de 2026-12-11).
    - ``[slowly]`` em qualquer lugar: derruba o volume do
      trecho em ~7 dB (evidência de 2026-12-11).
    Outras marcas (ex.: ``[excited]``) são mantidas.
    """
    clean = str(text or "")
    clean = re.sub(r"\[\s*slowly\s*\]", " ", clean, flags=re.IGNORECASE)
    # Só no começo do texto (antes da primeira palavra falada).
    clean = re.sub(
        r"^\s*(\[\s*(?:urgent|rushed)\s*\]\s*)+",
        "",
        clean,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", clean).strip()


def normalize_word(word: str) -> str:
    """Minúsculas, sem acento, sem pontuação. 'Áudio!' -> 'audio'."""
    decomposed = unicodedata.normalize("NFKD", str(word or "").lower())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", plain)


def script_words(script: str) -> list[str]:
    """Palavras faladas do roteiro, normalizadas, sem marcas."""
    return [
        normalize_word(w)
        for w in _WORD_RE.findall(strip_audio_tags(script))
        if normalize_word(w)
    ]


def check_diction(
    script: str,
    transcribed: list[tuple[str, float]],
    *,
    min_probability: float = MIN_WORD_PROBABILITY,
) -> list[dict]:
    """Compara roteiro esperado x palavras transcritas.

    ``transcribed`` é lista de (palavra, probabilidade).
    Retorna lista de problemas de dicção (vazia = aprovado).
    """
    expected = script_words(script)
    heard = [
        (normalize_word(word), float(prob))
        for word, prob in transcribed
        if normalize_word(word)
    ]
    issues: list[dict] = []
    matcher = difflib.SequenceMatcher(
        a=expected, b=[word for word, _ in heard], autojunk=False
    )
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                word = expected[i1 + offset]
                prob = heard[j1 + offset][1]
                if (
                    prob < min_probability
                    and word not in DICTION_EXCEPTIONS
                    and word not in FUNCTION_WORDS
                ):
                    issues.append(
                        {
                            "tipo": "probabilidade_baixa",
                            "esperado": word,
                            "ouvido": word,
                            "probabilidade": round(prob, 3),
                        }
                    )
        elif tag in {"replace", "delete"}:
            for index in range(i1, i2):
                word = expected[index]
                if word in DICTION_EXCEPTIONS or word in FUNCTION_WORDS:
                    continue
                heard_words = " ".join(w for w, _ in heard[j1:j2])
                issues.append(
                    {
                        "tipo": "palavra_trocada" if tag == "replace" else "palavra_ausente",
                        "esperado": word,
                        "ouvido": heard_words,
                        "probabilidade": None,
                    }
                )
    return issues


def check_segment_loudness(
    segments: list[tuple[str, float]],
    *,
    max_drop_db: float = MAX_SEGMENT_DROP_DB,
) -> list[dict]:
    """Frases (rótulo, LUFS) mais de ``max_drop_db`` abaixo da
    frase mais alta são problema de volume por trecho."""
    usable = [(label, float(lufs)) for label, lufs in segments if lufs is not None]
    if len(usable) < 2:
        return []
    loudest = max(lufs for _, lufs in usable)
    return [
        {
            "tipo": "volume_segmento_baixo",
            "trecho": label,
            "lufs": round(lufs, 2),
            "mais_alto_lufs": round(loudest, 2),
            "diferenca_db": round(loudest - lufs, 2),
        }
        for label, lufs in usable
        if loudest - lufs > max_drop_db
    ]


def _run(command: list[str], timeout: int = 60) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _probe_duration(audio_path: str) -> float | None:
    if not shutil.which("ffprobe"):
        return None
    result = _run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "csv=p=0", audio_path,
        ],
        timeout=20,
    )
    try:
        return float((result.stdout or "").strip()) if result else None
    except ValueError:
        return None


def _measure_lufs(audio_path: str, start: float | None = None,
                  end: float | None = None) -> float | None:
    if not shutil.which("ffmpeg"):
        return None
    command = ["ffmpeg", "-hide_banner"]
    if start is not None:
        command += ["-ss", f"{start:.3f}"]
    if end is not None:
        command += ["-to", f"{end:.3f}"]
    command += [
        "-i", audio_path, "-af", "loudnorm=print_format=json",
        "-f", "null", "-",
    ]
    result = _run(command, timeout=60)
    match = _LUFS_RE.search(result.stderr or "") if result else None
    return float(match.group(1)) if match else None


def _transcribe(audio_path: str) -> tuple[list[tuple[str, float]], list[dict], str]:
    """Retorna (palavras, segmentos, aviso). Sem faster-whisper,
    palavras vazias e aviso explicando — nunca levanta exceção."""
    try:
        from faster_whisper import WhisperModel
    except Exception:
        return [], [], (
            "faster-whisper não instalado: dicção não conferida. "
            "Instale com 'pip install faster-whisper' para ativar o gate."
        )
    try:
        model_name = os.getenv("MKT_WHISPER_MODEL", "small")
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        segments, _info = model.transcribe(
            audio_path, language="pt", word_timestamps=True
        )
        words: list[tuple[str, float]] = []
        segment_list: list[dict] = []
        for segment in segments:
            segment_list.append(
                {
                    "start": round(float(segment.start), 3),
                    "end": round(float(segment.end), 3),
                    "text": str(segment.text).strip(),
                }
            )
            for word in segment.words or []:
                words.append((str(word.word), float(word.probability)))
        return words, segment_list, ""
    except Exception as exc:  # modelo indisponível, áudio inválido etc.
        return [], [], f"transcrição indisponível ({exc}): dicção não conferida."


def audit_narration(audio_path: str, script: str) -> dict:
    """Audita uma narração: duração, LUFS geral, dicção e
    volume por frase. Degrada com avisos, sem quebrar."""
    warnings: list[str] = []
    result: dict = {
        "audio": audio_path,
        "duration_seconds": None,
        "integrated_lufs": None,
        "target_lufs": TARGET_LUFS,
        "diction_issues": [],
        "segment_loudness_issues": [],
        "segments": [],
        "warnings": warnings,
        "blocking": False,
    }
    if not audio_path or not os.path.isfile(audio_path):
        warnings.append("arquivo de áudio não encontrado: narração não auditada.")
        return result

    result["duration_seconds"] = _probe_duration(audio_path)
    if result["duration_seconds"] is None:
        warnings.append("ffprobe indisponível: duração não medida.")
    result["integrated_lufs"] = _measure_lufs(audio_path)
    if result["integrated_lufs"] is None:
        warnings.append("ffmpeg indisponível: volume (LUFS) não medido.")

    words, segments, warning = _transcribe(audio_path)
    if warning:
        warnings.append(warning)
    if words and script:
        result["diction_issues"] = check_diction(script, words)
    elif words and not script:
        warnings.append("roteiro não informado: dicção não comparada.")

    if segments and shutil.which("ffmpeg"):
        measured: list[tuple[str, float]] = []
        for segment in segments:
            lufs = _measure_lufs(audio_path, segment["start"], segment["end"])
            segment["lufs"] = lufs
            if lufs is not None:
                measured.append((segment["text"][:60], lufs))
        result["segment_loudness_issues"] = check_segment_loudness(measured)
    result["segments"] = segments
    result["blocking"] = bool(
        result["diction_issues"] or result["segment_loudness_issues"]
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="QA de narração: dicção (Whisper small) e volume por frase."
    )
    parser.add_argument("audio", help="arquivo de áudio da narração")
    parser.add_argument("--script", default="", help="roteiro falado esperado")
    args = parser.parse_args(argv)
    result = audit_narration(args.audio, args.script)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["blocking"] else 0


if __name__ == "__main__":
    sys.exit(main())
