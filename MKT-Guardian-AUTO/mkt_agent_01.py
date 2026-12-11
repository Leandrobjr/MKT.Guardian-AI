import os
import re
import json
import time
import random
import shutil
import subprocess
from datetime import datetime
from typing import Any
import requests
from PIL import Image, ImageDraw, ImageFont
from google import genai
from google.genai import types
from env_loader import load_project_env

from visual_variety import VisualVarietyEngine
from channel_presets import format_preset_summary, resolve_channel_preset, resolve_vertical_companion_preset
from build_info import MEDIA_FACTORY_VERSION, print_build_banner
from video_motion import build_natural_frame_sequence, motion_prompt_suffix, still_video_zoom_filter
from video_compositor import compile_kling_pipeline, compose_still_with_overlay
from composition_templates import get_composition_template
from overlay_safe_frame import (
    card_top_from_template,
    headline_band_from_template,
    reframe_subject_for_overlay,
)
from tts_narration import (
    NARRATION_CLOSING,
    build_narration_script,
    card_solucao_text,
    narration_quality_errors,
    narration_sales_contract_errors,
    resolve_overlay_cta,
)
from hybrid_tts import HybridTTSRouter
try:
    from cost_guard import expensive_video_allowed, record_cost, estimate_cost
except ImportError:  # pragma: no cover - roda sem o módulo novo
    def expensive_video_allowed(campaign_id: str = "") -> bool:
        return False

    def record_cost(*args, **kwargs):
        return {}

    def estimate_cost(*args, **kwargs):
        return 0.0

from storyboard import format_storyboard_prompt
from kling_client import (
    KLING_BASE_URL,
    explain_balance_error,
    fetch_resource_packages,
    format_balance_report,
    kling_headers,
    parse_kling_response,
)


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def resolve_image_generation_config(preset: dict | None = None) -> types.GenerateContentConfig:
    preset = preset or {}
    aspect = (
        os.getenv("GEMINI_IMAGE_ASPECT_RATIO", "").strip()
        or str(preset.get("aspect_ratio") or "9:16")
    )
    size = os.getenv("GEMINI_IMAGE_SIZE", "2K").strip() or "2K"
    return types.GenerateContentConfig(
        response_modalities=["TEXT", "IMAGE"],
        image_config=types.ImageConfig(aspect_ratio=aspect, image_size=size),
    )


