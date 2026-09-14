# -*- coding: utf-8 -*-
"""Модель флаера (А6 по умолчанию): spec, палитра из 6 слотов, контент front/back.

dataclass с to_dict/from_dict — проект сохраняется/загружается JSON-ом с ключом
"format": "flyer" (в визиточных проектах ключа нет => «card», обратно совместимо).
Макет и печать — templates/flyer.py; геометрия наследует механику A6-буклета:
вылет 4 мм, контент-поле 12 мм от реза.

Пример (обезличенный) — samples/sample_flyer.json + сгенерированные фото
samples/flyer_front.jpg / samples/flyer_back.jpg (пусто = фолбэк-фон).
"""
import base64
import json
import os
import re
from dataclasses import dataclass, field, asdict

import config


@dataclass
class FlyerSpec:
    trim_w: float = 105.0    # мм, после обрезки (А6)
    trim_h: float = 148.0
    bleed: float = 4.0       # мм, вылет с каждой стороны

    @property
    def field_w(self):
        return self.trim_w + 2 * self.bleed

    @property
    def field_h(self):
        return self.trim_h + 2 * self.bleed

    @property
    def cx(self):
        return self.field_w / 2


@dataclass
class FlyerPalette:
    bg: str = "#F2F1EF"      # фон/плашки (светлый)
    ink: str = "#2B2B33"     # основной текст
    accent: str = "#6E7B8B"  # вторичный текст, курсивные вставки
    sale: str = "#B72B3A"    # скидка — единственный «громкий» приём
    gold: str = "#C8A24B"    # заголовки на фото
    qr: str = "#101014"      # QR (чёрный по белому — условие сканирования)


@dataclass
class FlyerFront:
    hero: str = "Акция\nмесяца"          # 1–2 строки, золотой Montserrat 800
    sub: list = field(default_factory=list)   # подзаголовок, строки
    sale1: str = ""                      # красная строка 1 в «билете»
    sale2: str = ""                      # красная строка 2
    addr1: str = ""                      # строка под пунктиром (ink)
    addr2: str = ""                      # строка под пунктиром (акцент, курсив)
    lead: str = ""                       # заголовок выгоды (золото)
    bullets: list = field(default_factory=list)  # список выгод
    photo: str = ""                      # data URI JPEG: фон на всё поле


@dataclass
class FlyerBack:
    logo_d: str = ""         # SVG-path логотипа (трассировка из «Исходника»)
    logo_w: int = 0
    logo_h: int = 0
    brand: str = ""          # имя бренда (Playfair)
    price_header: str = ""   # «ПРАЙС-ЛИСТ» (трекинг)
    price_sub: str = ""      # подпись под заголовком прайса
    price_rows: list = field(default_factory=list)  # строки «зона⇥цена»
    phone: str = ""
    qr_ig: str = "stub:instagram"
    qr_tg: str = "stub:telegram"
    note: str = ""           # мелкий дисклеймер у нижней границы реза
    photo: str = ""          # data URI JPEG: фон на всё поле (блюр+затенение)


@dataclass
class Flyer:
    spec: FlyerSpec = field(default_factory=FlyerSpec)
    palette: FlyerPalette = field(default_factory=FlyerPalette)
    front: FlyerFront = field(default_factory=FlyerFront)
    back: FlyerBack = field(default_factory=FlyerBack)
    layout: dict = field(default_factory=dict)  # всегда пусто: автораскладка
    format: str = "flyer"

    def to_dict(self):
        return {"format": "flyer",
                "spec": asdict(self.spec),
                "palette": asdict(self.palette),
                "front": asdict(self.front),
                "back": asdict(self.back)}

    @classmethod
    def from_dict(cls, d):
        def pick(dc, src):
            keys = dc.__dataclass_fields__.keys()
            return {k: v for k, v in (src or {}).items() if k in keys}
        f = cls(spec=FlyerSpec(**pick(FlyerSpec, d.get("spec"))),
                palette=FlyerPalette(**pick(FlyerPalette, d.get("palette"))),
                front=FlyerFront(**pick(FlyerFront, d.get("front"))),
                back=FlyerBack(**pick(FlyerBack, d.get("back"))))
        # рукоправленный JSON: многострочные поля могли прийти строкой
        for obj, keys in ((f.front, ("sub", "bullets")), (f.back, ("price_rows",))):
            for key in keys:
                v = getattr(obj, key)
                if isinstance(v, str):
                    setattr(obj, key, [ln for ln in v.splitlines() if ln.strip()])
        return f

    def save(self, path):
        with open(path, "w", encoding="utf-8") as fp:
            json.dump(self.to_dict(), fp, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path):
        with open(path, "r", encoding="utf-8") as fp:
            return cls.from_dict(json.load(fp))


def detect_format(path):
    """Формат проекта по JSON: 'flyer' | 'card' (ключ "format"; нет => card)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return "flyer" if json.load(f).get("format") == "flyer" else "card"
    except Exception:
        return "card"


def load_sample_flyer():
    """Собирает пример-флаер из samples/ (JSON + эмблема + сгенерированные фото)."""
    with open(config.SAMPLE_FLYER_JSON, encoding="utf-8") as f:
        d = json.load(f)
    if os.path.exists(config.SAMPLE_LOGO_SVG):
        svg = open(config.SAMPLE_LOGO_SVG, encoding="utf-8").read()
        bk = d.setdefault("back", {})
        m = re.search(r'd="([^"]+)"', svg)
        if m:
            bk["logo_d"] = m.group(1)
        v = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg)
        if v:
            bk["logo_w"] = int(v.group(1))
            bk["logo_h"] = int(v.group(2))
    for side, fname in (("front", config.SAMPLE_FLYER_FRONT_JPG),
                        ("back", config.SAMPLE_FLYER_BACK_JPG)):
        if os.path.exists(fname):
            with open(fname, "rb") as fp:
                d.setdefault(side, {})["photo"] = \
                    "data:image/jpeg;base64," + base64.b64encode(fp.read()).decode("ascii")
    return Flyer.from_dict(d)
