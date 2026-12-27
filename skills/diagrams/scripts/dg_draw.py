"""Lay out a flowchart or a sequence diagram written in a subset of Mermaid, and draw it as SVG.

The layout is automatic: boxes are sized to their text, ranked, ordered to
reduce crossings and spaced so that nothing overlaps. Arrowheads are plain
polygons, so the picture looks the same in every viewer.
"""
import html
import math
import re

from dg_common import (INK, LINE, MUTED, NAMED, arrowhead, document, esc, shade, text_block, text_width, tint, wrap)

SIZE, SMALL, LH = 14, 12, 18
OTHER_KINDS = ("classDiagram", "erDiagram", "gantt", "pie", "mindmap", "timeline", "journey", "gitGraph", "quadrantChart",
               "stateDiagram", "requirementDiagram", "C4Context", "sankey", "xychart", "block", "architecture", "kanban", "packet")


class SourceError(Exception):
    pass


def source_lines(text):
    """-> (title, [(line number, statement)]) with fences, front matter and comments removed."""
    title, out, state = None, [], "start"
    for n, raw in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        s = raw.strip()
        if s.startswith("```"):
            continue
        if state == "start" and s == "---":
            state = "front"
            continue
        if state == "front":
            if s == "---":
                state = "body"
            else:
                m = re.match(r"title:\s*(.+)$", s)
                if m:
                    title = m.group(1).strip().strip("\"'")
            continue
        s = re.sub(r"%%.*$", "", s).strip()
        if not s:
            continue
        state = "body"
        for part in (s.split(";") if '"' not in s else [s]):
            if part.strip():
                out.append((n, part.strip()))
    return title, out


def clean_label(t):
    t = t.strip().strip("`")
    t = re.sub(r"<br\s*/?>|\\n", "\n", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"#(\w+);", r"&\1;", t)
    return "\n".join(x.strip() for x in html.unescape(t).split("\n")).strip()


def label_lines(label, limit=24):
    return [ln for part in label.split("\n") for ln in wrap(part, limit)] or [""]


def style_for(cls, custom):
    """-> dict(fill, stroke, text, dash, width)"""
    cls = {"amber": "yellow", "violet": "purple"}.get(cls, cls)
    st = {"fill": "#F4F8FE", "stroke": NAMED["blue"], "text": INK, "dash": "", "width": 1.4}
    if cls in NAMED:
        st.update(fill=tint(NAMED[cls], 0.13), stroke=NAMED[cls])
    elif cls in ("off", "disabled", "muted"):
        st.update(fill="#F3F4F6", stroke="#9AA1AB", text="#5B6470", dash="5 4")
    elif cls == "accent":
        st.update(fill="#1D64B8", stroke="#174F92", text="#FFFFFF")
    elif cls in ("plain", "neutral"):
        st.update(fill="#FFFFFF", stroke="#5B6470")
    for k, v in custom.items():
        if k == "fill":
            st["fill"] = v
        elif k == "stroke":
            st["stroke"] = v
        elif k == "color":
            st["text"] = v
        elif k == "stroke-dasharray":
            st["dash"] = v.replace(",", " ")
        elif k == "stroke-width":
            st["width"] = float(re.sub(r"[^\d.]", "", v) or 1.4)
    return st


def props(text):
    out = {}
    for part in re.split(r",(?![^(]*\))", text):
        k, _, v = part.partition(":")
        if v.strip():
            out[k.strip().lower()] = v.strip().rstrip(";")
    return out


# ================================================================ flowchart

ID = re.compile(r"[A-Za-z0-9_\u00C0-\uFFFF]+(?:[-.][A-Za-z0-9_\u00C0-\uFFFF]+)*")
SHAPES = (("([", "])", "stadium"), ("[[", "]]", "subroutine"), ("[(", ")]", "cylinder"), ("((", "))", "circle"),
          ("{{", "}}", "hexagon"), ("[/", None, "slant"), ("[\\", None, "slant"), ("[", "]", "rect"),
          ("(", ")", "round"), ("{", "}", "diamond"), (">", "]", "rect"))
INLINE = re.compile(r"\s*(<)?(--|==|-\.)\s*([^\s\-=.|>~<][^|]*?)\s*(-{2,}|={2,}|\.+-)(>)?")
PLAIN = re.compile(r"\s*(<)?(-{2,}|={2,}|-\.+-|~{3,})(>|[xo](?=\s|\|))?(?:\s*\|([^|]*)\|)?")


class Flow:
    def __init__(self):
        self.nodes, self.clusters, self.edges = {}, {"": {"id": "", "title": "", "parent": None, "dir": "TD", "kids": []}}, []
        self.classdefs, self.notes, self.auto = {}, [], 0

    def node(self, nid, label, shape, cls, where):
        if nid in self.clusters:
            return nid
        n = self.nodes.get(nid)
        if n is None:
            n = self.nodes[nid] = {"id": nid, "label": nid, "shape": "rect", "cls": None, "custom": {}, "parent": where}
            self.clusters[where]["kids"].append(nid)
        elif where and n["parent"] == "":
            self.clusters[""]["kids"].remove(nid)
            self.clusters[where]["kids"].append(nid)
            n["parent"] = where
        if label is not None:
            n["label"], n["shape"] = clean_label(label), shape
        if cls:
            n["cls"] = cls
        return nid


def read_node(s, i, ln):
    while i < len(s) and s[i] == " ":
        i += 1
    m = ID.match(s, i)
    if not m:
        raise SourceError(f'line {ln}: expected a node name at "{s[i:i + 24]}". Names are letters, digits and _ ; put the visible text in brackets, as in api[API gateway].')
    nid, i = m.group(0), m.end()
    label = shape = cls = None
    for op, cl, shp in SHAPES:
        if not s.startswith(op, i):
            continue
        j = i + len(op)
        k = j
        while k < len(s) and s[k] == " ":
            k += 1
        if k < len(s) and s[k] == '"':
            end = s.find('"', k + 1)
            if end < 0:
                raise SourceError(f"line {ln}: a quoted label is not closed: {s[i:i + 30]}")
            rest = end + 1
            while rest < len(s) and s[rest] == " ":
                rest += 1
            closer = cl or next((c for c in ("/]", "\\]") if s.startswith(c, rest)), None)
            if not closer or not s.startswith(closer, rest):
                raise SourceError(f"line {ln}: after the quoted label of {nid}, expected the closing bracket")
            label, shape, i = s[k + 1:end], shp, rest + len(closer)
        else:
            if cl is None:
                ends = [e for e in (s.find("/]", j), s.find("\\]", j)) if e >= 0]
                end, width = (min(ends), 2) if ends else (-1, 0)
            else:
                end, width = s.find(cl, j), len(cl)
            if end < 0:
                continue
            label, shape, i = s[j:end], shp, end + width
        break
    if s.startswith(":::", i):
        m = re.compile(r"[\w-]+").match(s, i + 3)
        if m:
            cls, i = m.group(0), m.end()
    return nid, label, shape, cls, i


