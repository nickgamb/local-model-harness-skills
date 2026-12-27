"""Find the problems a person would see in an SVG diagram, by measuring it instead of drawing it.

Text widths are estimates (within a few percent for Helvetica and Arial), so
findings about text say "about". Everything else is exact geometry.
"""
import math
import re
import xml.etree.ElementTree as ET

from dg_common import contrast, parse_color, text_width

SKIP = {"defs", "marker", "symbol", "clipPath", "mask", "pattern", "linearGradient", "radialGradient", "title",
        "desc", "style", "metadata", "script", "filter"}
INHERITED = ("font-size", "font-weight", "fill", "stroke", "text-anchor", "dominant-baseline", "visibility", "stroke-width")
OWN = INHERITED + ("display", "opacity", "fill-opacity", "stroke-dasharray", "marker-end", "marker-start")
IDENT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
NUMBER = r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def num(value, fs=16.0, default=0.0, whole=None):
    if value is None:
        return default
    m = re.match(rf"\s*({NUMBER})\s*(px|pt|em|rem|%)?", str(value))
    if not m:
        return default
    x, unit = float(m.group(1)), m.group(2)
    if unit == "em":
        return x * fs
    if unit == "rem":
        return x * 16
    if unit == "pt":
        return x * 4 / 3
    if unit == "%":
        return x / 100 * whole if whole is not None else default
    return x


def mul(m, n):
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + c * b2, b * a2 + d * b2, a * c2 + c * d2, b * c2 + d * d2, a * e2 + c * f2 + e, b * e2 + d * f2 + f)


def transform(text):
    m = IDENT
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        v = [float(x) for x in re.findall(NUMBER, args)]
        if name == "translate" and v:
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale" and v:
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate" and v:
            r = math.radians(v[0])
            t = (math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0, 0)
            if len(v) == 3:
                t = mul(mul((1, 0, 0, 1, v[1], v[2]), t), (1, 0, 0, 1, -v[1], -v[2]))
        elif name == "matrix" and len(v) == 6:
            t = tuple(v)
        else:
            continue
        m = mul(m, t)
    return m


