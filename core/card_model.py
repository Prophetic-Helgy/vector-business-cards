# -*- coding: utf-8 -*-
"""Модель карточки: spec (размеры/шрифты), палитра, контент front/back.

dataclass с to_dict/from_dict — проект сохраняется/загружается в JSON.
Пример-карточка (обезличенный шаблон) собирается из samples/sample_card.json
+ нейтральной векторной эмблемы samples/placeholder_logo.svg.
"""
import json
import os
import re
from dataclasses import dataclass, field, asdict

import config

from core import fonts as _fonts


def _primary_family(fam):
    """Первое имя из CSS font-family-стека ('Playfair Display', Georgia, ...)."""
    fam = fam.strip()
    if fam[:1] in ("'", '"'):
        return fam.split(fam[:1], 2)[1]
    return fam.split(",")[0].strip()


@dataclass
class CardSpec:
    trim_w: float = 90.0     # мм, после обрезки
    trim_h: float = 50.0
    bleed: float = 3.0       # мм, вылет с каждой стороны
    corner_r: float = 3.0    # мм, радиус скругления
    serif: str = "'Playfair Display', Georgia, 'Times New Roman', serif"
    sans: str = "'Montserrat', 'Helvetica Neue', Arial, sans-serif"

    @property
    def field_w(self):
        return self.trim_w + 2 * self.bleed

    @property
    def field_h(self):
        return self.trim_h + 2 * self.bleed

    @property
    def cx(self):
        return self.field_w / 2

    @property
    def serif_family(self):
        return _primary_family(self.serif)

    @property
    def sans_family(self):
        return _primary_family(self.sans)


@dataclass
class Palette:
    bg: str = "#F4EEE6"      # фон (кремовый)
    accent: str = "#B98A6E"  # монограмма, заголовки, подзаголовок/слоган
    name: str = "#6E4A3A"    # имя
    ink: str = "#3A322C"     # основной текст
    qr: str = "#A8704E"      # QR (тёмнее, для надёжного сканирования)


@dataclass
class FrontContent:
    logo_d: str = ""         # SVG-path логотипа (вектор)
    logo_w: int = 200        # ширина viewBox логотипа
    logo_h: int = 200        # высота viewBox
    name: str = "Твоё имя"
    title: str = "Твоя должность"
    slogan: str = "Твой слоган"
    bg_image: str = ""       # data URI PNG: фон-текстура с фото (пусто = сплошной цвет)


@dataclass
class BackContent:
    header: str = "Твой заголовок"
    services_left: list = field(default_factory=list)
    services_right: list = field(default_factory=list)
    role: str = "Твоя роль"
    name: str = "Твоё имя"
    phone: str = "Твой телефон"
    email: str = ""            # пустой по умолчанию: блок на обороте рисуется только при тексте
    address: str = ""          # (как email; авто-заполнение — card_parse, v1.2)
    url: str = ""              # сайт (авто-заполнение — card_parse, v1.2.2)
    qr_ig: str = "stub:instagram"
    qr_tg: str = "stub:telegram"
    bg_image: str = ""       # data URI PNG: фон-текстура с фото (пусто = сплошной цвет)


@dataclass
class Card:
    spec: CardSpec = field(default_factory=CardSpec)
    palette: Palette = field(default_factory=Palette)
    front: FrontContent = field(default_factory=FrontContent)
    back: BackContent = field(default_factory=BackContent)
    layout: dict = field(default_factory=dict)  # {"front": {id: [dx, dy] мм}, "back": {...}}
    style: dict = field(default_factory=dict)   # {block_id: {"size" мм, "font", "bold", "italic"}}

    def to_dict(self):
        return {
            "spec": asdict(self.spec),
            "palette": asdict(self.palette),
            "front": asdict(self.front),
            "back": asdict(self.back),
            "layout": {s: {b: off for b, off in blocks.items()}
                       for s, blocks in (self.layout or {}).items()},
            "style": {b: st for b, st in (self.style or {}).items()},
        }

    @staticmethod
    def _clean_layout(v):
        """Валидация layout из JSON: только front/back, 2 числа; мусор отбрасывается."""
        out = {}
        if not isinstance(v, dict):
            return out
        for side, blocks in v.items():
            if side not in ("front", "back") or not isinstance(blocks, dict):
                continue
            d = {}
            for bid, off in blocks.items():
                if (isinstance(off, (list, tuple)) and len(off) == 2
                        and all(isinstance(n, (int, float)) and not isinstance(n, bool)
                                for n in off)):
                    d[str(bid)] = [float(off[0]), float(off[1])]
            if d:
                out[side] = d
        return out

    @staticmethod
    def _clean_style(v):
        """Валидация style из JSON: только известные текстовые блоки, size 1.0–12.0,
        font — встроенная семья, bold/italic — bool; мусор и старые JSON -> {}."""
        from templates import classic  # лениво: список блоков живёт в шаблоне
        out = {}
        if not isinstance(v, dict):
            return out
        for bid, st in v.items():
            if bid not in classic.STYLE_BLOCKS or not isinstance(st, dict):
                continue
            d = {}
            size = st.get("size")
            if (isinstance(size, (int, float)) and not isinstance(size, bool)
                    and 1.0 <= float(size) <= 12.0):
                d["size"] = float(size)
            if isinstance(st.get("font"), str) and st["font"] in _fonts.FONT_FAMILIES:
                d["font"] = st["font"]
            if isinstance(st.get("bold"), bool):
                d["bold"] = st["bold"]
            if isinstance(st.get("italic"), bool):
                d["italic"] = st["italic"]
            if d:
                out[str(bid)] = d
        return out

    @classmethod
    def from_dict(cls, d):
        def pick(dc, src):
            keys = dc.__dataclass_fields__.keys()
            return {k: v for k, v in (src or {}).items() if k in keys}
        c = cls(
            spec=CardSpec(**pick(CardSpec, d.get("spec"))),
            palette=Palette(**pick(Palette, d.get("palette"))),
            front=FrontContent(**pick(FrontContent, d.get("front"))),
            back=BackContent(**pick(BackContent, d.get("back"))),
            layout=cls._clean_layout(d.get("layout")),
            style=cls._clean_style(d.get("style")),
        )
        # рукоправленный JSON: услуги могли оказаться строкой -> приводим к списку
        for key in ("services_left", "services_right"):
            v = getattr(c.back, key)
            if isinstance(v, str):
                setattr(c.back, key, [ln for ln in v.splitlines() if ln.strip()])
        return c

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path):
        with open(path, "r", encoding="utf-8") as f:
            return cls.from_dict(json.load(f))


def load_sample():
    """Собирает пример-карточку из samples/ (JSON + эмблема из placeholder_logo.svg)."""
    with open(config.SAMPLE_CARD_JSON, encoding="utf-8") as f:
        d = json.load(f)
    if os.path.exists(config.SAMPLE_LOGO_SVG):
        svg = open(config.SAMPLE_LOGO_SVG, encoding="utf-8").read()
        fr = d.setdefault("front", {})
        m = re.search(r'd="([^"]+)"', svg)
        if m:
            fr["logo_d"] = m.group(1)
        v = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg)
        if v:
            fr["logo_w"] = int(v.group(1))
            fr["logo_h"] = int(v.group(2))
    return Card.from_dict(d)


def slugify(name):
    """Короткое имя для папки результата (a-z 0-9 -)."""
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s or "card"
