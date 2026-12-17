import re
from functools import lru_cache

PALETTES = {
    "blue": {
        "base": "#071a23",
        "panel": "#0d2834",
        "line": "#2c4e5e",
        "text": "#f4fbfc",
        "muted": "#b7cdd5",
        "accent": "#57d8e6",
        "bright": "#81e7ef",
        "ink": "#052631",
        "wash": "#143646",
        "edge": "#527383",
    },
    "red": {
        "base": "#18090c",
        "panel": "#2a1216",
        "line": "#64343c",
        "text": "#fff5f6",
        "muted": "#ecc4c8",
        "accent": "#ff8b93",
        "bright": "#ffb7bc",
        "ink": "#3a1016",
        "wash": "#4c2228",
        "edge": "#8d4e56",
    },
    "green": {
        "base": "#07140f",
        "panel": "#0e2419",
        "line": "#2d5642",
        "text": "#f3fdf6",
        "muted": "#c4e4d2",
        "accent": "#62e0a4",
        "bright": "#9af0c4",
        "ink": "#062216",
        "wash": "#163828",
        "edge": "#3d7a5c",
    },
    "yellow": {
        "base": "#161208",
        "panel": "#261e0e",
        "line": "#5c4a24",
        "text": "#fffaf0",
        "muted": "#ead9b4",
        "accent": "#f2c14b",
        "bright": "#ffe08a",
        "ink": "#2a2108",
        "wash": "#3d3214",
        "edge": "#8a7030",
    },
}


def _decl(palette, extra=()):
    return ";".join(f"--{name}:{value}" for name, value in (tuple(palette.items()) + tuple(extra)))


@lru_cache(maxsize=1)
def theme_css():
    parts = [f":root{{{_decl(PALETTES['blue'])}}}"]
    for name, palette in PALETTES.items():
        parts.append(f'[data-theme="{name}"]{{{_decl(palette)}}}')
    return "".join(parts)


def paint_dashboard(html, theme):
    theme = theme if theme in PALETTES else "blue"
    root = ":root{color-scheme:dark;" + _decl(PALETTES[theme], (("success", "#a9ef86"),)) + "}"
    html = re.sub(r":root\{color-scheme:dark;[^}]+\}", root, html, count=1)
    return html.replace('<html lang="en">', f'<html lang="en" data-theme="{theme}">', 1)