def at(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def bounds(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def arc_points(x1, y1, rx, ry, phi, large, sweep, x2, y2, n=14):
    if rx == 0 or ry == 0 or (x1 == x2 and y1 == y2):
        return [(x2, y2)]
    phi = math.radians(phi)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    rx, ry = abs(rx), abs(ry)
    lam = x1p ** 2 / rx ** 2 + y1p ** 2 / ry ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    co = math.sqrt(max(0.0, rx ** 2 * ry ** 2 - den) / den) if den else 0.0
    if bool(large) == bool(sweep):
        co = -co
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx, cy = cp * cxp - sp * cyp + (x1 + x2) / 2, sp * cxp + cp * cyp + (y1 + y2) / 2
    ux, uy, vx, vy = (x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry
    t1 = math.atan2(uy, ux)
    dt = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    out = []
    for k in range(1, n + 1):
        t = t1 + dt * k / n
        out.append((cp * rx * math.cos(t) - sp * ry * math.sin(t) + cx, sp * rx * math.cos(t) + cp * ry * math.sin(t) + cy))
    return out


def flatten_path(d):
    """Path data -> [(points, closed)], curves replaced by short straight pieces."""
    toks = re.findall(rf"[MmLlHhVvCcSsQqTtAaZz]|{NUMBER}", d or "")
    subs, pts, i, cmd, prev = [], [], 0, None, ""
    x = y = sx = sy = 0.0
    ctrl = None

    def take(n):
        nonlocal i
        vals = [float(t) for t in toks[i:i + n]]
        if len(vals) < n:
            raise IndexError
        i += n
        return vals

    try:
        while i < len(toks):
            if toks[i].isalpha():
                cmd = toks[i]
                i += 1
                if cmd in "Zz":
                    if len(pts) > 1:
                        subs.append((pts + [(sx, sy)], True))
                    pts, x, y, prev = [], sx, sy, "Z"
                    continue
            if cmd is None:
                i += 1
                continue
            rel, c = cmd.islower(), cmd.upper()
            ox, oy = (x, y) if rel else (0.0, 0.0)
            if c == "M":
                a = take(2)
                if len(pts) > 1:
                    subs.append((pts, False))
                x, y = ox + a[0], oy + a[1]
                sx, sy, pts = x, y, [(x, y)]
                cmd = "l" if rel else "L"
                prev = "M"
                continue
            if not pts:
                pts = [(x, y)]
            if c == "L":
                a = take(2)
                x, y = ox + a[0], oy + a[1]
                pts.append((x, y))
            elif c == "H":
                x = ox + take(1)[0]
                pts.append((x, y))
            elif c == "V":
                y = oy + take(1)[0]
                pts.append((x, y))
            elif c in "CS":
                if c == "C":
                    a = take(6)
                    p1 = (ox + a[0], oy + a[1])
                    p2, p3 = (ox + a[2], oy + a[3]), (ox + a[4], oy + a[5])
                else:
                    a = take(4)
                    p1 = (2 * x - ctrl[0], 2 * y - ctrl[1]) if prev in "CS" and ctrl else (x, y)
                    p2, p3 = (ox + a[0], oy + a[1]), (ox + a[2], oy + a[3])
                for k in range(1, 11):
                    t = k / 10
                    u = 1 - t
                    pts.append((u ** 3 * x + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                                u ** 3 * y + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
                ctrl, (x, y) = p2, p3
            elif c in "QT":
                if c == "Q":
                    a = take(4)
                    p1, p2 = (ox + a[0], oy + a[1]), (ox + a[2], oy + a[3])
                else:
                    a = take(2)
                    p1 = (2 * x - ctrl[0], 2 * y - ctrl[1]) if prev in "QT" and ctrl else (x, y)
                    p2 = (ox + a[0], oy + a[1])
                for k in range(1, 9):
                    t = k / 8
                    u = 1 - t
                    pts.append((u * u * x + 2 * u * t * p1[0] + t * t * p2[0], u * u * y + 2 * u * t * p1[1] + t * t * p2[1]))
                ctrl, (x, y) = p1, p2
            elif c == "A":
                a = take(7)
                ex, ey = ox + a[5], oy + a[6]
                pts += arc_points(x, y, a[0], a[1], a[2], a[3], a[4], ex, ey)
                x, y = ex, ey
            else:
                i += 1
            prev = c
    except (IndexError, ValueError):
        pass
    if len(pts) > 1:
        subs.append((pts, False))
    return subs


def css_rules(text):
    rules = []
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", text or "", flags=re.S)):
        decl = {}
        for d in body.split(";"):
            k, _, v = d.partition(":")
            if v.strip():
                decl[k.strip().lower()] = v.strip()
        for s in sel.split(","):
            last = s.strip().split()[-1] if s.strip() else ""
            m = re.fullmatch(r"([a-zA-Z]*)((?:\.[\w-]+)*)(#[\w-]+)?", last)
            if m and last:
                rules.append((m.group(1), [c for c in m.group(2).split(".") if c], (m.group(3) or "")[1:], decl))
    return rules


def style_of(el, inherited, rules):
    st = {k: inherited[k] for k in INHERITED if k in inherited}
    own = {k: el.get(k) for k in OWN if el.get(k) is not None}
    tag, classes, eid = local(el.tag), (el.get("class") or "").split(), el.get("id") or ""
    for rtag, rcls, rid, decl in rules:
        if (not rtag or rtag == tag) and all(c in classes for c in rcls) and (not rid or rid == eid):
            own.update(decl)
    for d in (el.get("style") or "").split(";"):
        k, _, v = d.partition(":")
        if v.strip():
            own[k.strip().lower()] = v.strip()
    parent_fs = inherited.get("_fs", 16.0)
    st.update(own)
    st["_fs"] = num(own.get("font-size"), parent_fs, parent_fs, parent_fs) if "font-size" in own else parent_fs
    return st


def shown(st, key):
    v = (st.get(key) or ("black" if key == "fill" else "none")).strip().lower()
    if v in ("none", "transparent"):
        return False
    if key == "stroke" and num(st.get("stroke-width"), default=1.0) == 0:
        return False
    return num(st.get(key + "-opacity"), default=1.0) > 0.05 and num(st.get("opacity"), default=1.0) > 0.05


def text_lines(el, st, rules):
    """[(x, y, string, font size, bold, anchor, baseline)] for a <text> element."""
    fs = st["_fs"]
    x, y = num((el.get("x") or "0").replace(",", " ").split()[0], fs), num((el.get("y") or "0").replace(",", " ").split()[0], fs)
    x += num(el.get("dx"), fs)
    y += num(el.get("dy"), fs)
    lines, cur = [], [x, y, "", st]

    def flush():
        s = re.sub(r"\s+", " ", cur[2]).strip()
        if s:
            c = cur[3]
            lines.append((cur[0], cur[1], s, c["_fs"], str(c.get("font-weight", "")).lower() in ("bold", "600", "700", "800", "900"),
                          c.get("text-anchor", "start"), c.get("dominant-baseline", "")))

    cur[2] += el.text or ""
    for ch in el:
        if local(ch.tag) == "tspan":
            cst = style_of(ch, st, rules)
            if ch.get("x") is not None or ch.get("y") is not None:
                flush()
                nx = num(ch.get("x").replace(",", " ").split()[0], fs) if ch.get("x") else cur[0]
                ny = num(ch.get("y").replace(",", " ").split()[0], fs) if ch.get("y") else cur[1]
                cur = [nx + num(ch.get("dx"), cst["_fs"]), ny + num(ch.get("dy"), cst["_fs"]), "", cst]
            else:
                cur[1] += num(ch.get("dy"), cst["_fs"])
                if cst["_fs"] > cur[3]["_fs"]:
                    cur[3] = cst
            cur[2] += "".join(ch.itertext())
        cur[2] += ch.tail or ""
    flush()
    return lines


def scene(root):
    """Walk the drawing. Returns (items, facts)."""
    rules = []
    for s in root.iter():
        if local(s.tag) == "style":
            rules += css_rules(s.text or "")
    vb = [float(v) for v in re.findall(NUMBER, root.get("viewBox") or "")]
    if len(vb) != 4:
        w, h = num(root.get("width"), default=0), num(root.get("height"), default=0)
        vb = [0, 0, w, h] if w and h else None
    items, seq, facts = [], [0], {"use": 0, "foreign": 0, "external": [], "markers": False}
    vw, vh = (vb[2], vb[3]) if vb else (None, None)

    def add(kind, tag, pts, st, el, **extra):
        seq[0] += 1
        item = {"kind": kind, "tag": tag, "box": bounds(pts), "pts": pts, "seq": seq[0], "id": el.get("id") or "",
                "fill": st.get("fill", "black" if kind != "line" else "none"), "stroke": st.get("stroke", "none"),
                "filled": shown(st, "fill"), "stroked": shown(st, "stroke"),
                "opaque": shown(st, "fill") and num(st.get("opacity"), default=1.0) > 0.85 and num(st.get("fill-opacity"), default=1.0) > 0.85,
                "dashed": (st.get("stroke-dasharray") or "none").lower() not in ("none", "0", ""),
                "sw": num(st.get("stroke-width"), default=1.0),
                "m_end": st.get("marker-end") if el.get("marker-end") or "marker-end" in (el.get("style") or "") or st.get("marker-end") else None,
                "m_start": st.get("marker-start")}
        item.update(extra)
        items.append(item)

    def walk(el, m, inh):
        tag = local(el.tag)
        if not tag or tag in SKIP:
            return
        st = style_of(el, inh, rules)
        if (st.get("display") or "").lower() == "none" or (st.get("visibility") or "").lower() == "hidden":
            return
        fs = st["_fs"]
        m = mul(m, transform(el.get("transform")))
        href = el.get("href") or el.get("{http://www.w3.org/1999/xlink}href") or ""
        if tag in ("g", "a", "switch", "svg"):
            if tag == "svg" and el is not root:
                m = mul(m, (1, 0, 0, 1, num(el.get("x")), num(el.get("y"))))
                ivb = [float(v) for v in re.findall(NUMBER, el.get("viewBox") or "")]
                if len(ivb) == 4 and ivb[2] and ivb[3] and el.get("width") and el.get("height"):
                    s = min(num(el.get("width"), whole=vw) / ivb[2], num(el.get("height"), whole=vh) / ivb[3])
                    m = mul(m, (s, 0, 0, s, -ivb[0] * s, -ivb[1] * s))
            for ch in el:
                walk(ch, m, st)
        elif tag == "rect":
            x, y = num(el.get("x"), fs, whole=vw), num(el.get("y"), fs, whole=vh)
            w, h = num(el.get("width"), fs, whole=vw), num(el.get("height"), fs, whole=vh)
            if w > 0 and h > 0:
                add("shape", "rect", [at(m, x, y), at(m, x + w, y), at(m, x + w, y + h), at(m, x, y + h)], st, el)
        elif tag in ("circle", "ellipse"):
            cx, cy = num(el.get("cx"), fs, whole=vw), num(el.get("cy"), fs, whole=vh)
            rx = num(el.get("r") if tag == "circle" else el.get("rx"), fs)
            ry = num(el.get("r") if tag == "circle" else el.get("ry"), fs)
            if rx > 0 and ry > 0:
                add("shape", "ellipse", [at(m, cx - rx, cy - ry), at(m, cx + rx, cy - ry), at(m, cx + rx, cy + ry), at(m, cx - rx, cy + ry)], st, el)
        elif tag in ("polygon", "polyline"):
            v = [float(t) for t in re.findall(NUMBER, el.get("points") or "")]
            pts = [at(m, v[k], v[k + 1]) for k in range(0, len(v) - 1, 2)]
            if len(pts) > 1:
                closed = tag == "polygon" or (shown(st, "fill") and len(pts) > 2)
                add("shape" if closed else "line", tag, pts, st, el, raw=pts)
        elif tag == "line":
            pts = [at(m, num(el.get("x1"), fs), num(el.get("y1"), fs)), at(m, num(el.get("x2"), fs), num(el.get("y2"), fs))]
            add("line", "line", pts, st, el)
        elif tag == "path":
            for sub, closed in flatten_path(el.get("d")):
                pts = [at(m, px, py) for px, py in sub]
                as_shape = closed or (shown(st, "fill") and len(pts) > 3)
                add("shape" if as_shape else "line", "path", pts, st, el)
        elif tag == "text":
            scale = math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0
            pts, words, size = [], [], 0
            for lx, ly, s, lfs, bold, anchor, base in text_lines(el, st, rules):
                w = text_width(s, lfs, bold)
                x0 = lx - (w / 2 if anchor == "middle" else w if anchor == "end" else 0)
                if base in ("middle", "central"):
                    top, bot = ly - 0.55 * lfs, ly + 0.45 * lfs
                elif base in ("hanging", "text-before-edge", "text-top"):
                    top, bot = ly, ly + lfs
                else:
                    top, bot = ly - 0.78 * lfs, ly + 0.22 * lfs
                pts += [at(m, x0, top), at(m, x0 + w, top), at(m, x0 + w, bot), at(m, x0, bot)]
                words.append(s)
                size = max(size, lfs * scale)
            if pts:
                add("text", "text", pts, st, el, text=" / ".join(words), fs=size, nlines=len(words))
        elif tag in ("image", "use", "foreignObject"):
            if tag == "use":
                facts["use"] += 1
            if tag == "foreignObject":
                facts["foreign"] += 1
            if tag == "image" and re.match(r"(?i)https?:|//", href):
                facts["external"].append(href[:60])
            x, y, w, h = num(el.get("x"), fs), num(el.get("y"), fs), num(el.get("width"), fs, whole=vw), num(el.get("height"), fs, whole=vh)
            if w > 0 and h > 0 and tag != "use":
                add("image", tag, [at(m, x, y), at(m, x + w, y), at(m, x + w, y + h), at(m, x, y + h)], st, el)

    walk(root, IDENT, {"_fs": num(root.get("font-size"), default=16.0)})
    return items, vb, facts


# ------------------------------------------------------------- geometry

def area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def inside(b, p, pad=0.0):
    return b[0] - pad <= p[0] <= b[2] + pad and b[1] - pad <= p[1] <= b[3] + pad


def centre(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def overlap(a, b):
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def grow(b, d):
    return (b[0] - d, b[1] - d, b[2] + d, b[3] + d)


def segment_hits(p, q, b):
    """Does the segment p-q pass through the rectangle b? (Liang-Barsky)"""
    if b[2] <= b[0] or b[3] <= b[1]:
        return False
    dx, dy, t0, t1 = q[0] - p[0], q[1] - p[1], 0.0, 1.0
    for d, lo, hi, s in ((dx, b[0], b[2], p[0]), (dy, b[1], b[3], p[1])):
        if abs(d) < 1e-9:
            if s < lo or s > hi:
                return False
        else:
            a, c = (lo - s) / d, (hi - s) / d
            if a > c:
                a, c = c, a
            t0, t1 = max(t0, a), min(t1, c)
            if t0 > t1:
                return False
    return True


def line_hits(pts, b):
    return any(segment_hits(pts[k], pts[k + 1], b) for k in range(len(pts) - 1))


def edge_distance(b, p):
    """Distance from a point to the outline of a rectangle (0 on the outline)."""
    dx = max(b[0] - p[0], 0, p[0] - b[2])
    dy = max(b[1] - p[1], 0, p[1] - b[3])
    if dx or dy:
        return math.hypot(dx, dy)
    return min(p[0] - b[0], b[2] - p[0], p[1] - b[1], b[3] - p[1])


def point_to_line(pts, p):
    best = 1e9
    for k in range(len(pts) - 1):
        (ax, ay), (bx, by) = pts[k], pts[k + 1]
        dx, dy = bx - ax, by - ay
        t = 0 if not (dx or dy) else max(0, min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy))
    return best


def is_diamond(it):
    raw = it.get("raw")
    if it["tag"] != "polygon" or not raw or len(raw) != 4:
        return False
    b = it["box"]
    cx, cy = centre(b)
    tol = max(3.0, 0.08 * max(b[2] - b[0], b[3] - b[1]))
    return all(abs(p[0] - cx) < tol or abs(p[1] - cy) < tol for p in raw)


def quote(s, n=44):
    s = s if len(s) <= n else s[:n - 1].rstrip() + "…"
    return f'"{s}"'


# ----------------------------------------------------------------- check

def check(path):
    """Returns (headline, [(level, message)]). Levels: ERROR, WARN, NOTE."""
    out = []
    raw = open(path, encoding="utf-8", errors="replace").read()
    try:
        root = ET.fromstring(raw.encode("utf-8"))
    except ET.ParseError as e:
        line, col = e.position
        text = raw.split("\n")[line - 1][max(0, col - 40):col + 40] if line - 1 < len(raw.split("\n")) else ""
        hint = " An & in text must be written &amp; and < must be written &lt;." if "&" in text or "<" in text else ""
        return "not valid XML", [("ERROR", f"the file is not well-formed XML, so nothing will display it: {e.msg} at line {line}, column {col}: …{text.strip()}….{hint}")]
    if local(root.tag) != "svg":
        return "not an SVG", [("ERROR", f"the top element is <{local(root.tag)}>, not <svg>")]
    if not root.tag.startswith("{http://www.w3.org/2000/svg}"):
        out.append(("ERROR", 'the <svg> element has no xmlns="http://www.w3.org/2000/svg", so it will not open as a picture on its own. Add it.'))
    items, vb, facts = scene(root)
    if not root.get("viewBox"):
        out.append(("WARN" if vb else "ERROR", "there is no viewBox, so the picture cannot scale to fit where it is shown. Add viewBox=\"0 0 WIDTH HEIGHT\"."))
    if not vb:
        boxes = [i["box"] for i in items]
        vb = [0, 0, max(b[2] for b in boxes), max(b[3] for b in boxes)] if boxes else [0, 0, 100, 100]
    view = (vb[0], vb[1], vb[0] + vb[2], vb[1] + vb[3])

    # ids that are used but not defined
    ids = {e.get("id") for e in root.iter() if e.get("id")}
    used = set(re.findall(r"url\(\s*['\"]?#([^)'\"]+)", raw)) | set(re.findall(r'href="#([^"]+)"', raw))
    for missing in sorted(used - ids):
        out.append(("ERROR", f'"#{missing}" is used but nothing has id="{missing}". If it is an arrowhead marker, the arrowheads will not be drawn.'))
    markers = {}
    for e in root.iter():
        if local(e.tag) == "marker" and e.get("id"):
            mvb = [float(v) for v in re.findall(NUMBER, e.get("viewBox") or "")]
            mw = num(e.get("markerWidth"), default=3.0)
            span = mvb[2] if len(mvb) == 4 and mvb[2] else mw
            markers[e.get("id")] = (max(0.0, span - num(e.get("refX"))) * (mw / span if span else 1), e.get("markerUnits") != "userSpaceOnUse")
            facts["markers"] = True

    shapes = [i for i in items if i["kind"] == "shape" and (i["filled"] or i["stroked"])]
    texts = [i for i in items if i["kind"] == "text"]
    lines = [i for i in items if i["kind"] == "line" and i["stroked"]]
    background, paper = None, (255, 255, 255)
    for s in shapes:
        if area(overlap(s["box"], view)) >= 0.9 * area(view) and s["filled"]:
            background = s
            paper = parse_color(s["fill"]) or paper
            break
    nodes = []
    for s in shapes:
        w, h = s["box"][2] - s["box"][0], s["box"][3] - s["box"][1]
        if s is background:
            s["role"] = "background"
        elif w < 22 or h < 12:
            s["role"] = "small"
        elif s["tag"] == "rect" and not s["stroked"] and s["opaque"] and parse_color(s["fill"]) == paper and area(s["box"]) < 0.15 * area(view):
            s["role"] = "patch"
        else:
            s["role"] = "box"
            nodes.append(s)
    for s in nodes:
        s["holds"] = [o for o in nodes if o is not s and inside(s["box"], centre(o["box"])) and area(o["box"]) * 1.3 < area(s["box"])]
        s["labels"] = []
    for t in texts:
        c = centre(t["box"])
        homes = sorted((s for s in nodes if inside(s["box"], c)), key=lambda s: area(s["box"]))
        own_patch = any(s.get("role") == "patch" and s["seq"] < t["seq"] and inside(s["box"], c) for s in shapes)
        t["home"] = homes[0] if homes and not own_patch else None   # a label with its own background belongs to no box
        if t["home"] is not None:
            t["home"]["labels"].append(t)

    def name(s):
        if s.get("labels"):
            return "the box " + quote(sorted(s["labels"], key=lambda t: t["box"][1])[0]["text"], 32)
        b = s["box"]
        return (f'the {s["tag"]} id="{s["id"]}"' if s["id"] else f'the {s["tag"]} at ({b[0]:.0f}, {b[1]:.0f}), {b[2] - b[0]:.0f} x {b[3] - b[1]:.0f}')

    # 1. cut off by the edge of the picture
    for i in texts + nodes:
        b = i["box"]
        over = {"left": view[0] - b[0], "top": view[1] - b[1], "right": b[2] - view[2], "bottom": b[3] - view[3]}
        side, amount = max(over.items(), key=lambda kv: kv[1])
        if amount > 1.5:
            what = "the text " + quote(i["text"]) if i["kind"] == "text" else name(i)
            fix = (f"Make the viewBox at least {b[2] - vb[0] + 16:.0f} wide" if side == "right" else
                   f"Make the viewBox at least {b[3] - vb[1] + 16:.0f} high" if side == "bottom" else "Move it inside, or start the viewBox further out")
            out.append(("ERROR", f"{what} is cut off at the {side} edge of the picture by about {amount:.0f} px. {fix}."))

    # 2. text that does not fit its box
    for t in texts:
        s = t["home"]
        if s is None:
            continue
        tb, sb = t["box"], s["box"]
        tw, sw = tb[2] - tb[0], sb[2] - sb[0]
        room = sw * 0.62 if is_diamond(s) else sw * 0.84 if s["tag"] == "ellipse" else sw - 8
        cx = centre(sb)[0]
        if is_diamond(s) or s["tag"] == "ellipse":
            over = max(tb[2] - (cx + room / 2), (cx - room / 2) - tb[0])
        else:
            over = max(tb[2] - (sb[2] - 4), (sb[0] + 4) - tb[0])
        if over > max(2.5, 0.03 * tw):
            shape = "diamond" if is_diamond(s) else "ellipse" if s["tag"] == "ellipse" else "box"
            need = tw / (0.62 if shape == "diamond" else 0.84 if shape == "ellipse" else 1) + (0 if shape != "box" else 24)
            out.append(("WARN", f'the text {quote(t["text"])} is about {over:.0f} px too wide for its {shape} ({sw:.0f} wide; the text needs about {tw:.0f}). '
                                f"Make the {shape} about {need:.0f} wide, shorten the text, or split it over two lines."))
        elif tb[1] < sb[1] - 1 or tb[3] > sb[3] + 1:
            out.append(("WARN", f'the text {quote(t["text"])} sticks out of the {"top" if tb[1] < sb[1] - 1 else "bottom"} of its box. Make the box taller or move the text.'))

    # 3. text on top of text
    for a in range(len(texts)):
        for b in range(a + 1, len(texts)):
            ov = overlap(texts[a]["box"], texts[b]["box"])
            if ov[2] - ov[0] > 3 and ov[3] - ov[1] > 3 and area(ov) > 0.2 * min(area(texts[a]["box"]), area(texts[b]["box"])):
                out.append(("WARN", f'the texts {quote(texts[a]["text"], 30)} and {quote(texts[b]["text"], 30)} overlap. Move one of them.'))

    # 4. labelled boxes on top of each other
    labelled = [s for s in nodes if s["labels"]]
    for a in range(len(labelled)):
        for b in range(a + 1, len(labelled)):
            p, q = labelled[a], labelled[b]
            if p in q["holds"] or q in p["holds"]:
                continue
            ov = overlap(p["box"], q["box"])
            if ov[2] - ov[0] > 2 and ov[3] - ov[1] > 2 and area(ov) > 0.08 * min(area(p["box"]), area(q["box"])):
                if area(ov) > 0.9 * min(area(p["box"]), area(q["box"])):
                    continue
                out.append(("WARN", f"{name(p)} and {name(q)} overlap. Move them apart."))

    # 5. lines
    def covered(t, ln):
        c = centre(t["box"])
        return any(s["opaque"] and ln["seq"] < s["seq"] < t["seq"] and inside(s["box"], c) for s in shapes if s is not background)

    struck = set()
    for ln in lines:
        pts = ln["pts"]
        length = sum(math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]) for k in range(len(pts) - 1))
        if length < 12:
            continue
        for t in texts:
            tb = t["box"]
            core = (tb[0] + 2, tb[1] + (tb[3] - tb[1]) * 0.22, tb[2] - 2, tb[3] - (tb[3] - tb[1]) * 0.22)
            if id(t) not in struck and line_hits(pts, core) and not covered(t, ln):
                struck.add(id(t))
                out.append(("WARN", f'a line runs through the text {quote(t["text"])}. Move the text off the line, or put a filled rect in the background colour behind the text.'))
        for s in nodes:
            if s["holds"] or (inside(s["box"], pts[0]) and inside(s["box"], pts[-1])):
                continue
            if inside(grow(s["box"], 6), pts[0]) or inside(grow(s["box"], 6), pts[-1]):
                continue
            if (ln["seq"] > s["seq"] or not s["opaque"]) and line_hits(pts, grow(s["box"], -4)):
                out.append(("WARN", f"a line from ({pts[0][0]:.0f}, {pts[0][1]:.0f}) to ({pts[-1][0]:.0f}, {pts[-1][1]:.0f}) is drawn across {name(s)}, which it does not connect to. Route it around."))
        for end, key in ((pts[-1], "m_end"), (pts[0], "m_start")):
            ref = re.search(r"#([^)'\"]+)", ln.get(key) or "")
            if not ref:
                continue
            ext, by_width = markers.get(ref.group(1), (0.0, True))
            ext *= ln["sw"] if by_width else 1
            other = pts[-2] if key == "m_end" else pts[1]
            d = math.hypot(end[0] - other[0], end[1] - other[1]) or 1.0
            tip = (end[0] + (end[0] - other[0]) / d * ext, end[1] + (end[1] - other[1]) / d * ext)
            best, near = 1e9, None
            for s in nodes + [x for x in shapes if x.get("role") == "small" and min(x["box"][2] - x["box"][0], x["box"][3] - x["box"][1]) >= 8]:
                dist = edge_distance(s["box"], tip)
                if inside(s["box"], tip) and s.get("holds"):
                    continue
                if dist < best:
                    best, near = dist, s
            for o in lines:
                if o is not ln and len(o["pts"]) > 1:
                    dist = point_to_line(o["pts"], tip)
                    if dist < best:
                        best, near = dist, None
            if near is not None and inside(near["box"], tip) and best > 9:
                out.append(("WARN", f"an arrowhead at ({tip[0]:.0f}, {tip[1]:.0f}) lands {best:.0f} px inside {name(near)}. End the arrow on the edge of the box."))
            elif best > 5 and best < 1e8:
                where = f"; the nearest is {name(near)}, {best:.0f} px away" if near is not None else ""
                out.append(("WARN", f"an arrow ends in empty space at ({tip[0]:.0f}, {tip[1]:.0f}){where}. Make it end exactly on the edge of the thing it points to."))

    def crosses(p, q, r, s):
        def side(a, b, c):
            return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return side(p, q, r) * side(p, q, s) < 0 and side(r, s, p) * side(r, s, q) < 0

    solid_lines = [ln for ln in lines if not ln["dashed"] and len(ln["pts"]) > 1]
    knots = 0
    for a in range(len(solid_lines)):
        for b in range(a + 1, len(solid_lines)):
            pa, pb = solid_lines[a]["pts"], solid_lines[b]["pts"]
            ba, bb = solid_lines[a]["box"], solid_lines[b]["box"]
            if ba[2] < bb[0] or bb[2] < ba[0] or ba[3] < bb[1] or bb[3] < ba[1]:
                continue
            ends = (pa[0], pa[-1], pb[0], pb[-1])
            hit = False
            for i in range(len(pa) - 1):
                for j in range(len(pb) - 1):
                    if crosses(pa[i], pa[i + 1], pb[j], pb[j + 1]):
                        hit = True
            if hit and min(math.hypot(u[0] - v[0], u[1] - v[1]) for u in ends[:2] for v in ends[2:]) > 10:
                knots += 1
    if knots >= 4:
        out.append(("NOTE", f"lines cross each other in {knots} places. If the picture looks tangled, reorder the boxes so connected ones sit next to each other, "
                            "or write the diagram as a flowchart and let `draw` place it."))

    # 6. readability
    shown_scale = min(1.0, 900.0 / vb[2]) if vb[2] else 1.0
    tiny = [t for t in texts if t["fs"] * shown_scale < 9.9]
    if tiny:
        want = math.ceil(11 / shown_scale)
        out.append(("WARN", f"{len(tiny)} text{'s' if len(tiny) > 1 else ''} will be smaller than 10 px when the picture is shown 900 px wide "
                            f"({', '.join(quote(t['text'], 22) for t in tiny[:4])}{'…' if len(tiny) > 4 else ''}). Use font-size {want} or more, or make the picture less wide."))
    faint, weak = [], []
    for t in texts:
        fg = parse_color(t["fill"]) if (t["fill"] or "").lower() != "currentcolor" else (0, 0, 0)
        c = centre(t["box"])
        under = [s for s in shapes if s["opaque"] and s["seq"] < t["seq"] and inside(s["box"], c) and parse_color(s["fill"])]
        bg = parse_color(under[-1]["fill"]) if under else paper
        if fg and bg:
            ratio = contrast(fg, bg)
            if ratio < 3:
                faint.append((t, ratio))
            elif ratio < 4.5 and t["fs"] < 18:
                weak.append((t, ratio))
    for t, ratio in faint[:8]:
        out.append(("WARN", f'the text {quote(t["text"], 30)} is hard to read: {t["fill"]} on its background has contrast {ratio:.1f} to 1. Use a darker (or on a dark box, lighter) text colour; aim for 4.5 or more.'))
    if weak:
        out.append(("NOTE", f"{len(weak)} text{'s have' if len(weak) > 1 else ' has'} only moderate contrast, between 3 and 4.5 to 1 "
                            f"({', '.join(quote(t['text'], 22) for t, _ in weak[:4])}{'…' if len(weak) > 4 else ''})."))

    # 7. things that work in a browser but not everywhere
    if facts["foreign"]:
        out.append(("WARN", "the file uses <foreignObject> (HTML inside the SVG). Many viewers, and Word and PowerPoint, show nothing there. Use <text> instead."))
    if facts["external"]:
        out.append(("WARN", f"the file loads {len(facts['external'])} image(s) from the web ({facts['external'][0]}). They will not show when the file is used as a picture or offline."))
    if re.search(r"@import|url\(\s*['\"]?https?:", raw):
        out.append(("WARN", "the file loads a font or stylesheet from the web. It will not load when the file is used as a picture; name system fonts instead."))
    if any(local(e.tag) == "script" for e in root.iter()):
        out.append(("WARN", "the file contains a <script>, which does not run when the file is used as a picture."))
    if facts["markers"] and any(i.get("m_end") or i.get("m_start") for i in items):
        out.append(("NOTE", "arrowheads are drawn with <marker>. Browsers draw them; the macOS picture engine and Word do not. `render` uses a browser, so they will show there. "
                            "For a picture that must look the same everywhere, draw each arrowhead as a small <polygon>."))
    if background is None:
        out.append(("NOTE", "there is no background rect, so the picture is see-through: on a dark page, dark text will not show. Add a full-size rect as the first element unless that is intended."))
    if facts["use"]:
        out.append(("NOTE", f"{facts['use']} <use> element(s) were not measured."))
    measured = [i["box"] for i in texts + nodes + lines]
    if measured and area(view):
        cb = bounds([(b[0], b[1]) for b in measured] + [(b[2], b[3]) for b in measured])
        if (cb[2] - cb[0]) < 0.6 * vb[2] or (cb[3] - cb[1]) < 0.6 * vb[3]:
            out.append(("NOTE", f"the drawing fills only {100 * (cb[2] - cb[0]) / vb[2]:.0f}% of the width and {100 * (cb[3] - cb[1]) / vb[3]:.0f}% of the height. "
                                f'To crop the empty space, use viewBox="{cb[0] - 24:.0f} {cb[1] - 24:.0f} {cb[2] - cb[0] + 48:.0f} {cb[3] - cb[1] + 48:.0f}".'))
    order = {"ERROR": 0, "WARN": 1, "NOTE": 2}
    seen, unique = set(), []
    for level, msg in sorted(out, key=lambda f: order[f[0]]):
        if msg not in seen:
            seen.add(msg)
            unique.append((level, msg))
    headline = (f"viewBox {vb[2]:.0f} x {vb[3]:.0f}; {len(nodes)} boxes, {len(texts)} texts, {len(lines)} lines")
    return headline, unique