class MediaFactory:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    APPEARANCE_MANDATE = (
        "MANDATORY CASTING: neat well-groomed Brazilian person, clean casual clothes "
        "(simple blouse or polo shirt, clean jeans or chinos), bright organized middle-income home, "
        "pleasant natural daylight, dignified everyday look — NO poverty aesthetics, NO ragged clothes, "
        "NO dark grimy rooms, NO luxury mansion."
    )
    COMPOSITION_LOCK = (
        "COMPOSITION LOCK: leave the TOP 22 percent empty — no face, no hands, no phone — "
        "reserved for a headline overlay. Place the person face and the single smartphone "
        "in the middle band (22 to 65 percent of the frame). Keep the BOTTOM 32 percent "
        "simple and low-detail for cards. Face and phone must stay fully visible, never "
        "covered by headline or lower cards."
    )
    # Identidade visual guardian-ai.app
    BRAND_NAVY = (11, 20, 36)
    BRAND_CARD = (15, 23, 42)
    BRAND_CARD_BORDER = (30, 58, 95)
    BRAND_GREEN = (52, 211, 153)
    BRAND_GREEN_DARK = (16, 185, 129)
    BRAND_TEXT = (255, 255, 255)
    BRAND_TEXT_MUTED = (148, 163, 184)
    BRAND_HIGHLIGHT = (251, 191, 36)
    BRAND_CTA_TEXT = (11, 20, 36)
    WHATSAPP_GREEN = (37, 211, 102)
    FONT_CANDIDATES = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]

    def __init__(self):
        load_project_env()
        self.gemini_key = os.getenv("GEMINI_API_KEY")
        self.kling_key = os.getenv("KLING_API_KEY")
        self.kling_enabled = env_flag("KLING_ENABLED", default=False)

        self.client = genai.Client(api_key=self.gemini_key)
        self.model_imagem = os.getenv("GEMINI_MODEL_IMAGEM", "gemini-3-pro-image")
        self.tts_router = HybridTTSRouter.from_env()

        self.kling_base_url = KLING_BASE_URL

        self.output_dir = os.path.join(self.BASE_DIR, "output_campanha")
        self.work_dir = os.path.join(self.output_dir, "_work")
        self.frames_brutos_dir = os.path.join(self.work_dir, "frames_brutos")
        self.frames_finais_dir = os.path.join(self.work_dir, "frames_finais")
        self.frames_loop_dir = os.path.join(self.work_dir, "frames_loop")
        self.base_audio_dir = os.path.join(self.BASE_DIR, "trilhas_sonoras")
        self.dir_suspense = os.path.join(self.base_audio_dir, "musicas_suspense")
        self.dir_corporativo = os.path.join(self.base_audio_dir, "musicas_corporativo")
        self.url_conversao = os.getenv("GUARDIAN_URL_CONVERSAO", "https://guardian-ai.app")
        self.card_body_font_size = 22
        self.visual_variety = VisualVarietyEngine(self.BASE_DIR)
        self.canvas_width = 1080
        self.canvas_height = 1920
        self.preset_midia: dict = {}

    def _kling_ready(self) -> bool:
        return bool(self.kling_enabled and (self.kling_key or os.getenv("KLING_ACCESS_KEY")))


    def _load_font(self, size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        candidates = self.FONT_CANDIDATES if bold else self.FONT_CANDIDATES[1:]
        for path in candidates:
            if os.path.exists(path):
                try:
                    return ImageFont.truetype(path, size)
                except OSError:
                    continue
        return ImageFont.load_default()

    def _text_width(self, draw: ImageDraw.ImageDraw, text: str, font) -> int:
        bbox = draw.textbbox((0, 0), text, font=font)
        return bbox[2] - bbox[0]

    def _wrap_text(self, draw: ImageDraw.ImageDraw, text: str, font, max_width: int, max_lines: int = 4) -> list[str]:
        words = text.split()
        lines: list[str] = []
        current: list[str] = []
        for word in words:
            if self._text_width(draw, word, font) > max_width:
                if current:
                    lines.append(" ".join(current))
                    current = []
                chunk = ""
                for ch in word:
                    trial = chunk + ch
                    if self._text_width(draw, trial, font) <= max_width:
                        chunk = trial
                    else:
                        if chunk:
                            lines.append(chunk)
                        chunk = ch
                if chunk:
                    if current:
                        lines.append(" ".join(current))
                        current = []
                    current = [chunk]
                continue
            trial = " ".join(current + [word]) if current else word
            if self._text_width(draw, trial, font) <= max_width:
                current.append(word)
            else:
                if current:
                    lines.append(" ".join(current))
                current = [word]
        if current:
            lines.append(" ".join(current))
        return lines[:max_lines]

    def _parse_highlight_spans(self, text: str, highlight_phrases: list[str]) -> list[tuple[str, bool]]:
        if not highlight_phrases or not text:
            return [(text, False)]
        work = text
        spans: list[tuple[str, bool]] = []
        while work:
            best = None
            for hp in highlight_phrases:
                variants = [
                    hp,
                    hp.strip('"').strip("'"),
                    hp.strip('"').strip("'").rstrip("!"),
                ]
                for variant in variants:
                    if not variant:
                        continue
                    idx = work.lower().find(variant.lower())
                    if idx != -1 and (best is None or idx < best[0]):
                        best = (idx, idx + len(variant), True)
            if best is None:
                spans.append((work, False))
                break
            idx, end, is_hi = best
            if idx > 0:
                spans.append((work[:idx], False))
            spans.append((work[idx:end], is_hi))
            work = work[end:]
        return spans

    def _flow_words_to_lines(
        self,
        draw: ImageDraw.ImageDraw,
        spans: list[tuple[str, bool]],
        font,
        max_width: int,
        max_lines: int,
    ) -> list[list[tuple[str, bool]]]:
        lines: list[list[tuple[str, bool]]] = [[]]
        line_widths = [0]

        def append_word(word: str, is_hi: bool) -> bool:
            prefix = " " if lines[-1] else ""
            trial = prefix + word
            w = self._text_width(draw, trial, font)
            if line_widths[-1] + w > max_width and lines[-1]:
                if len(lines) >= max_lines:
                    return False
                lines.append([])
                line_widths.append(0)
                prefix = ""
                trial = word
                w = self._text_width(draw, trial, font)
            lines[-1].append((word, is_hi))
            line_widths[-1] += w
            return True

        for seg, is_hi in spans:
            words = seg.split()
            if not words and seg:
                words = [seg]
            for word in words:
                if not append_word(word, is_hi):
                    return lines[:max_lines]
        return lines[:max_lines]

    def _draw_text_with_shadow(
        self, draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, font, fill=(255, 255, 255)
    ):
        x, y = xy
        for dx, dy in ((-2, -2), (2, -2), (-2, 2), (2, 2), (0, 3)):
            draw.text((x + dx, y + dy), text, font=font, fill=(0, 0, 0))
        draw.text((x, y), text, font=font, fill=fill)

    def _format_highlight_phrase(self, phrase: str) -> str:
        p = phrase.strip().strip('"').strip("'")
        if not p.endswith("!"):
            p += "!"
        return f'"{p.upper()}"'

    def _draw_rich_text_block(
        self,
        draw: ImageDraw.ImageDraw,
        box: tuple[int, int, int, int],
        text: str,
        font,
        default_color: tuple,
        highlight_phrases: list[str],
        highlight_color: tuple,
    ):
        x0, y0, x1, y1 = box
        max_w = x1 - x0 - 40
        fsize = getattr(font, "size", 22)
        line_h = max(fsize + 4, int(30 * self.canvas_height / 1920))
        max_lines = max(1, (y1 - y0 - 8) // line_h)

        spans = self._parse_highlight_spans(text, highlight_phrases)
        word_lines = self._flow_words_to_lines(draw, spans, font, max_w, max_lines)

        y = y0 + 2
        for word_line in word_lines:
            if y + line_h > y1:
                break
            x = x0 + 20
            for i, (word, is_hi) in enumerate(word_line):
                chunk = (" " if i > 0 else "") + word
                color = highlight_color if is_hi else default_color
                draw.text((x, y), chunk, font=font, fill=color)
                x += self._text_width(draw, chunk, font)
            y += line_h

    def _split_line_by_highlights(self, line: str, highlight_phrases: list[str]) -> list[tuple[str, bool]]:
        if not highlight_phrases or not line:
            return [(line, False)]
        work = line
        segments: list[tuple[str, bool]] = []
        while work:
            best = None
            for hp in highlight_phrases:
                hp_core = hp.upper().strip('"').strip("'").rstrip("!")
                idx = work.upper().find(hp_core)
                if idx != -1 and (best is None or idx < best[0]):
                    best = (idx, idx + len(hp_core))
            if best is None:
                segments.append((work, False))
                break
            idx, end = best
            if idx > 0:
                segments.append((work[:idx], False))
            segments.append((work[idx:end], True))
            work = work[end:]
        return segments

    def _scale_box(self, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """Escala coordenadas de layout desenhadas para 1080x1920."""
        ref_w, ref_h = 1080, 1920
        x0, y0, x1, y1 = box
        sx = self.canvas_width / ref_w
        sy = self.canvas_height / ref_h
        return (
            int(x0 * sx), int(y0 * sy),
            int(x1 * sx), int(y1 * sy),
        )

    def _composition_template(self) -> dict:
        preset = self.preset_midia or {}
        template = preset.get("composition_template")
        if template:
            return template
        return get_composition_template(
            preset.get("preset_id", "meta_reels")
        ).to_dict()

    def _template_color(
        self, role: str, fallback: tuple[int, int, int]
    ) -> tuple[int, int, int]:
        value = self._composition_template().get("colors", {}).get(role, fallback)
        return tuple(value)

    def _normalized_box(
        self, box: tuple[float, float, float, float]
    ) -> tuple[int, int, int, int]:
        x0, y0, x1, y1 = box
        return (
            int(x0 * self.canvas_width),
            int(y0 * self.canvas_height),
            int(x1 * self.canvas_width),
            int(y1 * self.canvas_height),
        )

    def _scaled_font_size(self, base_size: int, min_size: int = 14) -> int:
        """Escala fontes conforme o preset, preservando legibilidade no feed quadrado."""
        reference_height = 1080 if self.canvas_height <= 1080 else 1920
        return max(min_size, int(base_size * self.canvas_height / reference_height))

    @staticmethod
    def _positive_int_or_default(value, default: int) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return default
        return parsed if parsed > 0 else default

    def _card_layout(self) -> tuple:
        """Retorna as três regiões do template ativo: alerta, solução e CTA."""
        template = self._composition_template()
        boxes = tuple(
            self._normalized_box(tuple(region))
            for region in template.get("card_regions", [])
        )
        if len(boxes) != 3:
            boxes = (
                self._scale_box((36, 1306, 1044, 1476)),
                self._scale_box((36, 1486, 1044, 1581)),
                self._scale_box((36, 1591, 1044, 1686)),
            )
        print(
            f"[Layout] canvas={self.canvas_width}x{self.canvas_height} "
            f"template={template.get('template_id', 'fallback')} "
            f"alerta_y={boxes[0][1]}-{boxes[0][3]} "
            f"solucao_y={boxes[1][1]}-{boxes[1][3]} "
            f"cta_y={boxes[2][1]}-{boxes[2][3]}"
        )
        return boxes

    def _draw_ad_scrim(
        self, img: Image.Image, top_y: int, bottom_y: int, extra_top_fade: int = 0
    ):
        """Painel translúcido único atrás dos 3 cards — une a UI visualmente
        (efeito 'glass panel') em vez de 3 caixas soltas sobre a foto."""
        margin = int(18 * self.canvas_width / 1080)
        x0, x1 = margin, self.canvas_width - margin
        w = x1 - x0
        radius = int(30 * self.canvas_width / 1080)

        if extra_top_fade > 0:
            fade_h = extra_top_fade
            fade = Image.new("RGBA", (w, fade_h), (0, 0, 0, 0))
            fdraw = ImageDraw.Draw(fade)
            scrim = self._template_color("scrim", (6, 12, 24))
            fdraw.rounded_rectangle(
                (0, 0, w, fade_h + radius), radius=radius,
                fill=(*scrim, 70),
            )
            img.paste(fade, (x0, top_y - fade_h), fade)

        h = bottom_y - top_y
        if h <= 0 or w <= 0:
            return
        panel = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        pdraw = ImageDraw.Draw(panel)
        scrim = self._template_color("scrim", (6, 12, 24))
        pdraw.rounded_rectangle((0, 0, w, h), radius=radius, fill=(*scrim, 195))
        img.paste(panel, (x0, top_y), panel)

    def _draw_headline_branded(
        self, draw: ImageDraw.ImageDraw, headline: str, highlight_phrases: list[str]
    ):
        template = self._composition_template()
        font_size = self._scaled_font_size(
            int(template.get("headline_font_size", 42)), min_size=28
        )
        font = self._load_font(font_size, bold=True)
        safe_left, safe_top, safe_right, _safe_bottom = tuple(
            self._composition_template().get("safe_area", (0.06, 0.06, 0.06, 0.06))
        )
        safe_x0 = int(safe_left * self.canvas_width)
        safe_x1 = int((1 - safe_right) * self.canvas_width)
        max_w = safe_x1 - safe_x0
        lines = self._wrap_text(
            draw,
            headline.upper(),
            font,
            max_w,
            max_lines=int(template.get("headline_max_lines", 3)),
        )
        y = int(
            max(float(template.get("headline_top", 0.055)), safe_top)
            * self.canvas_height
        )
        _logo_x, logo_y, logo_size, _logo_font, _logo_label = self._logo_layout(draw)
        y = max(y, logo_y + logo_size + int(16 * self.canvas_height / 1920))
        line_h = max(font_size + 8, int(50 * self.canvas_height / 1920))
        center_x = (safe_x0 + safe_x1) // 2
        for line in lines:
            segments = self._split_line_by_highlights(line, highlight_phrases)
            total_w = sum(self._text_width(draw, seg, font) for seg, _ in segments)
            x = center_x - total_w // 2
            for seg, is_hi in segments:
                color = self._template_color(
                    "highlight" if is_hi else "headline",
                    self.BRAND_GREEN if is_hi else self.BRAND_TEXT,
                )
                self._draw_text_with_shadow(draw, (x, y), seg, font, color)
                x += self._text_width(draw, seg, font)
            y += line_h

    def _logo_layout(
        self, draw: ImageDraw.ImageDraw
    ) -> tuple[int, int, int, ImageFont.ImageFont, str]:
        template = self._composition_template()
        safe_left, safe_top, _safe_right, _safe_bottom = tuple(
            template.get("safe_area", (0.06, 0.06, 0.06, 0.06))
        )
        margin = max(
            int(float(template.get("logo_margin", 0.045)) * self.canvas_width),
            int(safe_left * self.canvas_width),
        )
        font_size = self._scaled_font_size(
            int(template.get("logo_font_size", 24)), min_size=14
        )
        font = self._load_font(font_size, bold=True)
        label = "GUARDIAN AI"
        anchor = template.get("logo_anchor", "top_left")
        text_width = self._text_width(draw, label, font)
        logo_size = max(font_size + 10, 38)
        group_width = logo_size + int(10 * self.canvas_width / 1080) + text_width
        x = margin if anchor != "top_right" else self.canvas_width - margin - group_width
        y = (
            max(margin, int(safe_top * self.canvas_height))
            if not anchor.startswith("bottom")
            else self.canvas_height - margin - logo_size
        )
        return x, y, logo_size, font, label

    def _draw_logo(self, draw: ImageDraw.ImageDraw) -> None:
        """Desenha símbolo e wordmark em pós-produção, sem depender da imagem gerada."""
        x, y, logo_size, font, label = self._logo_layout(draw)
        radius = max(8, logo_size // 5)
        draw.rounded_rectangle(
            (x, y, x + logo_size, y + logo_size),
            radius=radius,
            fill=self.BRAND_GREEN,
            outline=self.BRAND_NAVY,
            width=max(2, logo_size // 18),
        )
        shield = [
            (x + logo_size // 2, y + 8),
            (x + logo_size - 10, y + 15),
            (x + logo_size - 13, y + logo_size // 2 + 5),
            (x + logo_size // 2, y + logo_size - 8),
            (x + 13, y + logo_size // 2 + 5),
            (x + 10, y + 15),
        ]
        draw.polygon(shield, fill=self.BRAND_NAVY)
        label_x = x + logo_size + int(10 * self.canvas_width / 1080)
        label_y = y + max(0, (logo_size - getattr(font, "size", logo_size)) // 2)
        draw.text(
            (label_x, label_y),
            label,
            font=font,
            fill=self._template_color("headline", self.BRAND_TEXT),
            stroke_width=max(1, getattr(font, "size", logo_size) // 18),
            stroke_fill=self._template_color("scrim", (6, 12, 24)),
        )

    def _draw_brand_card(
        self,
        draw: ImageDraw.ImageDraw,
        box: tuple[int, int, int, int],
        title: str,
        body: str,
        title_color: tuple,
        body_color: tuple,
        highlight_phrases: list[str] | None = None,
        highlight_color: tuple | None = None,
    ):
        x0, y0, x1, y1 = box
        radius = int(16 * self.canvas_width / 1080)
        draw.rounded_rectangle(
            box,
            radius=radius,
            fill=(*self._template_color("card", self.BRAND_CARD), 235),
            outline=self._template_color("card_border", self.BRAND_CARD_BORDER),
            width=1,
        )
        accent_w = max(4, int(6 * self.canvas_width / 1080))
        accent_pad = max(8, int(10 * self.canvas_height / 1920))
        draw.rounded_rectangle(
            (x0 + accent_pad, y0 + accent_pad, x0 + accent_pad + accent_w, y1 - accent_pad),
            radius=accent_w // 2, fill=title_color,
        )
        text_x0 = x0 + accent_pad + accent_w + int(12 * self.canvas_width / 1080)
        font_title_size = self._scaled_font_size(17, min_size=12)
        template_body_size = int(
            self._composition_template().get(
                "card_body_font_size", self.card_body_font_size
            )
        )
        font_body_size = self._scaled_font_size(template_body_size, min_size=13)
        font_title = self._load_font(font_title_size, bold=True)
        font_body = self._load_font(font_body_size, bold=True)
        title_y_offset = max(8, int(12 * self.canvas_height / 1920))
        body_y_offset = max(24, int(36 * self.canvas_height / 1920))
        line_h = max(font_body_size + 3, int(27 * self.canvas_height / 1920))
        draw.text((text_x0, y0 + title_y_offset), title, font=font_title, fill=title_color)
        body_box = (text_x0 - 20, y0 + body_y_offset, x1, y1 - 6)
        max_body_lines = max(1, (body_box[3] - body_box[1]) // line_h)
        if highlight_phrases:
            self._draw_rich_text_block(
                draw, body_box, body, font_body, body_color,
                highlight_phrases, highlight_color or self.BRAND_HIGHLIGHT,
            )
        else:
            lines = self._wrap_text(draw, body, font_body, (x1 - text_x0) - 20, max_lines=max_body_lines)
            y = y0 + body_y_offset + 2
            for line in lines:
                if y + line_h > body_box[3]:
                    break
                draw.text((text_x0, y), line, font=font_body, fill=body_color)
                y += line_h

    def _draw_cta_button(self, draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], main_text: str, url: str):
        radius = int(30 * self.canvas_width / 1080)
        cta_color = self._template_color("cta", self.BRAND_GREEN)
        draw.rounded_rectangle(
            box,
            radius=radius,
            fill=cta_color,
            outline=self.BRAND_GREEN_DARK,
            width=2,
        )
        box_h = box[3] - box[1]
        template_cta_size = self._positive_int_or_default(
            getattr(self, "cta_font_size_override", None),
            self._positive_int_or_default(
                self._composition_template().get("cta_font_size"), 24
            ),
        )
        font_main_size = self._scaled_font_size(
            min(template_cta_size, 20 if box_h < 110 else template_cta_size),
            min_size=14,
        )
        url_size = self._positive_int_or_default(
            getattr(self, "url_font_size_override", None),
            22 if box_h < 110 else 24,
        )
        font_url_size = self._scaled_font_size(url_size, min_size=11)
        font_main = self._load_font(font_main_size, bold=True)
        font_url = self._load_font(font_url_size, bold=True)
        cta_line_h = font_main_size + 4
        url_clean = url.replace("https://", "").replace("http://", "")
        reserved_bottom = font_url_size + max(6, int(10 * self.canvas_height / 1920))
        available_h = box_h - reserved_bottom - max(8, int(12 * self.canvas_height / 1920))
        max_lines = max(1, min(2, available_h // cta_line_h))
        lines = self._wrap_text(draw, main_text.upper(), font_main, box[2] - box[0] - 40, max_lines=max_lines)
        text_block_h = len(lines) * cta_line_h
        y = box[1] + max(6, (available_h - text_block_h) // 2) + max(6, int(10 * self.canvas_height / 1920))
        for line in lines:
            x = (box[0] + box[2]) // 2 - self._text_width(draw, line, font_main) // 2
            draw.text(
                (x, y),
                line,
                font=font_main,
                fill=self._template_color("cta_text", self.BRAND_CTA_TEXT),
            )
            y += cta_line_h
        url_bottom_padding = self._positive_int_or_default(
            getattr(self, "url_bottom_padding_override", None),
            max(20, int(30 * self.canvas_height / 1920)),
        )
        url_y = box[3] - font_url_size - url_bottom_padding
        xu = (box[0] + box[2]) // 2 - self._text_width(draw, url_clean, font_url) // 2
        draw.text(
            (xu, url_y),
            url_clean,
            font=font_url,
            fill=self._template_color("cta_text", self.BRAND_CTA_TEXT),
        )

    def _reframe_source(self, image_path: str) -> "Image.Image":
        image = Image.open(image_path).convert("RGB")
        template = self._composition_template()
        return reframe_subject_for_overlay(
            image,
            self.canvas_width,
            self.canvas_height,
            headline_band_from_template(template),
            card_top_from_template(template),
        )

    def _write_reframed_base(self, image_path: str) -> str:
        os.makedirs(self.work_dir, exist_ok=True)
        output = os.path.join(
            self.work_dir,
            f"base_reframed_{self.canvas_width}x{self.canvas_height}.jpg",
        )
        self._reframe_source(image_path).save(output, "JPEG", quality=95)
        return output

    def _compose_still_safe(self, image_path: str, *args, **kwargs):
        return compose_still_with_overlay(self._write_reframed_base(image_path), *args, **kwargs)

    def _draw_headline_scrim(self, img: Image.Image) -> None:
        band = int(self.canvas_height * headline_band_from_template(self._composition_template()))
        if band <= 0:
            return
        panel = Image.new("RGBA", (self.canvas_width, band), (0, 0, 0, 0))
        draw = ImageDraw.Draw(panel)
        scrim = self._template_color("scrim", (6, 12, 24))
        for y in range(band):
            alpha = int(200 * (1 - (y / band) ** 1.15)) + 25
            draw.line((0, y, self.canvas_width, y), fill=(*scrim, min(210, alpha)))
        img.paste(panel, (0, 0), panel)

    def _compose_frame_pillow(
        self,
        frame_path: str,
        out_path: str,
        headline: str,
        alerta: str,
        solucao: str,
        cta: str,
        url: str,
        frases_destaque: list[str] | None = None,
    ):
        img = self._reframe_source(frame_path)
        self._draw_headline_scrim(img)
        draw = ImageDraw.Draw(img)
        highlights = frases_destaque or []

        self._draw_logo(draw)
        self._draw_headline_branded(draw, headline, highlights)
        alerta_box, solucao_box, cta_box = self._card_layout()
        self._draw_ad_scrim(
            img,
            alerta_box[1] - int(14 * self.canvas_height / 1920),
            cta_box[3] + int(10 * self.canvas_height / 1920),
            extra_top_fade=int(46 * self.canvas_height / 1920),
        )

        self._draw_brand_card(
            draw, alerta_box,
            "MENSAGEM SUSPEITA NO WHATSAPP",
            alerta,
            self._template_color("whatsapp", self.WHATSAPP_GREEN),
            self._template_color("headline", self.BRAND_TEXT),
            highlight_phrases=highlights,
            highlight_color=self._template_color("highlight", self.BRAND_HIGHLIGHT),
        )
        self._draw_brand_card(
            draw, solucao_box,
            "GUARDIAN AI — PROTEÇÃO WHATSAPP",
            solucao,
            self._template_color("cta", self.BRAND_GREEN),
            self._template_color("headline", self.BRAND_TEXT),
        )
        self._draw_cta_button(draw, cta_box, cta, url)

        img.save(out_path, "JPEG", quality=95)

    def _compose_overlay_png(
        self,
        out_path: str,
        headline: str,
        alerta: str,
        solucao: str,
        cta: str,
        url: str,
        frases_destaque: list[str] | None = None,
    ):
        """Camada PNG transparente (cards/headline) — aplicada uma vez sobre o vídeo Kling."""
        img = Image.new("RGBA", (self.canvas_width, self.canvas_height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        highlights = frases_destaque or []

        self._draw_logo(draw)
        self._draw_headline_branded(draw, headline, highlights)
        alerta_box, solucao_box, cta_box = self._card_layout()
        self._draw_ad_scrim(
            img,
            alerta_box[1] - int(14 * self.canvas_height / 1920),
            cta_box[3] + int(10 * self.canvas_height / 1920),
            extra_top_fade=int(46 * self.canvas_height / 1920),
        )

        self._draw_brand_card(
            draw, alerta_box,
            "MENSAGEM SUSPEITA NO WHATSAPP",
            alerta,
            self._template_color("whatsapp", self.WHATSAPP_GREEN),
            self._template_color("headline", self.BRAND_TEXT),
            highlight_phrases=highlights,
            highlight_color=self._template_color("highlight", self.BRAND_HIGHLIGHT),
        )
        self._draw_brand_card(
            draw, solucao_box,
            "GUARDIAN AI — PROTEÇÃO WHATSAPP",
            solucao,
            self._template_color("cta", self.BRAND_GREEN),
            self._template_color("headline", self.BRAND_TEXT),
        )
        self._draw_cta_button(draw, cta_box, cta, url)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        img.save(out_path, "PNG")

    def _compile_kling_native(
        self,
        kling_raw: str,
        overlay_png: str,
        audio_path: str,
        output_path: str,
        boom_path: str,
    ) -> bool:
        duration = self._get_audio_duration(audio_path)
        slowdown = float(self.preset_midia.get("video_slowdown", 1.35))
        return compile_kling_pipeline(
            kling_raw, overlay_png, audio_path, output_path, boom_path,
            self.canvas_width, self.canvas_height, duration, slowdown=slowdown,
        )

    def _warn_narration_duration(self, audio_path: str) -> None:
        preset = self.preset_midia or {}
        target = preset.get("target_narration_seconds")
        if not target:
            return
        dur = self._get_audio_duration(audio_path)
        if dur > float(target) + 3:
            print(
                f"⚠️ Narração {dur:.0f}s — acima do alvo {target}s para "
                f"{preset.get('label', 'canal')}. Prefira copy mais curta na Etapa 4."
            )

    def _compile_legacy_frames(self, audio_path: str, output_path: str) -> bool:
        """Fallback: pipeline antigo JPEG + ping-pong se FFmpeg nativo falhar."""
        frames = sorted(f for f in os.listdir(self.frames_finais_dir) if f.endswith(".jpg"))
        if not frames:
            return False
        self._compile_processed_video(audio_path, output_path)
        return os.path.isfile(output_path)

    def _compose_all_frames(
        self, headline: str, alerta: str, solucao: str, cta: str, url: str,
        frases_destaque: list[str] | None = None,
    ):
        frames = sorted(f for f in os.listdir(self.frames_brutos_dir) if f.endswith(".jpg"))
        if not frames:
            print("❌ Nenhum frame bruto — overlay não aplicado.")
            return False
        print(f"📐 [Pillow] Compondo {len(frames)} frames (identidade Guardian AI)...")
        for frame in frames:
            src = os.path.join(self.frames_brutos_dir, frame)
            dst = os.path.join(self.frames_finais_dir, frame)
            self._compose_frame_pillow(src, dst, headline, alerta, solucao, cta, url, frases_destaque)
        print(f"✅ Overlay aplicado em {len(frames)} frames.")
        return True

    def _apply_pillow_layout(
        self, input_image_path: str, output_path: str,
        headline: str, alerta: str, solucao: str, cta: str, url: str,
        frases_destaque: list[str] | None = None,
    ):
        self._compose_frame_pillow(
            input_image_path, output_path, headline, alerta, solucao, cta, url, frases_destaque,
        )

    def _build_visual_prompt(self, creative_data: dict, max_chars: int = 2900) -> str:
        """Monta o prompt visual com prioridade: cena e regras obrigatórias nunca são
        cortadas; estilo/proibições cedem espaço primeiro se o texto passar de max_chars
        (a API Kling rejeita prompts acima de ~3072 caracteres com HTTP 400)."""
        cena = creative_data.get("direcao_arte_emocional") or (
            "Documentary photorealistic photo of an ordinary Brazilian person in everyday clothes "
            "at home, holding a smartphone showing the WhatsApp chat screen with green message bubbles."
        )
        visuais = creative_data.get("regras_visuais") or {}
        obrigatorias = visuais.get("regras_obrigatorias", [])
        proibicoes = visuais.get("proibicoes", [])
        estilo = visuais.get(
            "estilo_fotografico",
            (creative_data.get("creative_brief") or {}).get(
                "estilo_visual",
                "Photorealistic documentary advertising, natural daylight, Brazilian everyday environment.",
            ),
        )
        preset = creative_data.get("preset_midia") or {}
        ratio_hint = preset.get("visual_ratio_hint") or (
            "Vertical 9:16 composition, all subjects fully visible without crop, "
            "clean image with no text overlays (text added later in post-production)."
        )
        is_video = "Vídeo" in creative_data.get("tipo_midia_selecionada", "")
        motion = motion_prompt_suffix() if is_video else ""
        brief = creative_data.get("creative_brief") or {}
        brief_block = (
            f"CREATIVE BRIEF: audience {brief.get('publico', '')}; "
            f"scam {brief.get('golpe', '')}; character {brief.get('personagem', '')}; "
            f"scenario {brief.get('cenario', '')}. "
            "Keep the visual aligned with this brief; do not render text."
        )
        reference = creative_data.get("visual_reference") or {}
        reference_block = ""
        if reference:
            accepted = "; ".join(str(item) for item in reference.get("aceito", [])[:3])
            rejected = "; ".join(str(item) for item in reference.get("rejeitado", [])[:4])
            reference_block = (
                "VISUAL REFERENCE LOCK: "
                f"id {reference.get('reference_id', '')}; "
                f"wardrobe {reference.get('vestuario', '')}; "
                f"setting {reference.get('ambiente', '')}; "
                f"lighting {reference.get('iluminacao', '')}; "
                f"framing {reference.get('enquadramento', '')}; "
                f"palette {reference.get('paleta', '')}; "
                f"accept {accepted}; reject {rejected}."
            )
        storyboard_block = format_storyboard_prompt(creative_data.get("storyboard") or [])
        # Identidade única da campanha já é garantida pelo sufixo do VisualVarietyEngine
        # embutido em `cena` (evita duplicar instrução de unicidade no prompt).

        essenciais = [self.APPEARANCE_MANDATE, self.COMPOSITION_LOCK, brief_block, cena.strip()]
        if reference_block:
            essenciais.append(reference_block)
        if storyboard_block:
            essenciais.append(storyboard_block)
        phone_clause = (creative_data.get("phone_screen_clause") or "").strip()
        if phone_clause:
            essenciais.append(phone_clause)
        if obrigatorias:
            essenciais.append("MANDATORY: " + " ".join(obrigatorias))
        essenciais.append(ratio_hint)
        if motion:
            essenciais.append(motion)

        opcionais = [estilo.strip()]
        if proibicoes:
            opcionais.append("FORBIDDEN: " + " ".join(proibicoes))

        prompt = " ".join(essenciais + opcionais)
        if len(prompt) > max_chars:
            prompt = " ".join(essenciais + opcionais[:1])
        if len(prompt) > max_chars:
            prompt = " ".join(essenciais)
        if len(prompt) > max_chars:
            prompt = prompt[:max_chars].rsplit(" ", 1)[0]
        return prompt

    def _slug_filename(self, text: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "_", text.lower().strip())
        return slug.strip("_") or "geral"

    def _resolve_midia_slug(self, creative_data: dict) -> str:
        formato = creative_data.get("tipo_midia_selecionada", "")
        if "Vídeo" in formato or "video" in formato.lower():
            return "video"
        return "imagem"

    def _allocate_campaign_seq(self, publico: str, midia: str, date_str: str) -> int:
        pattern = re.compile(
            rf"^(\d+)_{re.escape(publico)}_{re.escape(midia)}_{re.escape(date_str)}(?:_|\.|$)"
        )
        max_seq = 0
        if os.path.isdir(self.output_dir):
            for fname in os.listdir(self.output_dir):
                if fname.startswith("_"):
                    continue
                match = pattern.match(fname)
                if match:
                    max_seq = max(max_seq, int(match.group(1)))
        return max_seq + 1

    def _resolve_output_names(self, creative_data: dict) -> dict:
        publico = self._slug_filename(
            creative_data.get("publico_slug") or creative_data.get("publico_id") or "geral"
        )
        midia = self._resolve_midia_slug(creative_data)
        date_str = datetime.now().strftime("%Y-%m-%d")
        seq = self._allocate_campaign_seq(publico, midia, date_str)
        basename = f"{seq}_{publico}_{midia}_{date_str}"
        os.makedirs(self.work_dir, exist_ok=True)
        return {
            "basename": basename,
            "seq": seq,
            "publico": publico,
            "midia": midia,
            "date": date_str,
            "video": os.path.join(self.output_dir, f"{basename}.mp4"),
            "final_image": os.path.join(self.output_dir, f"{basename}.jpg"),
            "base_image": os.path.join(self.output_dir, f"{basename}_base.jpg"),
            "audio": os.path.join(self.output_dir, f"{basename}.mp3"),
            "voice_raw": os.path.join(self.work_dir, f"{basename}_voz.mp3"),
            "kling_raw": os.path.join(self.work_dir, f"{basename}_kling_raw.mp4"),
            "overlay_png": os.path.join(self.work_dir, f"{basename}_overlay.png"),
            "boomerang": os.path.join(self.work_dir, f"{basename}_boomerang.mp4"),
            "vertical_image": os.path.join(self.output_dir, f"{basename}_9x16.jpg"),
            "vertical_video": os.path.join(self.output_dir, f"{basename}_9x16.mp4"),
            "vertical_overlay_png": os.path.join(self.work_dir, f"{basename}_overlay_9x16.png"),
        }


    def _activate_preset(self, preset: dict) -> dict:
        previous = {
            "preset": self.preset_midia,
            "width": self.canvas_width,
            "height": self.canvas_height,
        }
        self.preset_midia = preset
        self.canvas_width = self._positive_int_or_default(preset.get("width"), 1080)
        self.canvas_height = self._positive_int_or_default(preset.get("height"), 1920)
        return previous

    def _restore_preset(self, previous: dict) -> None:
        self.preset_midia = previous["preset"]
        self.canvas_width = previous["width"]
        self.canvas_height = previous["height"]

    def _should_emit_vertical_companion(self) -> bool:
        preset = self.preset_midia or {}
        ratio = str(preset.get("aspect_ratio") or "")
        width = int(preset.get("width") or self.canvas_width or 0)
        height = int(preset.get("height") or self.canvas_height or 0)
        return ratio in {"1:1", "1/1"} or (width > 0 and width == height)

    def _produce_vertical_companion(
        self,
        *,
        base_image: str,
        audio: str,
        names: dict,
        headline: str,
        alerta: str,
        solucao: str,
        cta: str,
        url: str,
        frases: list[str],
    ) -> dict:
        if not self._should_emit_vertical_companion() or not os.path.isfile(base_image):
            return {}
        previous = self._activate_preset(resolve_vertical_companion_preset())
        try:
            vertical_image = names["vertical_image"]
            vertical_video = names["vertical_video"]
            self._apply_pillow_layout(
                base_image,
                vertical_image,
                headline,
                alerta,
                solucao,
                cta,
                url,
                frases,
            )
            video_ok = False
            if self._audio_ok(audio):
                overlay_png = names["vertical_overlay_png"]
                self._compose_overlay_png(
                    overlay_png, headline, alerta, solucao, cta, url, frases
                )
                duration = self._get_audio_duration(audio)
                zoom = still_video_zoom_filter(
                    self.canvas_width, self.canvas_height, int(duration * 25), 25
                )
                video_ok = self._compose_still_safe(
                    base_image,
                    overlay_png,
                    audio,
                    vertical_video,
                    duration,
                    self.canvas_width,
                    self.canvas_height,
                    zoom,
                )
                if not video_ok:
                    self._compile_still_video(vertical_image, audio, vertical_video)
                    video_ok = os.path.isfile(vertical_video)
            print(
                f"📱 Companion 9:16: {os.path.basename(vertical_image)} "
                f"video={'ok' if video_ok else 'sem audio'}"
            )
            return {
                "vertical_image_file": vertical_image if os.path.isfile(vertical_image) else "",
                "vertical_video_file": vertical_video if video_ok and os.path.isfile(vertical_video) else "",
            }
        finally:
            self._restore_preset(previous)

    def _audio_ok(self, path: str, min_bytes: int = 5000) -> bool:
        return os.path.isfile(path) and os.path.getsize(path) >= min_bytes

    def _overlay_from_creative(self, creative_data: dict) -> dict:
        frases: list[str] = []
        if creative_data.get("frase_destaque_golpista"):
            frases.append(creative_data["frase_destaque_golpista"])
        frases.extend(creative_data.get("frases_destaque_extra", []))
        return {
            "headline": creative_data.get("gancho_atencao_inicial", ""),
            "alerta": creative_data.get("texto_card_notificacao", ""),
            "solucao": card_solucao_text(),
            "cta": resolve_overlay_cta(creative_data),
            "url": creative_data.get("link_conversao", self.url_conversao),
            "frases_destaque": frases,
        }

    def reapply_overlay_only(self, creative_data: dict, prior_assets: dict) -> dict:
        """Recompõe cards/overlay mantendo áudio e mídia base — para correções de layout."""
        print(f"\n🔄 [Fábrica v{MEDIA_FACTORY_VERSION}] Recompondo overlay (layout — sem regerar copy/áudio/Kling)...")

        self.card_body_font_size = self._positive_int_or_default(creative_data.get("overlay_card_font_size"), 20)
        self.cta_font_size_override = creative_data.get("overlay_cta_font_size")
        self.url_font_size_override = creative_data.get("overlay_url_font_size")
        self.url_bottom_padding_override = creative_data.get(
            "overlay_url_bottom_padding"
        )
        self.preset_midia = creative_data.get("preset_midia") or resolve_channel_preset(
            creative_data.get("canal_veiculacao_selecionado", ""),
            creative_data.get("tipo_midia_selecionada", ""),
        )
        self.canvas_width = self._positive_int_or_default(self.preset_midia.get("width"), 1080)
        self.canvas_height = self._positive_int_or_default(self.preset_midia.get("height"), 1920)
        ov = self._overlay_from_creative(creative_data)

        audio_path = prior_assets.get("audio_file", "")
        video_path = prior_assets.get("commercial_video_file", "")
        final_image = prior_assets.get("static_image_file", "")
        kling_raw = prior_assets.get("kling_raw_file", "")
        base_image = prior_assets.get("base_image_file", "")

        if isinstance(final_image, str) and final_image in ("N/A", "Não solicitada", "Não solicitado"):
            final_image = ""
        if isinstance(base_image, str) and base_image in ("N/A", "Não solicitada", "Não solicitado"):
            base_image = ""

        os.makedirs(self.frames_finais_dir, exist_ok=True)

        recomposed = False
        overlay_png = os.path.join(self.work_dir, f"{prior_assets.get('basename', 'camp')}_overlay.png")
        self._compose_overlay_png(
            overlay_png, ov["headline"], ov["alerta"], ov["solucao"], ov["cta"], ov["url"], ov["frases_destaque"],
        )

        if kling_raw and os.path.isfile(kling_raw):
            print(f"🎞️ Recompondo via FFmpeg nativo: {os.path.basename(kling_raw)}")
            boom_path = os.path.join(self.work_dir, f"{prior_assets.get('basename', 'camp')}_boomerang.mp4")
            if self._audio_ok(audio_path) and video_path:
                recomposed = self._compile_kling_native(kling_raw, overlay_png, audio_path, video_path, boom_path)
            if not recomposed:
                print("⚠️ FFmpeg nativo falhou — tentando fallback JPEG...")
                self._extract_frames(kling_raw)
                recomposed = self._compose_all_frames(
                    ov["headline"], ov["alerta"], ov["solucao"], ov["cta"], ov["url"], ov["frases_destaque"],
                )
                if recomposed and self._audio_ok(audio_path) and video_path:
                    self._compile_legacy_frames(audio_path, video_path)
        elif base_image and os.path.isfile(base_image):
            print(f"🖼️ Reutilizando imagem base: {os.path.basename(base_image)}")
            if self._audio_ok(audio_path) and video_path and os.path.isfile(base_image):
                duration = self._get_audio_duration(audio_path)
                zoom = still_video_zoom_filter(self.canvas_width, self.canvas_height, int(duration * 25), 25)
                recomposed = self._compose_still_safe(
                    base_image, overlay_png, audio_path, video_path,
                    duration, self.canvas_width, self.canvas_height, zoom,
                )
            out_img = final_image or base_image.replace("_base.", ".")
            self._apply_pillow_layout(
                base_image, out_img,
                ov["headline"], ov["alerta"], ov["solucao"], ov["cta"], ov["url"], ov["frases_destaque"],
            )
            recomposed = recomposed or os.path.isfile(out_img)
            final_image = out_img
        else:
            bruts = [f for f in os.listdir(self.frames_brutos_dir) if f.endswith(".jpg")]
            if bruts:
                print(f"🎞️ Reutilizando {len(bruts)} frames em cache...")
                recomposed = self._compose_all_frames(
                    ov["headline"], ov["alerta"], ov["solucao"], ov["cta"], ov["url"], ov["frases_destaque"],
                )
                if recomposed and self._audio_ok(audio_path) and video_path:
                    self._compile_processed_video(audio_path, video_path, keep_frames=True)

        if not recomposed:
            print("⚠️ Não foi possível recompor — será necessário regerar mídia completa.")
            return prior_assets

        print("✅ Overlay recomposto com quebra de texto nos cards.")
        basename = prior_assets.get("basename") or "camp"
        companion = self._produce_vertical_companion(
            base_image=base_image if base_image and os.path.isfile(str(base_image)) else "",
            audio=audio_path,
            names={
                "vertical_image": os.path.join(self.output_dir, f"{basename}_9x16.jpg"),
                "vertical_video": os.path.join(self.output_dir, f"{basename}_9x16.mp4"),
                "vertical_overlay_png": os.path.join(self.work_dir, f"{basename}_overlay_9x16.png"),
            },
            headline=ov["headline"],
            alerta=ov["alerta"],
            solucao=ov["solucao"],
            cta=ov["cta"],
            url=ov["url"],
            frases=ov["frases_destaque"],
        )
        return {
            **prior_assets,
            "static_image_file": final_image or prior_assets.get("static_image_file"),
            "commercial_video_file": video_path if os.path.isfile(str(video_path)) else prior_assets.get("commercial_video_file"),
            "recomposed": True,
            **companion,
        }

    def _build_narration_for_tts(self, creative_data: dict) -> str:
        script = build_narration_script(
            creative_data.get("gancho_atencao_inicial", ""),
            creative_data.get("desenvolvimento_copy", ""),
            self._trim_narration_for_preset,
            self.preset_midia or {},
        )
        print(f"🔊 Fechamento narração: {NARRATION_CLOSING}")
        contract_errors = [
            *narration_quality_errors(script),
            *narration_sales_contract_errors(script),
        ]
        if contract_errors:
            raise RuntimeError(
                "Roteiro de narracao comercial invalido: "
                + "; ".join(contract_errors)
            )
        self.last_narration_script = script
        return script

    def _regenerate_audio_and_remux(self, creative_data: dict, prior_assets: dict) -> str:
        """Gera nova narração e retorna path do áudio mixado."""
        basename = prior_assets.get("basename", "campanha")
        canal = creative_data.get("canal_veiculacao_selecionado", "Meta Ads (Instagram/Facebook)")
        voice_raw = os.path.join(self.work_dir, f"{basename}_voz.mp3")
        audio_out = prior_assets.get("audio_file") or os.path.join(self.output_dir, f"{basename}.mp3")

        texto_tts = self._build_narration_for_tts(creative_data)
        voz = self._generate_audio(texto_tts, voice_raw, self.preset_midia)
        if not self._audio_ok(voz):
            return ""
        voz = self._fit_narration_to_preset(voz, voice_raw)
        mixed = self._mix_background_track(voz, canal, audio_out, self.preset_midia)
        self._warn_narration_duration(mixed)
        return mixed if self._audio_ok(mixed) else ""

    def reapply_audio_only(self, creative_data: dict, prior_assets: dict) -> dict:
        """Regera só narração/áudio e remuxa vídeo — sem regerar copy Gemini/Kling."""
        print(f"\n🔊 [Fábrica v{MEDIA_FACTORY_VERSION}] Regerando narração (pronúncia/áudio)...")

        self.preset_midia = creative_data.get("preset_midia") or resolve_channel_preset(
            creative_data.get("canal_veiculacao_selecionado", ""),
            creative_data.get("tipo_midia_selecionada", ""),
        )
        self.canvas_width = self._positive_int_or_default(self.preset_midia.get("width"), 1080)
        self.canvas_height = self._positive_int_or_default(self.preset_midia.get("height"), 1920)

        audio_path = self._regenerate_audio_and_remux(creative_data, prior_assets)
        if not audio_path:
            print("⚠️ Falha ao regerar áudio.")
            return prior_assets

        video_path = prior_assets.get("commercial_video_file", "")
        kling_raw = prior_assets.get("kling_raw_file", "")
        base_image = prior_assets.get("base_image_file", "")
        basename = prior_assets.get("basename", "campanha")
        overlay_png = os.path.join(self.work_dir, f"{basename}_overlay.png")
        boom_path = os.path.join(self.work_dir, f"{basename}_boomerang.mp4")

        remuxed = False
        if kling_raw and os.path.isfile(kling_raw) and os.path.isfile(overlay_png):
            remuxed = self._compile_kling_native(kling_raw, overlay_png, audio_path, video_path, boom_path)
        elif base_image and os.path.isfile(base_image) and os.path.isfile(overlay_png):
            duration = self._get_audio_duration(audio_path)
            zoom = still_video_zoom_filter(self.canvas_width, self.canvas_height, int(duration * 25), 25)
            remuxed = self._compose_still_safe(
                base_image, overlay_png, audio_path, video_path,
                duration, self.canvas_width, self.canvas_height, zoom,
            )
        elif video_path and os.path.isfile(str(video_path)):
            print("⚠️ Remux parcial — áudio atualizado; vídeo pode precisar regerar mídia completa.")

        print("✅ Narração regerada com soletração correta do site.")
        return {
            **prior_assets,
            "audio_file": audio_path,
            "commercial_video_file": video_path if remuxed or os.path.isfile(str(video_path)) else prior_assets.get("commercial_video_file"),
            "audio_regenerated": True,
            "narration_script": getattr(self, "last_narration_script", ""),
        }

    @staticmethod
    def _visual_risk_profile(
        creative_data: dict,
        extra_text: str = "",
    ) -> tuple[list[str], bool]:
        source = (
            " ".join(
                str(creative_data.get(field) or "")
                for field in (
                    "direcao_arte_emocional",
                    "texto_card_notificacao",
                    "creative_brief",
                    "storyboard",
                    "tipo_midia_selecionada",
                )
            )
            + f" {extra_text}"
        ).lower()
        flags: list[str] = []
        if any(term in source for term in ("smartphone", "celular", "phone screen")):
            flags.append("smartphone")
        if "whatsapp" in source or "mensagem" in source:
            flags.append("interface_mensagem")
        if any(term in source for term in ("lower third", "terço inferior", "card")):
            flags.append("overlays")
        if any(term in source for term in ("texto legível", "texto na tela", "mockup")):
            flags.append("texto_ou_mockup")
        high_risk = len(flags) >= 3 and "smartphone" in flags
        return flags, high_risk

    def _generate_visual_candidates(
        self,
        prompt: str,
        base_image_path: str,
        creative_data: dict,
        basename: str,
        *,
        visual_auditor: Any = None,
        audit_config: dict | None = None,
    ) -> dict:
        flags, high_risk = self._visual_risk_profile(creative_data, prompt)
        primary_generated = self._generate_gemini_image(
            prompt,
            base_image_path,
            creative_data=creative_data,
            basename=basename,
        )
        selection = {
            "visual_candidate_count": 1,
            "visual_candidate_selected": "primary",
            "visual_risk_flags": flags,
            "visual_generated": bool(primary_generated),
        }
        if not primary_generated or not high_risk or not os.path.isfile(base_image_path):
            return selection

        candidate_path = os.path.join(
            self.work_dir,
            f"{basename}_candidate2.jpg",
        )
        candidate_prompt = (
            f"{prompt} "
            "VISUAL CANDIDATE 2: create a clearly different composition while preserving "
            "the exact protagonist gender, public, scam context, one physical smartphone, "
            "safe margins and all post-production text restrictions."
        )
        candidate_generated = self._generate_gemini_image(
            candidate_prompt,
            candidate_path,
            creative_data=creative_data,
            basename=f"{basename}_candidate2",
        )
        if not candidate_generated or not os.path.isfile(candidate_path):
            return selection

        selection["visual_candidate_count"] = 2
        selection["visual_generated"] = True
        scored: list[tuple[float, str]] = []
        if visual_auditor is not None:
            for label, path in (("primary", base_image_path), ("candidate2", candidate_path)):
                try:
                    result = visual_auditor.audit(
                        creative_data,
                        audit_config or {},
                        {"static_image_file": path},
                    )
                except Exception:
                    continue
                if getattr(result, "skipped", False):
                    continue
                score = float(getattr(result, "overall_score", 0) or 0)
                if not getattr(result, "passed", False):
                    score -= 2.0
                scored.append((score, label))

        selected = max(scored)[1] if scored else "primary"
        if selected == "candidate2":
            shutil.copyfile(candidate_path, base_image_path)
        selection["visual_candidate_selected"] = selected
        try:
            os.remove(candidate_path)
        except OSError:
            pass
        print(
            f"🎯 Seleção visual: {selection['visual_candidate_count']} candidata(s), "
            f"escolhida={selected}, risco={','.join(flags)}"
        )
        return selection

    def regenerate_visual_only(
        self,
        creative_data: dict,
        prior_assets: dict,
        feedback: str = "",
        *,
        visual_auditor: Any = None,
        audit_config: dict | None = None,
    ) -> dict:
        """Nova imagem/vídeo estático — mantém copy, áudio e identidade aprovados."""
        print(f"\n🎨 [Fábrica v{MEDIA_FACTORY_VERSION}] Regerando visual (sem regerar copy/áudio)...")

        self.preset_midia = creative_data.get("preset_midia") or resolve_channel_preset(
            creative_data.get("canal_veiculacao_selecionado", ""),
            creative_data.get("tipo_midia_selecionada", ""),
        )
        self.canvas_width = self._positive_int_or_default(self.preset_midia.get("width"), 1080)
        self.canvas_height = self._positive_int_or_default(self.preset_midia.get("height"), 1080)
        self.cta_font_size_override = creative_data.get("overlay_cta_font_size")
        self.url_font_size_override = creative_data.get("overlay_url_font_size")
        self.url_bottom_padding_override = creative_data.get(
            "overlay_url_bottom_padding"
        )

        basename = prior_assets.get("basename", "campanha")
        base_image_path = prior_assets.get("base_image_file") or os.path.join(
            self.output_dir, f"{basename}_base.jpg"
        )
        final_design_path = prior_assets.get("static_image_file") or os.path.join(
            self.output_dir, f"{basename}.jpg"
        )
        video_output_path = prior_assets.get("commercial_video_file") or os.path.join(
            self.output_dir, f"{basename}.mp4"
        )
        audio_final_path = prior_assets.get("audio_file", "")
        overlay_png = os.path.join(self.work_dir, f"{basename}_overlay.png")

        if feedback:
            creative_data["direcao_arte_emocional"] = (
                f"{creative_data.get('direcao_arte_emocional', '').rstrip()}. "
                f"CORREÇÃO VISUAL OBRIGATÓRIA: {feedback}"
            )

        headline = creative_data.get("gancho_atencao_inicial", "")
        alerta_texto = creative_data.get("texto_card_notificacao", "")
        solucao_texto = card_solucao_text()
        cta_texto = resolve_overlay_cta(creative_data)
        url_conversao = creative_data.get("link_conversao", self.url_conversao)
        frases_destaque: list[str] = []
        if creative_data.get("frase_destaque_golpista"):
            frases_destaque.append(creative_data["frase_destaque_golpista"])

        publicidade_prompt = self._build_visual_prompt(creative_data)
        base_candidate_path = os.path.join(
            self.work_dir, f"{basename}_base_candidate.jpg"
        )
        final_candidate_path = os.path.join(
            self.work_dir, f"{basename}_final_candidate.jpg"
        )
        video_candidate_path = os.path.join(
            self.work_dir, f"{basename}_video_candidate.mp4"
        )
        visual_selection = self._generate_visual_candidates(
            publicidade_prompt,
            base_candidate_path,
            creative_data,
            basename,
            visual_auditor=visual_auditor,
            audit_config=audit_config,
        )
        if (
            not visual_selection.get("visual_generated")
            or not os.path.isfile(base_candidate_path)
        ):
            print("❌ Falha ao regerar imagem Gemini.")
            return prior_assets

        self._compose_overlay_png(
            overlay_png, headline, alerta_texto, solucao_texto, cta_texto, url_conversao, frases_destaque,
        )
        self._apply_pillow_layout(
            base_candidate_path, final_candidate_path,
            headline, alerta_texto, solucao_texto, cta_texto, url_conversao, frases_destaque,
        )
        if not os.path.isfile(final_candidate_path):
            print("❌ Falha ao compor o novo layout visual.")
            return prior_assets

        video_ok = False
        if self._audio_ok(audio_final_path) and os.path.isfile(base_candidate_path):
            duration = self._get_audio_duration(audio_final_path)
            zoom = still_video_zoom_filter(
                self.canvas_width, self.canvas_height, int(duration * 25), 25
            )
            video_ok = self._compose_still_safe(
                base_candidate_path, overlay_png, audio_final_path,
                video_candidate_path, duration,
                self.canvas_width, self.canvas_height, zoom,
            )
            if video_ok:
                print("✅ MP4 estático regerado (nova imagem + áudio original).")

        os.replace(base_candidate_path, base_image_path)
        os.replace(final_candidate_path, final_design_path)
        if video_ok and os.path.isfile(video_candidate_path):
            os.replace(video_candidate_path, video_output_path)

        return {
            **prior_assets,
            "static_image_file": final_design_path,
            "base_image_file": base_image_path,
            "commercial_video_file": video_output_path if video_ok else prior_assets.get("commercial_video_file"),
            "visual_regenerated": True,
            **visual_selection,
        }

    def regenerate_video_only(
        self, creative_data: dict, prior_assets: dict, feedback: str = ""
    ) -> dict:
        """Regera movimento Kling ou still estático, mantendo copy e áudio aprovados."""
        print(f"\n🎞️ [Fábrica v{MEDIA_FACTORY_VERSION}] Regerando somente vídeo...")
        if not self._kling_ready():
            print("⏭️ Kling desligado — recompondo still estático.")

        self.preset_midia = creative_data.get("preset_midia") or resolve_channel_preset(
            creative_data.get("canal_veiculacao_selecionado", ""),
            creative_data.get("tipo_midia_selecionada", ""),
        )
        self.canvas_width = self._positive_int_or_default(self.preset_midia.get("width"), 1080)
        self.canvas_height = self._positive_int_or_default(self.preset_midia.get("height"), 1920)
        basename = prior_assets.get("basename", "campanha")
        audio_path = prior_assets.get("audio_file", "")
        if not self._audio_ok(audio_path):
            print("❌ Áudio aprovado ausente — vídeo não foi recomposto.")
            return prior_assets

        prompt_data = dict(creative_data)
        if feedback:
            prompt_data["direcao_arte_emocional"] = (
                f"{creative_data.get('direcao_arte_emocional', '').rstrip()}. "
                f"CORREÇÃO DE MOVIMENTO OBRIGATÓRIA: {feedback}"
            )
        prompt = self._build_visual_prompt(prompt_data)
        raw_path = prior_assets.get("kling_raw_file") or os.path.join(
            self.work_dir, f"{basename}_kling_raw.mp4"
        )
        video_path = prior_assets.get("commercial_video_file") or os.path.join(
            self.output_dir, f"{basename}.mp4"
        )
        overlay_path = os.path.join(self.work_dir, f"{basename}_overlay.png")
        self._compose_overlay_png(
            overlay_path,
            creative_data.get("gancho_atencao_inicial", ""),
            creative_data.get("texto_card_notificacao", ""),
            card_solucao_text(),
            resolve_overlay_cta(creative_data),
            creative_data.get("link_conversao", self.url_conversao),
            [],
        )
        if not self._kling_ready():
            base_image = prior_assets.get("base_image_file") or prior_assets.get("static_image_file") or ""
            if not os.path.isfile(base_image):
                print("❌ Imagem-base ausente — still não foi recomposto.")
                return prior_assets
            duration = self._get_audio_duration(audio_path)
            zoom = still_video_zoom_filter(
                self.canvas_width, self.canvas_height, max(int(duration * 25), 75), 25
            )
            still_ok = self._compose_still_safe(
                base_image, overlay_path, audio_path, video_path,
                duration, self.canvas_width, self.canvas_height, zoom,
            )
            if not still_ok:
                return prior_assets
            return {
                **prior_assets,
                "commercial_video_file": video_path,
                "video_regenerated": True,
                "video_generation_mode": "static_fallback",
            }

        generated_raw = self._generate_kling_video(prompt, raw_path, basename=basename)
        if not generated_raw or not os.path.isfile(generated_raw):
            return prior_assets
        boom_path = os.path.join(self.work_dir, f"{basename}_boomerang.mp4")
        if not self._compile_kling_native(
            generated_raw, overlay_path, audio_path, video_path, boom_path
        ):
            return prior_assets
        return {
            **prior_assets,
            "commercial_video_file": video_path,
            "kling_raw_file": generated_raw,
            "video_regenerated": True,
        }

    def generate_campaign_assets(
        self,
        creative_data: dict,
        *,
        visual_auditor: Any = None,
        audit_config: dict | None = None,
    ) -> dict:
        self.card_body_font_size = self._positive_int_or_default(creative_data.get("overlay_card_font_size"), 22)
        self.cta_font_size_override = creative_data.get("overlay_cta_font_size")
        self.url_font_size_override = creative_data.get("overlay_url_font_size")
        self.url_bottom_padding_override = creative_data.get(
            "overlay_url_bottom_padding"
        )
        self.preset_midia = creative_data.get("preset_midia") or resolve_channel_preset(
            creative_data.get("canal_veiculacao_selecionado", ""),
            creative_data.get("tipo_midia_selecionada", ""),
        )
        self.canvas_width = self._positive_int_or_default(self.preset_midia.get("width"), 1080)
        self.canvas_height = self._positive_int_or_default(self.preset_midia.get("height"), 1920)

        print(f"\n🏭 [Fábrica de Mídia v{MEDIA_FACTORY_VERSION}] Compositor FFmpeg nativo + Pillow...")
        print(f"📁 Diretório de saída: {self.output_dir}")
        print(f"🎨 Modelo de imagem: {self.model_imagem}")
        print(f"📐 Preset ativo: {format_preset_summary(self.preset_midia)}")

        os.makedirs(self.output_dir, exist_ok=True)
        os.makedirs(self.work_dir, exist_ok=True)
        os.makedirs(self.frames_brutos_dir, exist_ok=True)
        os.makedirs(self.frames_finais_dir, exist_ok=True)

        names = self._resolve_output_names(creative_data)
        print(
            f"📛 Arquivos: {names['basename']} "
            f"(#{names['seq']} | {names['publico']} | {names['midia']} | {names['date']})"
        )

        formato_midia = creative_data.get("tipo_midia_selecionada", "Vídeo Vertical Reels (1080x1920)")
        canal_veiculacao = creative_data.get("canal_veiculacao_selecionado", "Meta Ads (Instagram/Facebook)")

        texto_audio_tts = self._build_narration_for_tts(creative_data)
        voz_pura_path = self._generate_audio(texto_audio_tts, names["voice_raw"], self.preset_midia)
        if not self._audio_ok(voz_pura_path):
            print(
                "❌ CRÍTICO: Narração não gerada por Chirp nem ElevenLabs. "
                "Verifique as credenciais e o modo AUDIO_TTS_MODE."
            )
        voz_pura_path = self._fit_narration_to_preset(voz_pura_path, names["voice_raw"])
        audio_final_path = self._mix_background_track(
            voz_pura_path, canal_veiculacao, names["audio"], self.preset_midia,
        )
        self._warn_narration_duration(audio_final_path)

        alerta_texto = creative_data.get("texto_card_notificacao", "")
        solucao_texto = card_solucao_text()
        creative_data["texto_card_solucao"] = solucao_texto
        cta_texto = resolve_overlay_cta(creative_data)
        url_conversao = creative_data.get("link_conversao", self.url_conversao)
        headline = creative_data.get("gancho_atencao_inicial", "")
        frases_destaque: list[str] = []
        if creative_data.get("frase_destaque_golpista"):
            frases_destaque.append(creative_data["frase_destaque_golpista"])
        frases_destaque.extend(creative_data.get("frases_destaque_extra", []))

        print(f"📝 Card golpe: {alerta_texto[:80]}...")
        print(f"🛡️ Card solução: {solucao_texto[:80]}...")
        print(f"🔗 Link: {url_conversao}")

        base_image_path = names["base_image"]
        final_design_path = names["final_image"]
        video_output_path = names["video"]

        publicidade_prompt = self._build_visual_prompt(creative_data)
        overlay_png = names["overlay_png"]
        self._compose_overlay_png(
            overlay_png,
            headline, alerta_texto, solucao_texto, cta_texto, url_conversao, frases_destaque,
        )
        visual_selection = {
            "visual_candidate_count": 1,
            "visual_candidate_selected": "not_applicable",
            "visual_risk_flags": self._visual_risk_profile(creative_data)[0],
        }

        if "Vídeo" in formato_midia:
            video_generation_mode = "kling_native"
            video_fallback_reason = ""
            video_bruto_path = ""
            if self._kling_ready():
                print("🎬 Solicitando clipe Kling AI...")
                video_bruto_path = self._generate_kling_video(
                    publicidade_prompt, names["kling_raw"], basename=names["basename"]
                )
            else:
                video_generation_mode = "static_fallback"
                video_fallback_reason = (
                    "Kling desligado: still gerado pelo Nano Banana Pro."
                    if not self.kling_enabled
                    else "Kling nao configurado: chave de API ausente."
                )
                print("⏭️ Kling desligado — still estático a partir do Nano Banana Pro...")

            if video_bruto_path and os.path.exists(video_bruto_path):
                native_ok = False
                if self._audio_ok(audio_final_path):
                    native_ok = self._compile_kling_native(
                        video_bruto_path, overlay_png, audio_final_path,
                        video_output_path, names["boomerang"],
                    )
                if native_ok:
                    print("✅ Vídeo Kling + overlay (movimento nativo preservado).")
                    self._apply_pillow_layout(
                        self._extract_poster_frame(video_bruto_path, names["base_image"]),
                        final_design_path,
                        headline, alerta_texto, solucao_texto, cta_texto, url_conversao, frases_destaque,
                    )
                else:
                    print("⚠️ Pipeline FFmpeg nativo falhou — fallback JPEG ping-pong...")
                    self._extract_frames(video_bruto_path)
                    overlay_ok = self._compose_all_frames(
                        headline, alerta_texto, solucao_texto, cta_texto, url_conversao, frases_destaque,
                    )
                    if overlay_ok and self._audio_ok(audio_final_path):
                        self._compile_legacy_frames(audio_final_path, video_output_path)
                    else:
                        print("❌ Vídeo NÃO gerado — overlay ou áudio inválido.")
            else:
                video_generation_mode = "static_fallback"
                video_fallback_reason = getattr(self, "last_kling_error", "") or "Kling indisponivel; foi criado um MP4 com imagem estatica, movimento leve e audio."
                print("⚠️ Fallback: Kling indisponível — gerando vídeo com imagem estática + overlay Guardian...")
                visual_selection = self._generate_visual_candidates(
                    publicidade_prompt,
                    base_image_path,
                    creative_data,
                    names["basename"],
                    visual_auditor=visual_auditor,
                    audit_config=audit_config,
                )
                if not visual_selection.get("visual_generated") or not os.path.isfile(
                    base_image_path
                ):
                    raise RuntimeError(
                        "Imagem-base não foi gerada; o asset final não foi criado."
                    )
                if self._audio_ok(audio_final_path):
                    duration = self._get_audio_duration(audio_final_path)
                    zoom = still_video_zoom_filter(self.canvas_width, self.canvas_height, int(duration * 25), 25)
                    still_ok = self._compose_still_safe(
                        base_image_path, overlay_png, audio_final_path, video_output_path,
                        duration, self.canvas_width, self.canvas_height, zoom,
                    )
                    if not still_ok:
                        self._apply_pillow_layout(
                            base_image_path, final_design_path,
                            headline, alerta_texto, solucao_texto, cta_texto, url_conversao, frases_destaque,
                        )
                        self._compile_still_video(final_design_path, audio_final_path, video_output_path)
                self._apply_pillow_layout(
                    base_image_path, final_design_path,
                    headline, alerta_texto, solucao_texto, cta_texto, url_conversao, frases_destaque,
                )

            companion = self._produce_vertical_companion(
                base_image=base_image_path,
                audio=audio_final_path,
                names=names,
                headline=headline,
                alerta=alerta_texto,
                solucao=solucao_texto,
                cta=cta_texto,
                url=url_conversao,
                frases=frases_destaque,
            )
            return {
                "basename": names["basename"],
                "audio_file": audio_final_path,
                "commercial_video_file": video_output_path if os.path.exists(video_output_path) else "FALHOU",
                "static_image_file": (
                    final_design_path if os.path.exists(final_design_path) else "Não solicitada"
                ),
                "kling_raw_file": video_bruto_path if video_bruto_path and os.path.exists(video_bruto_path) else "",
                "base_image_file": base_image_path if os.path.exists(base_image_path) else "",
                "tts_provider": getattr(self, "last_tts_provider", ""),
                "video_generation_mode": video_generation_mode,
                "video_fallback_reason": video_fallback_reason,
                "narration_script": getattr(self, "last_narration_script", ""),
                **visual_selection,
                **companion,
            }

        print("🖼️ Fluxo de imagem estática...")
        visual_selection = self._generate_visual_candidates(
            publicidade_prompt,
            base_image_path,
            creative_data,
            names["basename"],
            visual_auditor=visual_auditor,
            audit_config=audit_config,
        )
        if not visual_selection.get("visual_generated") or not os.path.isfile(
            base_image_path
        ):
            raise RuntimeError(
                "Imagem-base não foi gerada; o asset final não foi criado."
            )
        self._apply_pillow_layout(
            base_image_path, final_design_path,
            headline, alerta_texto, solucao_texto, cta_texto, url_conversao, frases_destaque,
        )

        # Combina imagem base (sem overlay baked) + overlay_png + áudio em MP4 para veiculação
        # ATENÇÃO: usa base_image_path para evitar texto duplicado (overlay_png já tem os cards)
        video_output_path = names["video"]
        video_ok = False
        if self._audio_ok(audio_final_path) and os.path.exists(base_image_path):
            duration = self._get_audio_duration(audio_final_path)
            zoom = still_video_zoom_filter(
                self.canvas_width, self.canvas_height, int(duration * 25), 25
            )
            video_ok = self._compose_still_safe(
                base_image_path, overlay_png, audio_final_path,
                video_output_path, duration,
                self.canvas_width, self.canvas_height, zoom,
            )
            if video_ok:
                print("✅ MP4 estático gerado (imagem + áudio).")
            else:
                print("⚠️ FFmpeg falhou ao gerar MP4 estático.")

        companion = self._produce_vertical_companion(
            base_image=base_image_path,
            audio=audio_final_path,
            names=names,
            headline=headline,
            alerta=alerta_texto,
            solucao=solucao_texto,
            cta=cta_texto,
            url=url_conversao,
            frases=frases_destaque,
        )
        return {
            "basename": names["basename"],
            "audio_file": audio_final_path,
            "static_image_file": final_design_path,
            "commercial_video_file": video_output_path if video_ok else "Não solicitado",
            "kling_raw_file": "",
            "base_image_file": base_image_path if os.path.exists(base_image_path) else "",
            "tts_provider": getattr(self, "last_tts_provider", ""),
            "narration_script": getattr(self, "last_narration_script", ""),
            **visual_selection,
            **companion,
        }

    def _generate_kling_video(
        self, prompt: str, raw_output_path: str, basename: str = ""
    ) -> str:
        self.last_kling_error = ""
        if not self.kling_enabled:
            self.last_kling_error = "Kling desligado (KLING_ENABLED=false)."
            print("⏭️ Kling desligado — API nao sera chamada.")
            return ""
        # Fase 1 — trava de custo: Kling só com aprovação explícita do
        # LEANDRO para esta campanha (MKT_ALLOW_KLING=true e id na
        # lista MKT_KLING_APPROVED_IDS). Sem isso, usa vídeo simples.
        if not expensive_video_allowed(basename or ""):
            self.last_kling_error = (
                "Kling bloqueado pela trava de custo da Fase 1: "
                "vídeo caro só com aprovação explícita para esta campanha."
            )
            print("⏭️ Kling bloqueado pela trava de custo — usando vídeo simples (FFmpeg).")
            return ""
        if not self.kling_key and not os.getenv("KLING_ACCESS_KEY"):
            print("❌ Kling: KLING_API_KEY ausente no .env")
            return ""

        balance = fetch_resource_packages(days=30)
        if balance.get("ok"):
            remaining = balance.get("total_remaining", 0)
            if remaining <= 0 and not balance.get("pending_packs"):
                print(format_balance_report(balance))
                self.last_kling_error = "Saldo da API Kling zerado."
                print("❌ Kling: saldo API zerado — usando fallback Gemini.")
                return ""
            if remaining > 0:
                print(f"💳 Kling API: ~{remaining:.1f} unidades disponíveis (pacotes online)")
        else:
            print(f"⚠️ Não foi possível consultar saldo Kling: {balance.get('message') or balance.get('error')}")

        headers = kling_headers()
        preset = self.preset_midia or {}
        kling_prompt = prompt
        if self.visual_variety.is_duplicate_prompt(kling_prompt):
            print("[!] Prompt Kling similar a campanha recente — variacao aplicada.")
            kling_prompt = (prompt + self.visual_variety.kling_variation_suffix())[:3000]
        print(f"📏 Kling prompt: {len(kling_prompt)} caracteres")
        if len(kling_prompt) > 3000:
            print("⚠️ Prompt próximo do limite Kling (máx. 3072) — truncado automaticamente.")
        payload = {
            "prompt": kling_prompt,
            "settings": {
                "duration": preset.get("kling_duration", 5),
                "resolution": preset.get("kling_resolution", "720p"),
                "aspect_ratio": preset.get("aspect_ratio", "9:16"),
            },
        }
        inicio = time.time()
        try:
            res = requests.post(
                f"{self.kling_base_url}/text-to-video/kling-3.0-turbo",
                headers=headers, json=payload, timeout=60,
            )
            if res.status_code != 200:
                parsed = parse_kling_response(res)
                print(f"❌ Kling HTTP {parsed['http_status']} | code={parsed.get('code')} | {parsed.get('message')}")
                if parsed.get("hint"):
                    print(f"   → {parsed['hint']}")
                extra = explain_balance_error(str(parsed.get("message", "")))
                if extra:
                    print(f"   → {extra}")
                return ""
            body = res.json()
            task_id = body.get("data", {}).get("id")
            if not task_id:
                print(f"❌ Kling sem task_id. Resposta: {str(body)[:300]}")
                return ""
            print("⏳ Renderizando na Kling AI (fila da nuvem — tempo varia)...")
            for tentativa in range(48):
                time.sleep(5)
                elapsed = int(time.time() - inicio)
                if tentativa % 2 == 0:
                    print(f"   ... {elapsed}s aguardando render Kling")
                status_res = requests.get(
                    f"{self.kling_base_url}/tasks?task_ids={task_id}",
                    headers=headers, timeout=30,
                )
                if status_res.status_code != 200:
                    parsed = parse_kling_response(status_res)
                    print(f"⚠️ Kling status HTTP {parsed['http_status']}: {parsed.get('message')}")
                    continue
                tasks = status_res.json().get("data", [])
                if not tasks:
                    continue
                task = tasks[0]
                status = task.get("status", "")
                if status == "succeeded":
                    video_url = task.get("outputs", [{}])[0].get("url")
                    if video_url:
                        os.makedirs(os.path.dirname(raw_output_path), exist_ok=True)
                        with open(raw_output_path, "wb") as f:
                            f.write(requests.get(video_url, timeout=120).content)
                        print(f"✅ Kling concluiu em {int(time.time() - inicio)}s")
                        if basename:
                            self.visual_variety.register_generated(
                                kling_prompt, basename, engine="kling"
                            )
                        return raw_output_path
                    print("❌ Kling succeeded mas sem URL de vídeo.")
                    return ""
                if status in ("failed", "cancelled"):
                    err_msg = task.get("message") or task.get("error") or str(task)
                    print(f"❌ Kling {status}: {err_msg}")
                    extra = explain_balance_error(str(err_msg))
                    if extra:
                        print(f"   → {extra}")
                    print("   → Rode: python3 kling_diagnostico.py  (para ver saldo real da API)")
                    return ""
            print(f"❌ Kling timeout após {int(time.time() - inicio)}s (fila cheia — usando fallback estático).")
        except Exception as e:
            print(f"❌ Erro Kling: {e}")
        return ""

    def _extract_poster_frame(self, video_path: str, output_path: str) -> str:
        """Extrai um frame do clipe Kling para thumbnail JPG (local, sem API)."""
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        cmd = [
            "ffmpeg", "-y", "-ss", "00:00:00.5", "-i", video_path,
            "-frames:v", "1", "-q:v", "2", output_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0 and os.path.isfile(output_path):
            return output_path
        return video_path

    def _extract_frames(self, video_path: str):
        for f in os.listdir(self.frames_brutos_dir):
            if f.endswith(".jpg"):
                os.remove(os.path.join(self.frames_brutos_dir, f))
        cmd = [
            "ffmpeg", "-y", "-an", "-i", video_path,
            "-vf", "fps=12",
            "-q:v", "2", os.path.join(self.frames_brutos_dir, "frame_%04d.jpg"),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        count = len([f for f in os.listdir(self.frames_brutos_dir) if f.endswith(".jpg")])
        print(f"🎞️ {count} frames extraídos @12fps (movimento suavizado, áudio Kling descartado).")
        if count == 0:
            print(f"❌ FFmpeg extract erro: {result.stderr[-300:]}")

    def _get_audio_duration(self, audio_path: str) -> float:
        try:
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", audio_path],
                capture_output=True, text=True, check=True,
            )
            return max(float(result.stdout.strip()), 10.0)
        except Exception:
            return 27.0

    def _prepare_looped_frames(self, frames: list[str], duration: float, fps: int = 25) -> int:
        shutil.rmtree(self.frames_loop_dir, ignore_errors=True)
        os.makedirs(self.frames_loop_dir)
        needed = int(duration * fps) + 2
        seed = hash(tuple(frames)) & 0xFFFFFFFF
        sequence = build_natural_frame_sequence(len(frames), needed, seed=seed)
        for i, frame_idx in enumerate(sequence):
            src_name = frames[frame_idx]
            shutil.copy2(
                os.path.join(self.frames_finais_dir, src_name),
                os.path.join(self.frames_loop_dir, f"frame_{i + 1:04d}.jpg"),
            )
        cycles = max(1, needed // max(len(frames) * 2, 1))
        print(f"🔄 Sequência ping-pong: {len(frames)} frames → {needed} (@{fps}fps, ~{cycles} ciclos suaves)")
        return needed

    def _compile_processed_video(self, audio_path: str, output_path: str, keep_frames: bool = False):
        frames = sorted(f for f in os.listdir(self.frames_finais_dir) if f.endswith(".jpg"))
        if not frames:
            print("❌ Sem frames finais.")
            return
        duration = self._get_audio_duration(audio_path)
        total = self._prepare_looped_frames(frames, duration)
        print(f"🎬 Compilando {total} frames ({duration:.1f}s) + narração [ping-pong]...")
        cmd = [
            "ffmpeg", "-y", "-framerate", "25",
            "-i", os.path.join(self.frames_loop_dir, "frame_%04d.jpg"),
            "-i", audio_path,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{duration:.2f}",
            output_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"❌ FFmpeg compile erro: {result.stderr[-400:]}")
            return
        print(f"✅ Vídeo final: {output_path} ({os.path.getsize(output_path) // 1024} KB)")
        if not keep_frames:
            self._cleanup_frame_cache()

    def _cleanup_frame_cache(self):
        for pasta in (self.frames_brutos_dir, self.frames_finais_dir, self.frames_loop_dir):
            if not os.path.isdir(pasta):
                continue
            for arquivo in os.listdir(pasta):
                if arquivo.endswith(".jpg"):
                    os.remove(os.path.join(pasta, arquivo))

    def _extract_domain(self, url: str) -> str:
        domain = url.strip().lower()
        domain = re.sub(r"^https?://", "", domain)
        domain = re.sub(r"^www\.", "", domain)
        return domain.split("/")[0].split("?")[0]

    def _domain_to_spoken_pt(self, url_or_domain: str) -> str:
        domain = self._extract_domain(url_or_domain)
        falado = domain.replace("-", " traço ")
        if "." in falado:
            nome, tld = falado.rsplit(".", 1)
            falado = f"{nome} ponto {tld}"
        return falado

    def _prepare_narration_text_for_tts(self, text: str) -> str:
        """
        Converte endereços web para pronúncia em português na narração.
        Mantém 'Guardian AI' (marca do app) sem alteração — só URLs/domínios.
        """
        dominio = self._extract_domain(self.url_conversao)
        if not dominio:
            return text
        falado = self._domain_to_spoken_pt(dominio)
        dominio_re = re.escape(dominio).replace(r"\-", "[\\-.]")
        padroes = [
            rf"https?://(?:www\.)?{dominio_re}",
            rf"(?:www\.)?{dominio_re}",
        ]
        resultado = text
        for padrao in padroes:
            resultado = re.sub(padrao, falado, resultado, flags=re.IGNORECASE)
        return resultado

    def _trim_narration_for_preset(self, text: str, preset: dict | None) -> str:
        """Corta roteiro longo antes do TTS — sempre em fronteira de frase."""
        preset = preset or {}
        max_chars = preset.get("copy_max_chars")
        if not max_chars or len(text) <= int(max_chars):
            return text
        limite = int(max_chars)
        if len(text) <= limite:
            return text

        candidato = text[:limite]
        sentencas = re.split(r"(?<=[.!?])\s+", candidato)
        if len(sentencas) > 1:
            cortado = " ".join(sentencas[:-1]).strip()
        else:
            cortado = candidato.rsplit(" ", 1)[0].strip()

        cortado = cortado.rstrip(".,; ")
        if cortado and not cortado.endswith("."):
            cortado += "."
        if len(cortado) < 40:
            cortado = text[:limite].rsplit(" ", 1)[0].rstrip(".,; ") + "."
        print(f"✂️ Roteiro encurtado: {len(text)} → {len(cortado)} chars (limite {limite})")
        return cortado

    def _fit_narration_to_preset(self, audio_path: str, base_path: str) -> str:
        """Acelera narração via FFmpeg (local) quando excede o alvo do canal — sem API extra."""
        preset = self.preset_midia or {}
        if not preset.get("auto_fit_narration") or not self._audio_ok(audio_path):
            return audio_path
        target = float(preset.get("target_narration_seconds") or 0)
        if target <= 0:
            return audio_path

        dur = self._get_audio_duration(audio_path)
        if dur <= target + 0.5:
            return audio_path

        factor = min(dur / target, float(preset.get("max_audio_speedup", 1.4)))
        if factor < 1.03:
            return audio_path

        out_path = base_path.replace("_voz.mp3", "_voz_fit.mp3")
        if out_path == base_path:
            out_path = audio_path.replace(".mp3", "_fit.mp3")

        atempo_filters: list[str] = []
        remaining = factor
        while remaining > 1.005:
            step = min(remaining, 1.35)
            atempo_filters.append(f"atempo={step:.4f}")
            remaining /= step
        filter_str = ",".join(atempo_filters)

        cmd = [
            "ffmpeg", "-y", "-i", audio_path,
            "-filter:a", filter_str,
            "-c:a", "libmp3lame", "-b:a", "192k", out_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0 and self._audio_ok(out_path):
            new_dur = self._get_audio_duration(out_path)
            print(
                f"⚡ Narração acelerada {dur:.1f}s → {new_dur:.1f}s "
                f"(atempo total ~{factor:.2f}x | alvo TikTok {target:.0f}s)"
            )
            return out_path
        print(f"⚠️ Ajuste de velocidade falhou — usando narração original: {result.stderr[-120:]}")
        return audio_path

    def _generate_audio(self, text: str, output_path: str | None = None, preset: dict | None = None) -> str:
        path = output_path or os.path.join(self.work_dir, "voz_pura.mp3")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass
        preset = preset or self.preset_midia or {}
        router = getattr(self, "tts_router", None) or HybridTTSRouter.from_env()
        order = " → ".join(router.provider_order(preset))
        print(f"🎙️ Gerando narração híbrida ({len(text)} chars | {order})...")
        outcome = router.synthesize(text, path, preset)
        self.last_tts_provider = outcome.provider
        for error in outcome.errors:
            print(f"⚠️ TTS: {error}")
        if outcome.provider and self._audio_ok(path):
            print(
                f"✅ Narração {outcome.provider}: {os.path.getsize(path) // 1024} KB, "
                f"~{self._get_audio_duration(path):.0f}s"
            )
        return path

    def _mix_background_track(
        self,
        voz_path: str,
        canal: str,
        output_path: str | None = None,
        preset: dict | None = None,
    ) -> str:
        mixed_path = output_path or os.path.join(self.output_dir, "anuncio_audio_final.mp3")
        os.makedirs(os.path.dirname(mixed_path), exist_ok=True)
        if not self._audio_ok(voz_path):
            print("❌ Sem narração válida — mixagem abortada.")
            return voz_path

        preset = preset or self.preset_midia or {}
        trilha_tipo = preset.get("trilha_tipo", "corporativo" if "Meta" in canal else "suspense")
        pasta_alvo = self.dir_corporativo if trilha_tipo == "corporativo" else self.dir_suspense
        trilhas = []
        if os.path.isdir(pasta_alvo):
            trilhas = [f for f in os.listdir(pasta_alvo) if f.lower().endswith(".mp3")]
        if not trilhas:
            print(f"⚠️ Sem trilha em {os.path.basename(pasta_alvo)}/ — usando só narração.")
            destino = output_path or voz_path
            return self._normalize_audio(voz_path, destino)

        trilha_path = os.path.join(pasta_alvo, random.choice(trilhas))
        voice_vol = preset.get("voice_volume", "1.5")
        track_db = preset.get("track_volume_db", "-6dB")
        track_weight = preset.get("track_weight", "0.45")
        print(
            f"🎵 Mix ({trilha_tipo}): narração + {os.path.basename(trilha_path)} "
            f"[voz {voice_vol}x | trilha {track_db}]..."
        )
        cmd = [
            "ffmpeg", "-y", "-i", voz_path, "-stream_loop", "-1", "-i", trilha_path,
            "-filter_complex",
            f"[0:a]volume={voice_vol},highpass=f=80[voz];"
            f"[1:a]volume={track_db}[trilha];"
            f"[voz][trilha]amix=inputs=2:duration=first:dropout_transition=2:weights=1 {track_weight}[a]",
            "-map", "[a]", "-c:a", "libmp3lame", "-b:a", "192k", mixed_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0 and self._audio_ok(mixed_path):
            normalized = self._normalize_audio(mixed_path, mixed_path)
            if normalized and self._audio_ok(normalized):
                print(f"✅ Áudio mixado e normalizado: {normalized}")
                return normalized
        print(f"⚠️ Mix falhou, usando narração pura: {result.stderr[-200:]}")
        return self._normalize_audio(voz_path, output_path or voz_path)

    def _normalize_audio(self, input_path: str, output_path: str) -> str:
        """Normaliza em duas passagens para -16 LUFS, TP -1.5 dB e LRA 11."""
        if not self._audio_ok(input_path):
            return input_path
        temporary_path = output_path
        if os.path.abspath(input_path) == os.path.abspath(output_path):
            temporary_path = f"{output_path}.normalized.tmp.mp3"
        analysis = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-i",
                input_path,
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
        )
        stats = self._parse_loudnorm_stats(analysis.stderr)
        if analysis.returncode != 0 or not stats:
            print(f"⚠️ Análise de loudness falhou: {analysis.stderr[-200:]}")
            return input_path
        loudnorm_filter = (
            "loudnorm=I=-16:TP=-1.5:LRA=11:"
            f"measured_I={stats['input_i']}:"
            f"measured_TP={stats['input_tp']}:"
            f"measured_LRA={stats['input_lra']}:"
            f"measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']}:linear=true:print_format=summary"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            input_path,
            "-af",
            loudnorm_filter,
            "-ar",
            "44100",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            temporary_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0 or not self._audio_ok(temporary_path):
            if temporary_path != output_path and os.path.isfile(temporary_path):
                os.remove(temporary_path)
            print(f"⚠️ Normalização de áudio falhou: {result.stderr[-200:]}")
            return input_path
        if temporary_path != output_path:
            os.replace(temporary_path, output_path)
        return output_path

    @staticmethod
    def _parse_loudnorm_stats(stderr: str) -> dict:
        """Extrai com segurança o JSON emitido pelo filtro loudnorm."""
        match = re.search(r"\{\s*\"input_i\".*?\}", stderr or "", flags=re.DOTALL)
        if not match:
            return {}
        try:
            payload = json.loads(match.group(0))
        except (json.JSONDecodeError, TypeError):
            return {}
        required = (
            "input_i",
            "input_tp",
            "input_lra",
            "input_thresh",
            "target_offset",
        )
        if not all(key in payload for key in required):
            return {}
        return {key: str(payload[key]) for key in required}

    def _generate_gemini_image(
        self,
        prompt: str,
        output_path: str,
        creative_data: dict | None = None,
        basename: str = "",
    ) -> bool:

        full_prompt = f"{self.APPEARANCE_MANDATE} {prompt}"
        retry_suffixes = [
            "",
            " Alternative composition: same gender as described, different face and hair, "
            "different bright organized room layout, clean casual outfit.",
            " Second attempt: new unique face, bright airy middle-income Brazilian home, "
            "well-groomed subject — avoid kitchen cliché and poverty aesthetics.",
        ]

        print(f"🎨 Gerando imagem ({self.model_imagem})...")
        for attempt, suffix in enumerate(retry_suffixes[:3]):
            attempt_prompt = full_prompt + suffix
            if attempt > 0:
                print(f"🔁 Tentativa {attempt + 1} com prompt alternativo (diversidade visual)...")
            if attempt > 0 and self.visual_variety.is_duplicate_prompt(attempt_prompt):
                attempt_prompt += " Unique variation seed " + str(random.randint(1000, 9999))
            try:
                response = self.client.models.generate_content(
                    model=self.model_imagem,
                    contents=attempt_prompt,
                    config=resolve_image_generation_config(self.preset_midia),
                )
                candidates = getattr(response, "candidates", None) or []
                if not candidates or not getattr(candidates[0], "content", None):
                    raise ValueError("Gemini não retornou imagem (resposta vazia ou bloqueada)")
                for part in candidates[0].content.parts:
                    if part.inline_data and part.inline_data.data:
                        with open(output_path, "wb") as f:
                            f.write(part.inline_data.data)
                        is_new = self.visual_variety.register_generated(
                            attempt_prompt, basename, engine="gemini"
                        )
                        if not is_new and attempt < 2:
                            print("[!] Hash de prompt duplicado — nova tentativa...")
                            continue
                        print(f"✅ Imagem: {output_path}")
                        return True
                raise ValueError("Gemini retornou candidato sem dados de imagem")
            except Exception as e:
                print(f"❌ Imagem falhou (tentativa {attempt + 1}): {e}")

        print("❌ Não foi possível gerar imagem após tentativas.")
        return False

    def _compile_still_video(self, image_path: str, audio_path: str, output_video_path: str):
        duration = self._get_audio_duration(audio_path)
        fps = 25
        total_frames = max(int(duration * fps), fps * 3)
        w, h = self.canvas_width, self.canvas_height
        zoom_filter = still_video_zoom_filter(w, h, total_frames, fps)
        print(f"🎬 Vídeo still com movimento orgânico ({w}x{h}, {duration:.1f}s)...")
        cmd = [
            "ffmpeg", "-y", "-loop", "1", "-i", image_path, "-i", audio_path,
            "-map", "0:v:0", "-map", "1:a:0",
            "-vf", zoom_filter,
            "-c:v", "libx264", "-tune", "stillimage", "-c:a", "aac", "-b:a", "192k",
            "-pix_fmt", "yuv420p", "-t", f"{duration:.2f}",
            output_video_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            print(f"✅ Vídeo estático: {output_video_path}")
        else:
            print(f"❌ Vídeo estático falhou: {result.stderr[-300:]}")
