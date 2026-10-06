"""QA multimodal de imagem e vídeo finais."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from typing import Any

from google.genai import types


QUALITY_DIMENSIONS = (
    "rosto",
    "maos",
    "celular",
    "texto",
    "logo",
    "contraste",
    "personagem",
    "cenario",
    "coerencia_publico",
    "coerencia_roteiro",
    "overlay_cobertura",
    "cta",
    "canal",
)

CRITICAL_DIMENSIONS = {"rosto", "maos", "celular", "texto", "canal", "overlay_cobertura", "coerencia_roteiro"}
STAGE_BY_DIMENSION = {
    "rosto": "imagem",
    "maos": "imagem",
    "celular": "imagem",
    "personagem": "imagem",
    "cenario": "imagem",
    "texto": "layout",
    "logo": "layout",
    "contraste": "layout",
    "cta": "layout",
    "canal": "layout",
    "coerencia_publico": "copy",
    "coerencia_roteiro": "copy",
    "overlay_cobertura": "imagem",
}


@dataclass(frozen=True)
class QualityFinding:
    dimension: str
    score: float
    ok: bool
    reason: str
    recommended_stage: str


@dataclass
class VisualQualityResult:
    enabled: bool
    skipped: bool
    provider: str
    model: str
    overall_score: float | None
    passed: bool
    findings: list[QualityFinding]
    error: str = ""

    @property
    def recommended_stage(self) -> str:
        failed = [item for item in self.findings if not item.ok]
        if not failed:
            return ""
        stages = [item.recommended_stage for item in failed]
        for preferred in ("copy", "imagem", "video", "layout", "audio"):
            if preferred in stages:
                return preferred
        return stages[0]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["findings"] = [asdict(item) for item in self.findings]
        data["recommended_stage"] = self.recommended_stage
        return data


def _is_video(path: str) -> bool:
    return os.path.splitext(path.lower())[1] in {".mp4", ".mov", ".webm", ".mkv"}


def _extract_video_frames(path: str, directory: str) -> list[str]:
    pattern = os.path.join(directory, "frame_%02d.jpg")
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        path,
        "-vf",
        "fps=1/3,scale=720:-2",
        "-frames:v",
        "3",
        "-q:v",
        "4",
        pattern,
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if result.returncode != 0:
        return []
    return [
        os.path.join(directory, name)
        for name in sorted(os.listdir(directory))
        if name.startswith("frame_") and name.endswith(".jpg")
    ]


def _read_media_files(path: str) -> list[tuple[bytes, str]]:
    media_paths: list[str] = [path]
    with tempfile.TemporaryDirectory(prefix="guardian_qa_") as directory:
        if _is_video(path):
            media_paths = _extract_video_frames(path, directory)
        media_files: list[tuple[bytes, str]] = []
        for media_path in media_paths[:3]:
            try:
                with open(media_path, "rb") as media_file:
                    media_files.append((media_file.read(), "image/jpeg"))
            except OSError:
                continue
        return media_files


def _read_media_parts(path: str) -> list[Any]:
    return [
        types.Part.from_bytes(data=data, mime_type=mime_type)
        for data, mime_type in _read_media_files(path)
    ]


def _parse_json(text: str) -> dict[str, Any]:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    parsed = json.loads(cleaned)
    return parsed if isinstance(parsed, dict) else {}


class GeminiVisualQualityAuditor:
    """Analisa somente assets finais e retorna correção localizada."""

    def __init__(
        self,
        client: Any,
        *,
        model: str = "gemini-3.6-flash",
        enabled: bool = True,
        required: bool = False,
        minimum_score: float = 7.0,
        vision_router: Any = None,
    ):
        self.client = client
        self.model = model
        self.enabled = enabled
        self.required = required
        self.minimum_score = minimum_score
        self.vision_router = vision_router

    def _skipped(self, reason: str) -> VisualQualityResult:
        return VisualQualityResult(
            enabled=self.enabled,
            skipped=True,
            provider="gemini",
            model=self.model,
            overall_score=None,
            passed=not self.required,
            findings=[],
            error=reason,
        )

    def audit(
        self,
        creative_data: dict,
        config: dict,
        assets: dict,
    ) -> VisualQualityResult:
        if not self.enabled:
            return self._skipped("QA multimodal desativada.")
        if self.client is None:
            return self._skipped("Cliente Gemini indisponível.")

        candidates = (
            assets.get("commercial_video_file"),
            assets.get("static_image_file"),
        )
        asset_path = next(
            (
                path for path in candidates
                if isinstance(path, str) and os.path.isfile(path)
            ),
            "",
        )
        if not asset_path:
            return self._skipped("Asset final ausente para análise multimodal.")
        media_files = _read_media_files(asset_path)
        if not media_files:
            return self._skipped("Não foi possível preparar frames para análise.")
        parts = [
            types.Part.from_bytes(data=data, mime_type=mime_type)
            for data, mime_type in media_files
        ]

        brief = creative_data.get("creative_brief") or {}
        prompt = (
            "Você é um auditor de qualidade de criativos publicitários. "
            "Avalie os frames anexados contra o brief abaixo. "
            "Não invente defeitos que não estejam visíveis. "
            "Retorne SOMENTE JSON válido no formato: "
            '{"overall_score": 0, "checks": {"rosto": {"score": 0, "ok": false, "reason": ""}}}. '
            f"Critérios obrigatórios: {', '.join(QUALITY_DIMENSIONS)}. "
            "Cada score deve ser de 0 a 10 e ok só pode ser true a partir de 7. "
            f"Brief: público={brief.get('publico', config.get('publico', ''))}; "
            f"golpe={brief.get('golpe', config.get('golpe', ''))}; "
            f"personagem={brief.get('personagem', '')}; cenário={brief.get('cenario', '')}; "
            f"canal={config.get('canal', '')}; mídia={config.get('midia', '')}. "
            "REGRA CRÍTICA PARA 'celular': conte os aparelhos físicos visíveis. Deve existir "
            "exatamente um smartphone comum, segurado naturalmente pela personagem, inteiro "
            "e sem corte nas bordas. Reprove 'celular' obrigatoriamente (ok=false e score no "
            "máximo 3) se houver dois ou mais aparelhos, celular duplicado, mockup ampliado, "
            "segunda tela, interface flutuante, close-up/inserção de tela ou aparelho atrás "
            "dos cards. Os cards inferiores de alerta e solução adicionados na pós-produção "
            "não contam como aparelhos. Verifique também se os textos pós-produzidos estão "
            "legíveis, se o CTA é claro, se o logo está presente e se não há deformações. "
            "Reprove qualquer texto, bolha de conversa, logo ou rótulo legível "
            "inventado pela IA dentro da cena-base; textos permitidos devem aparecer "
            "somente nos overlays da pós-produção. "
            f"Roteiro escrito: {creative_data.get('desenvolvimento_copy', '')}; "
            f"Narração do áudio: {(creative_data.get('narration_script') or (assets.get('narration_script') if isinstance(assets, dict) else ''))}; "
            "REGRA CRÍTICA PARA 'overlay_cobertura': a headline fica no TOPO e os cards embaixo. "
            "Reprove overlay_cobertura, rosto e celular (ok=false, score no máximo 3) se a headline "
            "ou os cards taparem o rosto ou o smartphone. Rosto e celular devem ficar na faixa central, "
            "inteiros e visíveis. "
            "REGRA CRÍTICA PARA 'coerencia_roteiro': descritivo e áudio devem ter o MESMO desfecho. "
            "Se o áudio diz que o Guardian AI evitou a perda, reprove coerencia_roteiro (ok=false, "
            "score no máximo 3) quando o roteiro afirmar que a vítima já enviou o PIX, já perdeu "
            "dinheiro ou já sofreu o golpe concluído. "
        )
        try:
            if self.vision_router is not None:
                response = self.vision_router.generate_vision(prompt, media_files)
                response_text = response.text
                provider = response.provider
                model = response.model
                try:
                    payload = _parse_json(response_text)
                except (TypeError, ValueError, json.JSONDecodeError):
                    if response.provider != "opencode":
                        raise
                    print("⚠️ DeepSeek retornou QA inválida — usando Gemini 3.6.")
                    response = self.vision_router.generate_vision(
                        prompt,
                        media_files,
                        force_gemini=True,
                    )
                    response_text = response.text
                    provider = response.provider
                    model = response.model
                    payload = _parse_json(response_text)
            else:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=[prompt, *parts],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.0,
                    ),
                )
                response_text = getattr(response, "text", "") or ""
                provider = "gemini"
                model = self.model
                payload = _parse_json(response_text)
            overall = max(0.0, min(10.0, float(payload.get("overall_score", 0))))
            findings: list[QualityFinding] = []
            checks = payload.get("checks") or {}
            for dimension in QUALITY_DIMENSIONS:
                item = checks.get(dimension) or {}
                score = max(0.0, min(10.0, float(item.get("score", overall))))
                ok = bool(item.get("ok", score >= self.minimum_score))
                findings.append(
                    QualityFinding(
                        dimension=dimension,
                        score=score,
                        ok=ok and score >= self.minimum_score,
                        reason=str(item.get("reason") or "Sem observação."),
                        recommended_stage=STAGE_BY_DIMENSION.get(dimension, "copy"),
                    )
                )
            critical_failures = [
                item for item in findings
                if item.dimension in CRITICAL_DIMENSIONS and not item.ok
            ]
            passed = overall >= self.minimum_score and not critical_failures
            return VisualQualityResult(
                enabled=True,
                skipped=False,
                provider=provider,
                model=model,
                overall_score=round(overall, 2),
                passed=passed,
                findings=findings,
            )
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            return self._skipped(f"Resposta multimodal inválida: {exc}")
        except Exception as exc:
            return self._skipped(f"Falha na QA multimodal: {exc}")
