import hashlib
import io
import os

from django.conf import settings
from django.core.cache import cache
from django.http import Http404, HttpResponse
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1200, 630
VERSION = 2  # bump to redraw every image (e.g. after a color change)

# Colors (swap these for the redesign)
BACKGROUND = (13, 18, 20)
GRID = (26, 36, 39)
TEXT = (255, 255, 255)
ACCENT = (47, 181, 170)
MUTED = (170, 180, 204)

# key: (label, headline, accent line, subtitle)
PAGES = {
    "home": (
        "",
        "Lead software for",
        "real estate investors.",
        "Build a list of properties and run the numbers on any deal.",
    ),
    "contact": (
        "Contact",
        "Questions?",
        "Send us a message.",
        "Ask about LeadBase RE and we'll get back to you.",
    ),
    "about": (
        "About",
        "Built by investors",
        "who do this every day.",
        "Find properties worth a look and run the numbers before you make an offer.",
    ),
    "app": (
        "Get the app",
        "LeadBase RE on your phone.",
        "Free to install.",
        "Put it on your home screen on iPhone, Android or your computer.",
    ),
}

FONT_DIR = os.path.join(os.path.dirname(__file__), "share_fonts")


def _font(weight, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, f"Inter-{weight}.otf"), size)


def _display(size):
    return ImageFont.truetype(os.path.join(FONT_DIR, "SchibstedGrotesk-Bold.ttf"), size)


def _wrap_lines(draw, text, font, max_width):
    """Split text into lines that fit max_width pixels."""
    words = text.split()
    lines = []
    line = ""
    for word in words:
        test = f"{line} {word}".strip()
        if draw.textlength(test, font=font) <= max_width or not line:
            line = test
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _logo():
    path = os.path.join(settings.BASE_DIR, "app", "static", "app", "logo.png")
    try:
        logo = Image.open(path).convert("RGBA")
    except OSError:
        return None
    logo.thumbnail((58, 58))
    return logo


def draw(label, headline, accent, subtitle):
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    d = ImageDraw.Draw(image)
    for x in range(0, WIDTH, 60):  # a faint grid, like a map
        d.line([(x, 0), (x, HEIGHT)], fill=GRID, width=1)
    for y in range(0, HEIGHT, 60):
        d.line([(0, y), (WIDTH, y)], fill=GRID, width=1)
    left, top = 80, 70
    logo = _logo()
    brand_font = _display(40)
    if logo:
        image.paste(logo, (left, top - 6), logo)
        x = left + logo.width + 18
    else:
        x = left
    d.text((x, top), "LeadBase ", font=brand_font, fill=TEXT)
    d.text((x + d.textlength("LeadBase ", font=brand_font), top), "RE", font=brand_font, fill=ACCENT)

    y = 190
    if label:
        d.text((left, y), label.upper(), font=_font("Bold", 24), fill=ACCENT)
        y += 48
    max_width = WIDTH - left * 2
    size = 72
    lines = []
    while size >= 44:  # shrink long titles (Learn articles) until they fit in 3 lines
        big = _display(size)
        lines = [(line, TEXT) for line in _wrap_lines(d, headline, big, max_width)] + (
            [(line, ACCENT) for line in _wrap_lines(d, accent, big, max_width)] if accent else []
        )
        if len(lines) <= 3:
            break
        size -= 6
    big = _display(size)
    for text, color in lines[:4]:
        d.text((left, y), text, font=big, fill=color)
        y += int(size * 1.15)
    if subtitle:
        small = _font("Regular", 28)
        y += 18
        for text in _wrap_lines(d, subtitle, small, max_width)[:2]:
            if y > HEIGHT - 60:
                break
            d.text((left, y), text, font=small, fill=MUTED)
            y += 40
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88, optimize=True)
    return out.getvalue()


def _content(key):
    if key in PAGES:
        return PAGES[key]
    return None


def share_image(request, key):
    content = _content(key)
    if content is None:
        raise Http404
    cache_key = f"share:{VERSION}:{key}:" + hashlib.md5(repr(content).encode()).hexdigest()  # new text = new picture
    data = cache.get(cache_key)
    if data is None:
        data = draw(*content)
        cache.set(cache_key, data, 60 * 60 * 24)
    response = HttpResponse(data, content_type="image/jpeg")
    response["Cache-Control"] = "public, max-age=86400"
    return response
