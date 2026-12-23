"""Bundled font fallbacks and script-aware text layout for the non-Latin locales."""
import pygame

from couch_doom.i18n import load_catalog
from couch_doom.scriptfont import ScriptFont, _visual, is_cjk, needs_complex_shaping
from couch_doom.ui import App


def test_script_font_renders_every_script():
    pygame.font.init()
    font = ScriptFont("Barlow-Regular.ttf", 24)
    samples = {
        "ru": "Привет, мир",
        "uk": "Привіт, світ",
        "el": "Γειά σου",
        "ar": "مرحبا بالعالم",
        "th": "สวัสดีชาวโลก",
        "ja": "こんにちは世界",
        "ko": "안녕하세요 세계",
        "zh": "你好，世界",
        "vi": "Tiếng Việt",
    }
    for code, text in samples.items():
        surface = font.render(text, True, (243, 235, 221))
        assert surface.get_width() > 0 and surface.get_height() > 0, code
        assert font.size(text)[0] > 0, code


def test_arabic_is_reshaped_and_reordered_for_left_to_right_drawing():
    visual = _visual("الإعدادات: 5")
    assert visual != "الإعدادات: 5"
    assert any(0xFE70 <= ord(ch) <= 0xFEFF for ch in visual)
    assert "5" in visual


def test_script_font_mixes_latin_and_fallback_on_one_line():
    pygame.font.init()
    font = ScriptFont("Barlow-Bold.ttf", 24, bold=True)
    mixed = "CouchDoom: 5 игр"
    assert needs_complex_shaping(mixed) is False
    surface = font.render(mixed, True, (255, 255, 255))
    assert surface.get_width() >= font.size(mixed)[0]
    cjk = "設定 CouchDoom"
    assert needs_complex_shaping(cjk)
    assert font.render(cjk, True, (255, 255, 255)).get_width() > 0


def test_cjk_text_wraps_between_characters():
    pygame.font.init()
    font = ScriptFont("Barlow-Regular.ttf", 20)
    text = "这是一个很长的中文句子，用来测试自动换行是否正常工作。"
    assert any(is_cjk(ch) for ch in text)
    lines = App._wrap(text, font, 160, 10)
    assert len(lines) > 1
    assert all(font.size(line)[0] <= 160 for line in lines)


def test_every_script_fits_above_the_shared_baseline():
    """Text is placed by Barlow's ascent, so no fallback's ink may start above the top of the line."""
    pygame.font.init()
    for px, bold in ((33, False), (33, True)):
        font = ScriptFont("Barlow-Bold.ttf" if bold else "Barlow-Regular.ttf", px, bold=bold)
        for code in ("ru", "uk", "bg", "el", "ar", "th", "ja", "ko", "zh_CN", "zh_TW"):
            for text in {word for text in load_catalog(code).values() for word in text.split()}:
                for face, part in font._runs(_visual(text)):
                    ink = face.render(part, True, (255, 255, 255)).get_bounding_rect()
                    assert not ink.height or font.get_ascent() - face.get_ascent() + ink.top >= 0, (code, px, part)


def test_monospace_keeps_its_own_cyrillic():
    pygame.font.init()
    font = ScriptFont("JetBrainsMono-Regular.ttf", 20, mono=True)
    assert font.size("Привет")[0] == font.size("Privet")[0]