def read_link(s, i, ln):
    m = INLINE.match(s, i)
    if m and {"--": "-", "==": "=", "-.": "."}[m.group(2)] == m.group(4)[0]:
        body, label, head, start = m.group(4), m.group(3), m.group(5), m.group(1)
        kind = "thick" if body[0] == "=" else "dotted" if body[0] == "." else "solid"
        span = max(1, (body.count(".") if kind == "dotted" else len(body) - 1))
    else:
        m = PLAIN.match(s, i)
        if not m:
            raise SourceError(f'line {ln}: expected an arrow such as --> or -.-> or ==> at "{s[i:i + 24].strip()}"')
        body, label, head, start = m.group(2), m.group(4), m.group(3), m.group(1)
        kind = "invisible" if body[0] == "~" else "thick" if body[0] == "=" else "dotted" if "." in body else "solid"
        span = 1 if kind == "invisible" else max(1, body.count(".") if kind == "dotted" else len(body) - (1 if head else 2))
    return {"kind": kind, "label": clean_label(label or ""), "arrow": head == ">", "arrow_start": bool(start), "span": min(span, 4)}, m.end()


def parse_flow(lines):
    g = Flow()
    n0, first = lines[0]
    d = (first.split() + ["TD"])[1].upper()
    g.clusters[""]["dir"] = "LR" if d in ("LR", "RL") else "TD"
    if d in ("BT", "RL"):
        g.notes.append(f"direction {d} is drawn as {'top to bottom' if d == 'BT' else 'left to right'}")
    stack, pending = [""], []
    for ln, s in lines[1:]:
        word = s.split()[0]
        if word == "subgraph":
            rest = s[len("subgraph"):].strip()
            m = re.match(r'([\w.-]+)\s*\[\s*"?(.*?)"?\s*\]$', rest)
            if m:
                cid, title = m.group(1), m.group(2)
            elif rest.startswith('"'):
                g.auto += 1
                cid, title = f"group{g.auto}", rest.strip('"')
            else:
                cid, title = (rest if ID.fullmatch(rest) else re.sub(r"\W+", "_", rest) or f"group{g.auto}"), rest
            if cid in g.nodes or cid in g.clusters:
                raise SourceError(f"line {ln}: the name {cid} is used twice. Give the subgraph its own name: subgraph {cid}_group [{title}]")
            g.clusters[cid] = {"id": cid, "title": clean_label(title), "parent": stack[-1], "dir": None, "kids": []}
            g.clusters[stack[-1]]["kids"].append(cid)
            stack.append(cid)
        elif s == "end":
            if len(stack) == 1:
                raise SourceError(f"line {ln}: 'end' without a subgraph to close")
            stack.pop()
        elif word == "direction":
            d = (s.split() + ["TD"])[1].upper()
            g.clusters[stack[-1]]["dir"] = "LR" if d in ("LR", "RL") else "TD"
        elif word == "classDef":
            parts = s.split(None, 2)
            if len(parts) == 3:
                for name in parts[1].split(","):
                    g.classdefs[name.strip()] = props(parts[2])
        elif word == "class":
            parts = s.split(None, 2)
            if len(parts) == 3:
                pending.append(("class", parts[1], parts[2].strip().rstrip(";"), ln))
        elif word == "style":
            parts = s.split(None, 2)
            if len(parts) == 3:
                pending.append(("style", parts[1], parts[2], ln))
        elif word in ("linkStyle", "click", "accTitle", "accDescr", "accTitle:", "accDescr:"):
            g.notes.append(f"line {ln}: {word} is not used")
        else:
            groups, links, i = [], [], 0
            while True:
                grp = []
                while True:
                    nid, label, shape, cls, i = read_node(s, i, ln)
                    grp.append(g.node(nid, label, shape, cls, stack[-1]))
                    m = re.compile(r"\s*&\s*").match(s, i)
                    if not m:
                        break
                    i = m.end()
                groups.append(grp)
                if not s[i:].strip():
                    break
                link, i = read_link(s, i, ln)
                links.append(link)
            for k, link in enumerate(links):
                for a in groups[k]:
                    for b in groups[k + 1]:
                        g.edges.append(dict(link, a=a, b=b, ln=ln))
    if len(stack) > 1:
        raise SourceError(f"the subgraph {stack[-1]} is never closed. Add a line that says: end")
    for what, ids, value, ln in pending:
        for nid in ids.split(","):
            nid = nid.strip()
            if nid in g.nodes:
                if what == "class":
                    g.nodes[nid]["cls"] = value
                else:
                    g.nodes[nid]["custom"].update(props(value))
            elif nid not in g.clusters:
                raise SourceError(f"line {ln}: {what} names {nid}, which is not a node in this diagram")
    if not g.nodes:
        raise SourceError("the flowchart has no nodes")
    return g


def measure(n):
    lines = label_lines(n["label"])
    tw = max(text_width(x, SIZE) for x in lines)
    th = len(lines) * LH
    shape = n["shape"]
    if shape == "diamond":
        w, h = max(110, tw * 1.5 + 44), max(66, th * 1.7 + 34)
    elif shape == "circle":
        w = h = max(tw, th) + 30
    else:
        w, h = max(76, tw + 34), max(44, th + 24)
        w += {"stadium": 14, "hexagon": 26, "slant": 22, "subroutine": 16}.get(shape, 0)
        h += 14 if shape == "cylinder" else 0
    n.update(lines=lines, w=w, h=h)


