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


def test_mixed_japanese_fills_the_line_and_keeps_words_and_punctuation_together():
    pygame.font.init()
    font = ScriptFont("Barlow-Regular.ttf", 20)
    text = "リリースノートが 1.4.0 以降、お使いの言語で読めるようになりました。ヘルプの「新機能」タブでPrBoom+、CouchDoomも読み返せます。"
    for width in range(120, 420, 7):
        lines = App._wrap(text, font, width, None)
        assert "".join(lines).replace(" ", "") == text.replace(" ", "")
        assert all(font.size(line)[0] <= width for line in lines)
        assert not any(line[0] in "、。」" or line[-1] == "「" for line in lines), (width, lines)
        assert any("PrBoom+" in line for line in lines) and any("CouchDoom" in line for line in lines)
    assert App._wrap(text, font, 400, None)[0].startswith("リリースノートが 1.4.0 以降")
    assert len(App._wrap(text, font, 120, 2)) == 2


def test_arabic_measures_the_same_word_by_word():
    pygame.font.init()
    font = ScriptFont("Barlow-Regular.ttf", 21)
    for text in load_catalog("ar").values():
        assert abs(font.size(text)[0] - font._size(text)[0]) <= 2 + text.count(" "), text


def test_korean_words_stay_whole():
    pygame.font.init()
    font = ScriptFont("Barlow-Regular.ttf", 20)
    text = "업데이트 알림에 건너뛴 버전이 표시됩니다."
    assert " ".join(App._wrap(text, font, 150, None)) == text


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
