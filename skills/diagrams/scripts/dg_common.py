"""Shared pieces for the diagram scripts: text measuring, colours, small SVG helpers."""
import re
from xml.sax.saxutils import escape

FONT = "Helvetica, Arial, sans-serif"
INK, MUTED, LINE, GRID, PAPER = "#191919", "#5B6470", "#4A5260", "#E3E6EA", "#FFFFFF"

# Series and role colours, in fixed order. Never cycled.
PALETTE = ("#257DE0", "#F47230", "#00B894", "#F2A600", "#EE7FAC", "#008A17", "#6A4CE2", "#EC4647")
NAMED = {"blue": "#257DE0", "orange": "#F47230", "teal": "#00B894", "yellow": "#F2A600", "pink": "#EE7FAC",
         "green": "#008A17", "purple": "#6A4CE2", "red": "#EC4647", "grey": "#6B7280", "gray": "#6B7280"}

CSS_COLORS = {"white": "#FFFFFF", "black": "#000000", "red": "#FF0000", "green": "#008000", "blue": "#0000FF",
              "yellow": "#FFFF00", "orange": "#FFA500", "purple": "#800080", "gray": "#808080", "grey": "#808080",
              "silver": "#C0C0C0", "navy": "#000080", "teal": "#008080", "maroon": "#800000", "olive": "#808000",
              "lime": "#00FF00", "aqua": "#00FFFF", "cyan": "#00FFFF", "fuchsia": "#FF00FF", "magenta": "#FF00FF",
              "pink": "#FFC0CB", "brown": "#A52A2A", "gold": "#FFD700", "lightgray": "#D3D3D3", "lightgrey": "#D3D3D3",
              "darkgray": "#A9A9A9", "darkgrey": "#A9A9A9", "dimgray": "#696969", "dimgrey": "#696969",
              "whitesmoke": "#F5F5F5", "gainsboro": "#DCDCDC", "lightblue": "#ADD8E6", "lightgreen": "#90EE90",
              "lightyellow": "#FFFFE0", "steelblue": "#4682B4", "slategray": "#708090", "slategrey": "#708090",
              "darkblue": "#00008B", "darkgreen": "#006400", "darkred": "#8B0000", "tomato": "#FF6347",
              "coral": "#FF7F50", "salmon": "#FA8072", "khaki": "#F0E68C", "ivory": "#FFFFF0", "beige": "#F5F5DC",
              "crimson": "#DC143C", "indigo": "#4B0082", "violet": "#EE82EE", "skyblue": "#87CEEB",
              "royalblue": "#4169E1", "dodgerblue": "#1E90FF", "seagreen": "#2E8B57", "forestgreen": "#228B22"}


def esc(s):
    return escape(str(s), {'"': "&quot;"})


def parse_color(value):
    """'#abc', '#aabbcc', 'rgb(1,2,3)' or a colour name -> (r, g, b); None when it is not a plain colour."""
    if not value:
        return None
    v = value.strip().lower()
    v = CSS_COLORS.get(v, v)
    m = re.fullmatch(r"#([0-9a-f]{3,8})", v)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        if len(h) >= 6:
            return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = re.fullmatch(r"rgba?\(\s*([\d.]+)(%?)[\s,]+([\d.]+)%?[\s,]+([\d.]+)%?(?:[\s,/]+[\d.]+%?)?\s*\)", v)
    if m:
        scale = 2.55 if m.group(2) else 1
        return tuple(min(255, int(float(m.group(i)) * scale)) for i in (1, 3, 4))
    return None


def luminance(rgb):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def tint(hex_color, amount=0.12):
    """Mix a colour into white: amount 0 is white, 1 is the colour."""
    r, g, b = parse_color(hex_color)
    return "#%02X%02X%02X" % tuple(round(255 + (c - 255) * amount) for c in (r, g, b))


def shade(hex_color, amount=0.25):
    r, g, b = parse_color(hex_color)
    return "#%02X%02X%02X" % tuple(round(c * (1 - amount)) for c in (r, g, b))


# Advance widths as a fraction of the font size, close to Helvetica and Arial.
_NARROW, _SLIM, _WIDE = set("ijl.,:;'|!"), set("ftrI/\\()[]{}- \"`*"), set("mwMW@%")


def char_width(ch):
    if ch in _NARROW:
        return 0.27
    if ch in _SLIM:
        return 0.32
    if ch in _WIDE:
        return 0.88
    if ord(ch) > 0x2E7F:
        return 1.0
    if ch.isupper():
        return 0.69
    return 0.56


def text_width(text, size=14, bold=False):
    return sum(char_width(c) for c in text) * size * (1.07 if bold else 1.0)


def wrap(text, limit):
    """Break text into lines of at most `limit` characters at spaces. Explicit breaks are kept."""
    out = []
    for part in re.split(r"\n", text):
        words, line = part.split(), ""
        for w in words:
            if line and len(line) + 1 + len(w) > limit:
                out.append(line)
                line = w
            else:
                line = (line + " " + w).strip()
        out.append(line)
    return [x for x in out if x] or [""]


def text_block(lines, x, y, size=14, anchor="middle", fill=INK, weight=None, line_height=1.25):
    """SVG <text> with its lines centred vertically on y."""
    step = size * line_height
    top = y - step * (len(lines) - 1) / 2 + size * 0.35
    w = f' font-weight="{weight}"' if weight else ""
    if len(lines) == 1:
        return f'<text x="{x:.1f}" y="{top:.1f}" text-anchor="{anchor}" font-size="{size}"{w} fill="{fill}">{esc(lines[0])}</text>'
    spans = "".join(f'<tspan x="{x:.1f}" y="{top + i * step:.1f}">{esc(t)}</tspan>' for i, t in enumerate(lines))
    return f'<text text-anchor="{anchor}" font-size="{size}"{w} fill="{fill}">{spans}</text>'


def document(width, height, body, title="", desc=""):
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" width="{width:.0f}" height="{height:.0f}" '
            f'font-family="{FONT}" role="img">')
    meta = (f"<title>{esc(title)}</title>" if title else "") + (f"<desc>{esc(desc)}</desc>" if desc else "")
    return f'{head}\n{meta}\n<rect width="{width:.0f}" height="{height:.0f}" fill="{PAPER}"/>\n{body}\n</svg>\n'


def arrowhead(x, y, direction, size=9, fill=LINE):
    """A solid triangle with its tip at (x, y), pointing 'down', 'up', 'left' or 'right'."""
    h = size * 0.45
    pts = {"down": ((x, y), (x - h, y - size), (x + h, y - size)),
           "up": ((x, y), (x - h, y + size), (x + h, y + size)),
           "right": ((x, y), (x - size, y - h), (x - size, y + h)),
           "left": ((x, y), (x + size, y - h), (x + size, y + h))}[direction]
    return '<polygon points="' + " ".join(f"{px:.1f},{py:.1f}" for px, py in pts) + f'" fill="{fill}"/>'