def layout(g, cid):
    """Place the children of one cluster. Sets rx, ry (centres, relative to the cluster's corner) and the cluster's w, h."""
    c = g.clusters[cid]
    if c["dir"] is None:
        c["dir"] = g.clusters[c["parent"]]["dir"]
    kids = c["kids"]
    for k in kids:
        if k in g.clusters:
            layout(g, k)
    side = c["dir"] == "LR"
    item = lambda k: g.clusters[k] if k in g.clusters else g.nodes[k]
    W = {k: (item(k)["h"] if side else item(k)["w"]) for k in kids}
    H = {k: (item(k)["w"] if side else item(k)["h"]) for k in kids}
    level = [e for e in g.edges if e.get("level") == cid]
    for e in level:
        e["lu"], e["lv"], e["rev"] = e["ca"], e["cb"], False

    # 1. ranks: break cycles, then longest path
    out = {k: [] for k in kids}
    state = {}

    def visit(u):
        state[u] = 1
        for e in [x for x in level if x["lu"] == u and x["lu"] != x["lv"]]:
            v = e["lv"]
            if state.get(v) == 1:
                e["lu"], e["lv"], e["rev"] = e["lv"], e["lu"], True
            elif v not in state:
                visit(v)
        state[u] = 2

    for k in kids:
        if k not in state:
            visit(k)
    real = [e for e in level if e["lu"] != e["lv"]]
    for e in real:
        out[e["lu"]].append(e)
    indeg = {k: sum(1 for e in real if e["lv"] == k) for k in kids}
    rank, queue = {k: 0 for k in kids}, [k for k in kids if indeg[k] == 0]
    while queue:
        u = queue.pop(0)
        for e in out[u]:
            rank[e["lv"]] = max(rank[e["lv"]], rank[u] + e["span"])
            indeg[e["lv"]] -= 1
            if indeg[e["lv"]] == 0:
                queue.append(e["lv"])
    for k in kids:
        if out[k] and not any(e["lv"] == k for e in real):
            rank[k] = max(0, min(rank[e["lv"]] - e["span"] for e in out[k]))
    if not real and len(kids) > 4:
        cols = math.ceil(math.sqrt(len(kids) * 1.6))
        for i, k in enumerate(kids):
            rank[k] = i // cols
    layers = [[] for _ in range(max(rank.values(), default=0) + 1)]
    for k in kids:
        layers[rank[k]].append(k)

    # 2. dummies keep a lane free where an edge passes a rank
    up, dn = {k: [] for k in kids}, {k: [] for k in kids}
    for n, e in enumerate(real):
        prev, e["chain"] = e["lu"], []
        for r in range(rank[e["lu"]] + 1, rank[e["lv"]]):
            d = ("dummy", cid, n, r)
            W[d], H[d], up[d], dn[d] = 10, 0, [], []
            layers[r].append(d)
            e["chain"].append(d)
            dn[prev].append(d)
            up[d].append(prev)
            prev = d
        dn[prev].append(e["lv"])
        up[e["lv"]].append(prev)

    # 3. order within ranks: barycentre sweeps, keep the order with the fewest crossings
    def crossings(ls):
        total = 0
        for r in range(len(ls) - 1):
            pos = {v: i for i, v in enumerate(ls[r + 1])}
            segs = [(i, pos[w]) for i, v in enumerate(ls[r]) for w in dn[v] if w in pos]
            total += sum(1 for a in range(len(segs)) for b in range(a + 1, len(segs))
                         if (segs[a][0] - segs[b][0]) * (segs[a][1] - segs[b][1]) < 0)
        return total

    best, best_n = [list(x) for x in layers], crossings(layers)
    for sweep in range(8):
        down = sweep % 2 == 0
        for r in (range(1, len(layers)) if down else range(len(layers) - 2, -1, -1)):
            ref = layers[r - 1] if down else layers[r + 1]
            pos = {v: i for i, v in enumerate(ref)}
            keyed = []
            for i, v in enumerate(layers[r]):
                ns = [pos[u] for u in (up[v] if down else dn[v]) if u in pos]
                keyed.append((sum(ns) / len(ns) if ns else i * len(ref) / max(1, len(layers[r])), i, v))
            layers[r] = [v for _, _, v in sorted(keyed, key=lambda t: (t[0], t[1]))]
        n = crossings(layers)
        if n < best_n:
            best, best_n = [list(x) for x in layers], n
    layers = best

    # 4. positions across the rank
    def sep(a, b):
        return (W[a] + W[b]) / 2 + (22 if isinstance(a, tuple) or isinstance(b, tuple) else 38)

    x = {}
    for layer in layers:
        cur = 0.0
        for i, v in enumerate(layer):
            cur += 0 if i == 0 else sep(layer[i - 1], v)
            x[v] = cur
        for v in layer:
            x[v] -= cur / 2

    def settle(layer, want):
        n = len(layer)
        lo, hi = [0.0] * n, [0.0] * n
        for i, v in enumerate(layer):
            lo[i] = want[v] if i == 0 else max(want[v], lo[i - 1] + sep(layer[i - 1], v))
        for i in range(n - 1, -1, -1):
            hi[i] = want[layer[i]] if i == n - 1 else min(want[layer[i]], hi[i + 1] - sep(layer[i], layer[i + 1]))
        for i, v in enumerate(layer):
            x[v] = (lo[i] + hi[i]) / 2

    def mean(v, groups):
        ns = [x[u] for grp in groups for u in grp[v]]
        return sum(ns) / len(ns) if ns else x[v]

    for it in range(14):
        if it < 8:
            down = it % 2 == 0
            for r in (range(1, len(layers)) if down else range(len(layers) - 2, -1, -1)):
                settle(layers[r], {v: mean(v, (up,) if down else (dn,)) for v in layers[r]})
        else:
            for r in range(len(layers)):
                settle(layers[r], {v: mean(v, (up, dn)) for v in layers[r]})

    # 5. positions along the flow; a gap that carries a label is made taller
    need = [56.0] * max(0, len(layers) - 1)
    for e in real:
        if e["label"] and e["kind"] != "invisible":
            gap = rank[e["lv"]] - 1 if e["rev"] else rank[e["lu"]]
            ll = label_lines(e["label"], 22)
            size = (max(text_width(t, SMALL) for t in ll) + 16) if side else len(ll) * 15 + 8
            need[gap] = max(need[gap], size + 44)
    tops, cur = [], 0.0
    for r, layer in enumerate(layers):
        tops.append(cur)
        cur += max((H[v] for v in layer), default=0) + (need[r] if r < len(need) else 0)
    heights = [max((H[v] for v in layer), default=0) for layer in layers]
    pad = 22 if cid else 6
    left = min((x[v] - W[v] / 2 for layer in layers for v in layer), default=0)
    right = max((x[v] + W[v] / 2 for layer in layers for v in layer), default=0)
    span_w, span_h = right - left + 2 * pad, (tops[-1] + heights[-1] if layers else 0) + 2 * pad
    title_h = 30 if c["title"] else 0
    title_w = text_width(c["title"], 13, True) + 32 if c["title"] else 0
    cw, ch = (span_h, span_w) if side else (span_w, span_h)
    shift = max(0.0, (title_w - cw) / 2)
    c["w"], c["h"] = max(cw, title_w), ch + title_h

    def place(a, b):                       # (across, along) -> real (x, y) relative to the cluster's corner
        return ((b, a) if side else (a, b))

    for r, layer in enumerate(layers):
        for v in layer:
            across, along = x[v] - left + pad, tops[r] + heights[r] / 2 + pad
            if isinstance(v, tuple):
                continue
            px, py = place(across, along)
            item(v)["rx"], item(v)["ry"] = px + shift, py + title_h
    for e in real:
        pts = []
        for d in e["chain"]:
            r = d[3]
            a0 = place(x[d] - left + pad, tops[r] + pad)
            a1 = place(x[d] - left + pad, tops[r] + heights[r] + pad)
            pts.append(((a0[0] + shift, a0[1] + title_h), (a1[0] + shift, a1[1] + title_h)))
        e["way"] = pts


def settle_tree(g):
    """Which cluster owns each edge, and which of its children the two ends are in."""
    def chain(k):
        out, p = [], (g.clusters[k]["parent"] if k in g.clusters else g.nodes[k]["parent"])
        while p is not None:
            out.append(p)
            p = g.clusters[p]["parent"]
        return out

    warnings = []
    for e in g.edges:
        pa, pb = chain(e["a"]), chain(e["b"])
        own = next(p for p in pa if p in pb)
        ca = e["a"] if pa[0] == own else pa[pa.index(own) - 1]
        cb = e["b"] if pb[0] == own else pb[pb.index(own) - 1]
        if ca == cb and e["a"] != e["b"]:
            warnings.append(f"line {e['ln']}: the link {e['a']} to {e['b']} joins a group to something inside it and is not drawn")
            e["level"] = None
            continue
        e.update(level=own, ca=ca, cb=cb)
    return warnings


def absolute(g, cid, ox, oy, depth=0):
    c = g.clusters[cid]
    c.update(ax=ox, ay=oy, depth=depth)
    for k in c["kids"]:
        if k in g.clusters:
            k_ = g.clusters[k]
            k_["cx"], k_["cy"] = ox + k_["rx"], oy + k_["ry"]
            absolute(g, k, k_["cx"] - k_["w"] / 2, k_["cy"] - k_["h"] / 2, depth + 1)
        else:
            n = g.nodes[k]
            n["cx"], n["cy"] = ox + n["rx"], oy + n["ry"]


def bezier(p0, p1, p2, p3, t):
    u = 1 - t
    return (u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
            u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1])


def shape_svg(n, st):
    x0, y0, w, h, cx, cy = n["cx"] - n["w"] / 2, n["cy"] - n["h"] / 2, n["w"], n["h"], n["cx"], n["cy"]
    dash = f' stroke-dasharray="{st["dash"]}"' if st["dash"] else ""
    paint = f'fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="{st["width"]}"{dash}'
    shape = n["shape"]
    if shape == "diamond":
        body = f'<polygon points="{cx:.1f},{y0:.1f} {x0 + w:.1f},{cy:.1f} {cx:.1f},{y0 + h:.1f} {x0:.1f},{cy:.1f}" {paint}/>'
    elif shape == "circle":
        body = f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{w / 2:.1f}" {paint}/>'
    elif shape == "hexagon":
        k = 14
        body = (f'<polygon points="{x0 + k:.1f},{y0:.1f} {x0 + w - k:.1f},{y0:.1f} {x0 + w:.1f},{cy:.1f} {x0 + w - k:.1f},{y0 + h:.1f} '
                f'{x0 + k:.1f},{y0 + h:.1f} {x0:.1f},{cy:.1f}" {paint}/>')
    elif shape == "slant":
        k = 12
        body = f'<polygon points="{x0 + k:.1f},{y0:.1f} {x0 + w:.1f},{y0:.1f} {x0 + w - k:.1f},{y0 + h:.1f} {x0:.1f},{y0 + h:.1f}" {paint}/>'
    elif shape == "cylinder":
        r = 7
        body = (f'<path d="M{x0:.1f},{y0 + r:.1f} A{w / 2:.1f},{r} 0 0 1 {x0 + w:.1f},{y0 + r:.1f} V{y0 + h - r:.1f} '
                f'A{w / 2:.1f},{r} 0 0 1 {x0:.1f},{y0 + h - r:.1f} Z" {paint}/>'
                f'<path d="M{x0:.1f},{y0 + r:.1f} A{w / 2:.1f},{r} 0 0 0 {x0 + w:.1f},{y0 + r:.1f}" fill="none" stroke="{st["stroke"]}" stroke-width="{st["width"]}"/>')
        cy += 5
    else:
        rx = {"round": 14, "stadium": h / 2}.get(shape, 6)
        body = f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" {paint}/>'
        if shape == "subroutine":
            body += "".join(f'<line x1="{px:.1f}" y1="{y0:.1f}" x2="{px:.1f}" y2="{y0 + h:.1f}" stroke="{st["stroke"]}" stroke-width="{st["width"]}"/>'
                            for px in (x0 + 8, x0 + w - 8))
    return f'<g id="node-{esc(n["id"])}">{body}{text_block(n["lines"], cx, cy, SIZE, fill=st["text"])}</g>'


CELL, CLEAR = 8, 10          # routing grid, and how far a line stays from a box it does not touch


def route_edges(g, jobs, boxes, blocks, width, height):
    """Find a clear right-angled path for every arrow. jobs: [(edge, source box, target box, source is pointy, target is pointy, prefer)].
    Returns {id(edge): [points]}; an edge that cannot be routed is missing."""
    import heapq
    cols, rows = int(width // CELL) + 2, int(height // CELL) + 2
    blocked = bytearray(cols * rows)
    for b in boxes + blocks:
        for r in range(max(0, int((b[1] - CLEAR) // CELL)), min(rows, int((b[3] + CLEAR) // CELL) + 1)):
            cy = r * CELL + CELL / 2
            if not (b[1] - CLEAR < cy < b[3] + CLEAR):
                continue
            for c in range(max(0, int((b[0] - CLEAR) // CELL)), min(cols, int((b[2] + CLEAR) // CELL) + 1)):
                if b[0] - CLEAR < c * CELL + CELL / 2 < b[2] + CLEAR:
                    blocked[r * cols + c] = 1
    used_h, used_v = bytearray(cols * rows), bytearray(cols * rows)
    DX, DY = (1, 0, -1, 0), (0, 1, 0, -1)                      # east, south, west, north

    def slots(b, pointy, prefer, leaving):
        """[(col, row, direction of travel, cost, point on the box)] just outside each side of a box."""
        out = []
        for side in range(4):                                  # the side whose outward normal is DX/DY[side]
            horizontal_side = side in (1, 3)                   # top and bottom sides run left to right
            lo, hi = (b[0], b[2]) if horizontal_side else (b[1], b[3])
            mid = (lo + hi) / 2
            want = side == prefer if leaving else side == (prefer + 2) % 4
            away = side == (prefer + 2) % 4 if leaving else side == prefer
            side_cost = 0 if want else 34 if away else 15
            first = int(mid // CELL)
            span = 0 if pointy else int(max(0, (hi - lo) / 2 - 12) // CELL)
            for k in range(-min(span, 5), min(span, 5) + 1):
                along = (first + k) * CELL + CELL / 2
                if horizontal_side:
                    edge = b[3] if side == 1 else b[1]
                    c, r = first + k, int(edge // CELL)
                    point = (along if not pointy else mid, edge)
                else:
                    edge = b[2] if side == 0 else b[0]
                    r, c = first + k, int(edge // CELL)
                    point = (edge, along if not pointy else mid)
                for _ in range(5):                               # step out to the first free cell beyond the box
                    if not (0 <= c < cols and 0 <= r < rows) or not blocked[r * cols + c]:
                        break
                    c, r = c + DX[side], r + DY[side]
                if 0 <= c < cols and 0 <= r < rows and not blocked[r * cols + c]:
                    out.append((c, r, side if leaving else (side + 2) % 4, side_cost + abs(k) * 1.3, point))
        return out

    routes = {}
    for e, sb, tb, s_pointy, t_pointy, prefer in jobs:
        starts = slots(sb, s_pointy, prefer, True)
        goals = {}
        for c, r, d, cost, point in slots(tb, t_pointy, prefer, False):
            if (c, r, d) not in goals or cost < goals[(c, r, d)][0]:
                goals[(c, r, d)] = (cost, point)
        if not starts or not goals:
            continue
        targets = [(c, r) for c, r, _ in goals]
        heap, best, came, final = [], {}, {}, None
        for c, r, d, cost, point in starts:
            if cost < best.get((c, r, d), 1e9):
                best[(c, r, d)] = cost
                came[(c, r, d)] = point
                heapq.heappush(heap, (cost + min(abs(c - tc) + abs(r - tr) for tc, tr in targets), cost, c, r, d))
        limit = 1e9
        while heap:
            f, cost, c, r, d = heapq.heappop(heap)
            if f >= limit:
                break
            if cost > best.get((c, r, d), 1e9):
                continue
            if (c, r, d) in goals and cost + goals[(c, r, d)][0] < limit:
                limit, final = cost + goals[(c, r, d)][0], (c, r, d)
            for nd in range(4):
                if (nd + 2) % 4 == d:
                    continue
                nc, nr = c + DX[nd], r + DY[nd]
                if not (0 <= nc < cols and 0 <= nr < rows) or blocked[nr * cols + nc]:
                    continue
                i = nr * cols + nc
                step = 1 + (5 if nd != d else 0)
                if nd in (0, 2):                                 # sharing a lane costs most, running right beside one a little
                    step += 9 * used_h[i] + 1.5 * used_v[i] + 2.5 * ((nr > 0 and used_h[i - cols]) + (nr < rows - 1 and used_h[i + cols]))
                else:
                    step += 9 * used_v[i] + 1.5 * used_h[i] + 2.5 * ((nc > 0 and used_v[i - 1]) + (nc < cols - 1 and used_v[i + 1]))
                ncost = cost + step
                if ncost < best.get((nc, nr, nd), 1e9):
                    best[(nc, nr, nd)] = ncost
                    came[(nc, nr, nd)] = (c, r, d)
                    heapq.heappush(heap, (ncost + min(abs(nc - tc) + abs(nr - tr) for tc, tr in targets), ncost, nc, nr, nd))
        if final is None:
            continue
        cells, cur = [], final
        while len(cur) == 3:
            cells.append(cur)
            cur = came[cur]
        start_point = cur
        cells.reverse()
        for c, r, d in cells:
            i = r * cols + c
            if d in (0, 2):
                used_h[i] = min(250, used_h[i] + 1)
            else:
                used_v[i] = min(250, used_v[i] + 1)
        for k in range(1, len(cells)):
            if cells[k][2] != cells[k - 1][2]:                 # a bend occupies its cell both ways
                i = cells[k - 1][1] * cols + cells[k - 1][0]
                used_h[i], used_v[i] = min(250, used_h[i] + 1), min(250, used_v[i] + 1)
        pts = [start_point] + [(c * CELL + CELL / 2, r * CELL + CELL / 2) for c, r, _ in cells] + [goals[final][1]]
        # straighten the two ends onto their ports, then drop the points that lie on a straight run
        d0, d1 = cells[0][2], cells[-1][2]
        pts[1] = (pts[0][0], pts[1][1]) if d0 in (1, 3) else (pts[1][0], pts[0][1])
        pts[-2] = (pts[-1][0], pts[-2][1]) if d1 in (1, 3) else (pts[-2][0], pts[-1][1])
        slim = [pts[0]]
        for k in range(1, len(pts) - 1):
            a, b, c2 = slim[-1], pts[k], pts[k + 1]
            if abs((b[0] - a[0]) * (c2[1] - b[1]) - (b[1] - a[1]) * (c2[0] - b[0])) > 0.01:
                slim.append(b)
        slim.append(pts[-1])
        routes[id(e)] = slim
    return routes


def rounded(pts, radius=7):
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for k in range(1, len(pts) - 1):
        a, b, c = pts[k - 1], pts[k], pts[k + 1]
        la, lc = math.hypot(b[0] - a[0], b[1] - a[1]), math.hypot(c[0] - b[0], c[1] - b[1])
        r = min(radius, la / 2, lc / 2)
        if r < 1:
            d += f" L{b[0]:.1f},{b[1]:.1f}"
            continue
        p = (b[0] + (a[0] - b[0]) * r / la, b[1] + (a[1] - b[1]) * r / la)
        q = (b[0] + (c[0] - b[0]) * r / lc, b[1] + (c[1] - b[1]) * r / lc)
        d += f" L{p[0]:.1f},{p[1]:.1f} Q{b[0]:.1f},{b[1]:.1f} {q[0]:.1f},{q[1]:.1f}"
    return d + f" L{pts[-1][0]:.1f},{pts[-1][1]:.1f}"


def heading(a, b):
    if abs(b[0] - a[0]) >= abs(b[1] - a[1]):
        return "right" if b[0] > a[0] else "left"
    return "down" if b[1] > a[1] else "up"


def draw_flow(lines, title):
    g = parse_flow(lines)
    for n in g.nodes.values():
        measure(n)
    warnings = settle_tree(g)
    layout(g, "")
    margin, top = 40, (46 if title else 0)
    absolute(g, "", margin, margin + top)
    snap = lambda v: round((v - CELL / 2) / CELL) * CELL + CELL / 2
    for n in g.nodes.values():
        n["cx"], n["cy"] = snap(n["cx"]), snap(n["cy"])
    root = g.clusters[""]
    width, height = root["w"] + 2 * margin, root["h"] + 2 * margin + top

    def box(k):
        it = g.clusters[k] if k in g.clusters else g.nodes[k]
        if k in g.clusters:
            return (it["ax"], it["ay"], it["ax"] + it["w"], it["ay"] + it["h"])
        return (it["cx"] - it["w"] / 2, it["cy"] - it["h"] / 2, it["cx"] + it["w"] / 2, it["cy"] + it["h"] / 2)

    node_boxes = {k: box(k) for k in g.nodes}
    titles = [(c["ax"] + 8, c["ay"] + 4, c["ax"] + 22 + text_width(c["title"], 13, True), c["ay"] + 28)
              for k, c in g.clusters.items() if k and c["title"]]
    pointy = lambda k: k in g.nodes and g.nodes[k]["shape"] in ("diamond", "circle", "hexagon")
    jobs, loops = [], []
    for e in g.edges:
        if e.get("level") is None or e["kind"] == "invisible":
            continue
        if e["a"] == e["b"]:
            loops.append(e)
            continue
        prefer = 0 if g.clusters[e["level"]]["dir"] == "LR" else 1
        sb, tb = box(e["a"]), box(e["b"])
        dist = abs((sb[0] + sb[2]) - (tb[0] + tb[2])) + abs((sb[1] + sb[3]) - (tb[1] + tb[3]))
        jobs.append((dist, len(jobs), (e, sb, tb, pointy(e["a"]), pointy(e["b"]), prefer)))
    solid = [b for k, b in node_boxes.items()]
    routes = route_edges(g, [j[2] for j in sorted(jobs)], solid, titles, width, height)

    edge_svg, label_svg, placed = [], [], []
    frames = []                                                # group borders: a label should not sit on one
    for k, c in g.clusters.items():
        if k:
            x0, y0, x1, y1 = c["ax"], c["ay"], c["ax"] + c["w"], c["ay"] + c["h"]
            frames += [(x0, y0 - 3, x1, y0 + 3), (x0, y1 - 3, x1, y1 + 3), (x0 - 3, y0, x0 + 3, y1), (x1 - 3, y0, x1 + 3, y1)]
    extent = [0.0, 0.0, width, height]
    for e in g.edges:
        if e.get("level") is None or e["kind"] == "invisible":
            continue
        stroke = 2.6 if e["kind"] == "thick" else 1.4
        dash = ' stroke-dasharray="5 4"' if e["kind"] == "dotted" else ""
        ll = label_lines(e["label"], 22) if e["label"] else []
        lw, lh = (max(text_width(t, SMALL) for t in ll) + 12, len(ll) * 15 + 6) if ll else (0, 0)
        if e in loops:                                             # an arrow from a box back to itself, drawn above it
            b = box(e["a"])
            x, y = (b[0] + b[2]) / 2, b[1]
            edge_svg.append(f'<path d="M{x - 14:.1f},{y:.1f} C{x - 14:.1f},{y - 30:.1f} {x + 14:.1f},{y - 30:.1f} {x + 14:.1f},{y - 7:.1f}" fill="none" stroke="{LINE}" stroke-width="{stroke}"{dash}/>'
                            + arrowhead(x + 14, y, "down"))
            placed.append((x - 18, y - 26, x + 18, y))
            if ll:
                rect = (x + 20, y - 14 - lh / 2, x + 20 + lw, y - 14 + lh / 2)
                placed.append(rect)
                label_svg.append(text_block(ll, x + 20 + lw / 2, y - 14, SMALL, fill="#3A404A"))
            continue
        pts = routes.get(id(e))
        if pts is None:
            sb, tb = box(e["a"]), box(e["b"])
            pts = [((sb[0] + sb[2]) / 2, (sb[1] + sb[3]) / 2), ((tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2)]
            warnings.append(f"no clear path was found for the arrow {e['a']} to {e['b']}; it is drawn as a straight line. Look at the picture.")
        line = list(pts)
        heads = ""
        if e["arrow"]:
            way = heading(line[-2], line[-1])
            heads += arrowhead(line[-1][0], line[-1][1], way)
            dx, dy = {"right": (-7, 0), "left": (7, 0), "down": (0, -7), "up": (0, 7)}[way]
            line[-1] = (line[-1][0] + dx, line[-1][1] + dy)
        if e["arrow_start"]:
            way = heading(line[1], line[0])
            heads += arrowhead(line[0][0], line[0][1], way)
            dx, dy = {"right": (-7, 0), "left": (7, 0), "down": (0, -7), "up": (0, 7)}[way]
            line[0] = (line[0][0] + dx, line[0][1] + dy)
        edge_svg.append(f'<path d="{rounded(line)}" fill="none" stroke="{LINE}" stroke-width="{stroke}"{dash}/>' + heads)
        if ll:
            segs = sorted(((math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]), k) for k in range(len(pts) - 1)), reverse=True)
            spot = None
            for length, k in segs:
                a, b = pts[k], pts[k + 1]
                for t in (0.5, 0.3, 0.7, 0.15, 0.85):
                    px, py = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                    rect = (px - lw / 2, py - lh / 2, px + lw / 2, py + lh / 2)
                    clash = any(rect[0] < o[2] + 2 and o[0] - 2 < rect[2] and rect[1] < o[3] + 2 and o[1] - 2 < rect[3]
                                for o in placed + solid + titles + frames)
                    if spot is None:
                        spot = (px, py, rect)
                    if not clash:
                        spot = (px, py, rect)
                        break
                else:
                    continue
                break
            px, py, rect = spot
            placed.append(rect)
            extent[2] = max(extent[2], rect[2] + 12)
            label_svg.append(f'<rect x="{rect[0]:.1f}" y="{rect[1]:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="3" fill="#FFFFFF"/>'
                             + text_block(ll, px, py, SMALL, fill="#3A404A"))

    parts = []
    for k in sorted((k for k in g.clusters if k), key=lambda k: g.clusters[k]["depth"]):
        c = g.clusters[k]
        fill = "#F6F7F9" if c["depth"] % 2 == 1 else "#FFFFFF"
        parts.append(f'<g id="group-{esc(k)}"><rect x="{c["ax"]:.1f}" y="{c["ay"]:.1f}" width="{c["w"]:.1f}" height="{c["h"]:.1f}" rx="10" fill="{fill}" stroke="#C9CED6" stroke-width="1.2"/>'
                     f'<text x="{c["ax"] + 14:.1f}" y="{c["ay"] + 21:.1f}" font-size="13" font-weight="bold" fill="{MUTED}">{esc(c["title"])}</text></g>')
    parts += edge_svg
    for n in g.nodes.values():
        parts.append(shape_svg(n, style_for(n["cls"], dict(g.classdefs.get(n["cls"], {}), **n["custom"]))))
    parts += label_svg
    # crop the routing margin back to a normal border
    used = [box(k) for k in g.nodes] + [box(k) for k in g.clusters if k] + placed
    for e in g.edges:
        for p in routes.get(id(e), ()):
            used.append((p[0] - 6, p[1] - 6, p[0] + 6, p[1] + 6))
    x0, y0 = min(b[0] for b in used) - 18, min(b[1] for b in used) - 18
    x1, y1 = max(max(b[2] for b in used) + 18, extent[2] if extent[2] > width else 0), max(b[3] for b in used) + 18
    w, h = x1 - x0, y1 - y0 + top
    if title:
        w = max(w, text_width(title, 17, True) + 40)
    body = (f'<text x="18" y="34" font-size="17" font-weight="bold" fill="{INK}">{esc(title)}</text>\n' if title else "") + \
        f'<g transform="translate({-x0:.1f},{-y0 + top:.1f})">\n' + "\n".join(parts) + "\n</g>"
    drawn = sum(1 for e in g.edges if e.get("level") is not None and e["kind"] != "invisible")
    note = f"flowchart, {len(g.nodes)} boxes, {drawn} arrows" + (f", {len(g.clusters) - 1} group{'s' if len(g.clusters) > 2 else ''}" if len(g.clusters) > 1 else "")
    return document(w, h, body, title or "Flowchart"), note, warnings + g.notes


# ================================================================= sequence

ARROWS = ("<<-->>", "<<->>", "-->>", "->>", "--x", "-x", "--)", "-)", "-->", "->")
MESSAGE = re.compile(r"^(.+?)\s*(" + "|".join(re.escape(a) for a in ARROWS) + r")\s*([+-]?)\s*([^:]+?)\s*(?::\s*(.*))?$")
BLOCKS = ("loop", "alt", "opt", "par", "critical", "break", "rect")


def draw_sequence(lines, title):
    people, labels, kinds, events, notes, number = [], {}, {}, [], [], 0
    auto = False

    def who(name):
        name = name.strip()
        if name not in labels:
            labels[name], kinds[name] = name, "participant"
            people.append(name)
        return name

    depth = []
    for ln, s in lines[1:]:
        word = s.split()[0]
        low = word.lower()
        if low in ("participant", "actor") or (low == "create" and len(s.split()) > 2):
            rest = s.split(None, 2)[2] if low == "create" else s.split(None, 1)[1]
            m = re.match(r"(.+?)\s+as\s+(.+)$", rest)
            name = who(m.group(1) if m else rest)
            labels[name] = clean_label(m.group(2) if m else rest)
            kinds[name] = "actor" if "actor" in s.split()[:2] else "participant"
        elif low == "autonumber":
            auto = True
        elif low == "title" or low == "title:":
            title = title or s.split(None, 1)[1].lstrip(": ").strip()
        elif low == "note":
            m = re.match(r"(?i)note\s+(right of|left of|over)\s+([^:]+):\s*(.*)$", s)
            if not m:
                raise SourceError(f"line {ln}: write a note as: Note over A,B: text   (or: Note right of A: text)")
            events.append(("note", m.group(1).lower(), [who(x) for x in m.group(2).split(",")], clean_label(m.group(3))))
        elif low in BLOCKS:
            depth.append(low)
            events.append(("open", low, s[len(word):].strip()))
        elif low == "box":
            depth.append("box")
            notes.append(f"line {ln}: box grouping is not drawn")
        elif low in ("else", "and", "option"):
            if not depth or depth[-1] == "box":
                raise SourceError(f"line {ln}: '{word}' outside an alt, par or critical block")
            events.append(("else", s[len(word):].strip()))
        elif low == "end":
            if not depth:
                raise SourceError(f"line {ln}: 'end' without a block to close")
            if depth.pop() != "box":
                events.append(("close",))
        elif low in ("activate", "deactivate"):
            events.append((low, who(s.split(None, 1)[1])))
        elif low in ("destroy", "links", "link", "properties"):
            notes.append(f"line {ln}: {word} is not used")
        else:
            m = MESSAGE.match(s)
            if not m:
                raise SourceError(f'line {ln}: not understood: "{s[:60]}". A message looks like: A->>B: text')
            number += 1
            text = clean_label(m.group(5) or "")
            events.append(("msg", who(m.group(1)), who(m.group(4)), (f"{number}. " if auto else "") + text, m.group(2), m.group(3)))
    if depth:
        raise SourceError(f"a {depth[-1]} block is never closed. Add a line that says: end")
    if not people:
        raise SourceError("the sequence diagram has no participants")

    idx = {p: i for i, p in enumerate(people)}
    plines = {p: label_lines(labels[p], 20) for p in people}
    pw = {p: max(96, max(text_width(t, SIZE, True) for t in plines[p]) + 30) for p in people}
    ph = max(42, max(len(v) for v in plines.values()) * LH + 22)
    gap = [max(150.0, (pw[people[i]] + pw[people[i + 1]]) / 2 + 36) for i in range(len(people) - 1)]
    tail = 0.0
    wants = []
    for ev in events:
        if ev[0] == "msg":
            a, b = idx[ev[1]], idx[ev[2]]
            need = max(text_width(t, 13) for t in wrap(ev[3], 44)) + 36
            if a == b:
                wants.append((a, a + 1, need + 60))
            else:
                wants.append((min(a, b), max(a, b), need))
        elif ev[0] == "note":
            need = max(text_width(t, SMALL) for t in wrap(ev[3], 30)) + 24
            ids = sorted(idx[p] for p in ev[2])
            if ev[1] == "right of":
                wants.append((ids[0], ids[0] + 1, need + 40))
            elif ev[1] == "left of" and ids[0] > 0:
                wants.append((ids[0] - 1, ids[0], need + 40))
    for a, b, need in sorted(wants, key=lambda w: w[1] - w[0]):
        if b >= len(people):
            tail = max(tail, need)
            continue
        have = sum(gap[a:b])
        if have < need:
            for k in range(a, b):
                gap[k] += (need - have) / (b - a)
    col, cur = {}, 0.0
    for i, p in enumerate(people):
        col[p] = cur
        cur += gap[i] if i < len(gap) else 0

    body, front, ext = [], [], [1e9, -1e9]

    def reach(*xs):
        ext[0], ext[1] = min(ext[0], *xs), max(ext[1], *xs)

    for p in people:
        reach(col[p] - pw[p] / 2, col[p] + pw[p] / 2)
    top = 0.0
    y = top + ph + 40
    frames, done, bars, active, last_y, count = [], [], [], {p: [] for p in people}, y, 0
    for ev in events:
        kind = ev[0]
        if kind == "msg":
            _, a, b, text, arrow, act = ev
            ll = wrap(text, 44) if text else []
            dashed = arrow.startswith("--") or arrow == "<<-->>"
            dash = ' stroke-dasharray="6 4"' if dashed else ""
            count += 1
            if a == b:
                x0 = col[a] + (5 if active[a] else 0)
                front.append(f'<path d="M{x0:.1f},{y:.1f} H{x0 + 38:.1f} V{y + 24:.1f} H{x0 + 9:.1f}" fill="none" stroke="{LINE}" stroke-width="1.4"{dash}/>'
                             + arrowhead(x0 + 1, y + 24, "left"))
                if ll:
                    front.append(text_block(ll, x0 + 48, y + 12, 13, anchor="start"))
                    reach(x0 + 48 + max(text_width(t, 13) for t in ll))
                for f in frames:
                    f["x0"], f["x1"] = min(f["x0"], x0 - 14), max(f["x1"], x0 + 60 + max((text_width(t, 13) for t in ll), default=0))
                last_y = y + 24
                if act == "+":
                    active[b].append(y)
                y += 24 + 46
                continue
            y += (len(ll) - 1) * 16 if ll else 0
            if act == "-" and active[a]:
                src_on = True
            else:
                src_on = bool(active[a])
            if act == "+":
                active[b].append(y)
            dst_on = bool(active[b])
            right = col[b] > col[a]
            xa = col[a] + (5 if src_on else 0) * (1 if right else -1)
            xb = col[b] - (5 if dst_on else 0) * (1 if right else -1)
            both = arrow.startswith("<<")
            head = "none" if arrow in ("->", "-->") else "cross" if arrow.endswith("x") else "open" if arrow.endswith(")") else "solid"
            end = xb - (7 if head == "solid" else 0) * (1 if right else -1)
            start = xa + (7 if both else 0) * (1 if right else -1)
            front.append(f'<line x1="{start:.1f}" y1="{y:.1f}" x2="{end:.1f}" y2="{y:.1f}" stroke="{LINE}" stroke-width="1.4"{dash}/>')
            if head == "solid":
                front.append(arrowhead(xb, y, "right" if right else "left"))
            elif head == "open":
                s_ = -1 if right else 1
                front.append(f'<polyline points="{xb + 9 * s_:.1f},{y - 5:.1f} {xb:.1f},{y:.1f} {xb + 9 * s_:.1f},{y + 5:.1f}" fill="none" stroke="{LINE}" stroke-width="1.4"/>')
            elif head == "cross":
                front.append(f'<path d="M{xb - 5:.1f},{y - 5:.1f} L{xb + 5:.1f},{y + 5:.1f} M{xb - 5:.1f},{y + 5:.1f} L{xb + 5:.1f},{y - 5:.1f}" stroke="{LINE}" stroke-width="1.6"/>')
            if both:
                front.append(arrowhead(xa, y, "left" if right else "right"))
            if ll:
                mid = (col[a] + col[b]) / 2
                lw = max(text_width(t, 13) for t in ll) + 10
                front.append(f'<rect x="{mid - lw / 2:.1f}" y="{y - 9 - len(ll) * 16:.1f}" width="{lw:.1f}" height="{len(ll) * 16 + 2:.1f}" fill="#FFFFFF"/>')
                front.append(text_block(ll, mid, y - 8 - (len(ll) * 16) / 2, 13, line_height=16 / 13))
            for f in frames:
                f["x0"], f["x1"] = min(f["x0"], col[a] - 14, col[b] - 14), max(f["x1"], col[a] + 14, col[b] + 14)
            if act == "-" and active[a]:
                bars.append((a, active[a].pop(), y))
            last_y = y
            y += 46
        elif kind == "note":
            _, placement, ids, text = ev
            ll = wrap(text, 30)
            w, h = max(text_width(t, SMALL) for t in ll) + 24, len(ll) * 16 + 14
            xs = sorted(col[p] for p in ids)
            if placement == "right of":
                x0 = xs[0] + 14
            elif placement == "left of":
                x0 = xs[0] - 14 - w
            else:
                w = max(w, xs[-1] - xs[0] + 60)
                x0 = (xs[0] + xs[-1]) / 2 - w / 2
            y0 = y - 22
            front.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{w:.1f}" height="{h:.1f}" rx="3" fill="#FFF7DB" stroke="#D9B63A" stroke-width="1.1"/>'
                         + text_block(ll, x0 + w / 2, y0 + h / 2, SMALL, line_height=16 / 12))
            reach(x0, x0 + w)
            for f in frames:
                f["x0"], f["x1"] = min(f["x0"], x0 - 8), max(f["x1"], x0 + w + 8)
            last_y = y0 + h
            y = y0 + h + 34
        elif kind == "open":
            frames.append({"kind": ev[1], "label": ev[2], "y0": y - 28, "x0": 1e9, "x1": -1e9, "split": []})
            y += 26
        elif kind == "else":
            if frames:
                frames[-1]["split"].append((y - 26, ev[1]))
            y += 22
        elif kind == "close":
            f = frames.pop()
            f["y1"] = y - 26
            if f["x0"] > f["x1"]:
                f["x0"], f["x1"] = col[people[0]] - 14, col[people[-1]] + 14
            f["x0"] -= 18
            f["x1"] += 18
            tab = text_width(f["kind"], 11, True) + 14
            f["x1"] = max(f["x1"], f["x0"] + tab + text_width(f["label"], SMALL) + 30)
            done.append(f)
            for outer in frames:
                outer["x0"], outer["x1"] = min(outer["x0"], f["x0"] + 6), max(outer["x1"], f["x1"] - 6)
            reach(f["x0"], f["x1"])
            y += 14
        elif kind == "activate":
            active[ev[1]].append(last_y)
        elif kind == "deactivate" and active[ev[1]]:
            bars.append((ev[1], active[ev[1]].pop(), last_y))
    for p in people:
        while active[p]:
            bars.append((p, active[p].pop(), last_y))
    bottom = y - 22
    mirror = count > 6
    parts = []
    for p in people:
        parts.append(f'<line x1="{col[p]:.1f}" y1="{top + ph:.1f}" x2="{col[p]:.1f}" y2="{bottom:.1f}" stroke="#9AA1AB" stroke-width="1.1" stroke-dasharray="4 4"/>')
    for f in done:
        if f["kind"] == "rect":
            parts.append(f'<rect x="{f["x0"]:.1f}" y="{f["y0"]:.1f}" width="{f["x1"] - f["x0"]:.1f}" height="{f["y1"] - f["y0"]:.1f}" rx="4" fill="#F6F7F9" stroke="none"/>')
            continue
        tab = text_width(f["kind"], 11, True) + 14
        parts.append(f'<rect x="{f["x0"]:.1f}" y="{f["y0"]:.1f}" width="{f["x1"] - f["x0"]:.1f}" height="{f["y1"] - f["y0"]:.1f}" rx="4" fill="none" stroke="#8A93A0" stroke-width="1.1"/>')
        front.append(f'<rect x="{f["x0"]:.1f}" y="{f["y0"]:.1f}" width="{tab:.1f}" height="19" rx="4" fill="#E9ECF0" stroke="#8A93A0" stroke-width="1.1"/>'
                     f'<text x="{f["x0"] + tab / 2:.1f}" y="{f["y0"] + 13.5:.1f}" text-anchor="middle" font-size="11" font-weight="bold" fill="{INK}">{esc(f["kind"])}</text>')
        if f["label"]:
            lw = text_width(f"[{f['label']}]", SMALL) + 8
            front.append(f'<rect x="{f["x0"] + tab + 4:.1f}" y="{f["y0"] + 2:.1f}" width="{lw:.1f}" height="16" fill="#FFFFFF"/>'
                         f'<text x="{f["x0"] + tab + 8:.1f}" y="{f["y0"] + 14:.1f}" font-size="{SMALL}" fill="{MUTED}">[{esc(f["label"])}]</text>')
        for sy, label in f["split"]:
            parts.append(f'<line x1="{f["x0"]:.1f}" y1="{sy:.1f}" x2="{f["x1"]:.1f}" y2="{sy:.1f}" stroke="#8A93A0" stroke-width="1.1" stroke-dasharray="5 4"/>')
            if label:
                lw = text_width(f"[{label}]", SMALL) + 8
                front.append(f'<rect x="{f["x0"] + 6:.1f}" y="{sy + 3:.1f}" width="{lw:.1f}" height="16" fill="#FFFFFF"/>'
                             f'<text x="{f["x0"] + 10:.1f}" y="{sy + 15:.1f}" font-size="{SMALL}" fill="{MUTED}">[{esc(label)}]</text>')
    for p, y0, y1 in bars:
        parts.append(f'<rect x="{col[p] - 5:.1f}" y="{y0:.1f}" width="10" height="{max(14, y1 - y0):.1f}" fill="#E8F1FC" stroke="{NAMED["blue"]}" stroke-width="1.1"/>')
    st = style_for(None, {})
    for p in people:
        for py in ([top, bottom] if mirror else [top]):
            rx = ph / 2 if kinds[p] == "actor" else 6
            parts.append(f'<rect x="{col[p] - pw[p] / 2:.1f}" y="{py:.1f}" width="{pw[p]:.1f}" height="{ph:.1f}" rx="{rx:.1f}" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="1.4"/>'
                         + text_block(plines[p], col[p], py + ph / 2, SIZE, weight="bold"))
    reach(ext[1] + tail * 0)
    height = (bottom + ph if mirror else bottom) + 20
    head = 46 if title else 0
    dx, dy = 20 - ext[0], 16 + head
    width = ext[1] - ext[0] + 40
    if title:
        width = max(width, text_width(title, 17, True) + 40)
    inner = "\n".join(parts + front)
    svg = (f'<text x="20" y="36" font-size="17" font-weight="bold" fill="{INK}">{esc(title)}</text>\n' if title else "") + \
          f'<g transform="translate({dx:.1f},{dy:.1f})">\n{inner}\n</g>'
    note = f"sequence diagram, {len(people)} participants, {count} messages"
    return document(width, height + dy + 4, svg, title or "Sequence diagram"), note, notes


def draw(text, title=None):
    """Mermaid-style source -> (svg, one-line description, warnings)."""
    front_title, lines = source_lines(text)
    title = title or front_title
    if not lines:
        raise SourceError("the source file is empty")
    kind = lines[0][1].split()[0]
    if kind in ("flowchart", "graph"):
        return draw_flow(lines, title)
    if kind == "sequenceDiagram":
        return draw_sequence(lines, title)
    for other in OTHER_KINDS:
        if kind.lower().startswith(other.lower()):
            raise SourceError(f"draw lays out flowcharts and sequence diagrams, not {kind}. Write a state diagram as a flowchart "
                              "(states as boxes, transitions as labelled arrows); draw other kinds by hand as SVG, then check and render.")
    raise SourceError(f'the first line must be "flowchart TD", "flowchart LR" or "sequenceDiagram"; it is "{lines[0][1][:40]}"')
