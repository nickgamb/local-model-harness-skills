"""PDF work on a machine that is not a Mac. Uses the PyMuPDF package.

On a Mac the scripts use the PDF engine built into macOS and never load this.
The functions here answer the same requests in the same shape.
"""
import os

NEEDS = ("PDF work on this machine needs the PyMuPDF package, which is not installed for this Python. "
         "Tell the user (the command is: python -m pip install pymupdf). Do not install it yourself.")


class PdfError(Exception):
    pass


def engine():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        try:
            import fitz
            return fitz
        except ImportError:
            raise PdfError(NEEDS)


def _open(fz, path):
    try:
        doc = fz.open(path)
    except Exception:
        raise PdfError(f"cannot open {path} as a PDF")
    if not doc.is_pdf:
        raise PdfError(f"cannot open {path} as a PDF")
    if doc.needs_pass:
        raise PdfError(f"{path} is password-protected")
    return doc


def _save(doc, out):
    doc.save(out, garbage=3, deflate=True)
    return doc.page_count


def _widgets(doc):
    """Yield (page number, form field) one at a time. A field only works while its
    page object is alive, so use each as it comes; do not collect them in a list."""
    for i in range(doc.page_count):
        page = doc[i]
        for w in (page.widgets() or ()):
            yield i + 1, w


def _kind(w):
    return {"Text": "text", "CheckBox": "checkbox", "RadioButton": "radio", "ComboBox": "choice", "ListBox": "choice",
            "Signature": "signature"}.get(w.field_type_string, "button")


def _on(w):
    v = w.field_value
    return bool(v) and str(v) not in ("Off", "False", "0")


def _describe(pair):
    page, w = pair
    kind, o = _kind(w), {"page": page, "name": w.field_name}
    o["type"] = kind
    if kind in ("checkbox", "radio"):
        state = w.on_state()
        o["on"], o["on_value"] = _on(w), (str(state) if state not in (None, True) else "Yes")
    elif kind == "choice":
        o["value"] = w.field_value or ""
        o["choices"] = [c[1] if isinstance(c, (list, tuple)) else c for c in (w.choice_values or [])]
    elif kind == "text":
        o["value"] = w.field_value or ""
    return o


def text(path, out, first, last):
    """Write the text of pages first..last to out. -> (pages in file, first, last, pages with no text)."""
    fz = engine()
    doc = _open(fz, path)
    n = doc.page_count
    first, last = max(1, first), min(n, last)
    parts, empty = [], 0
    for i in range(first - 1, last):
        t = doc[i].get_text("text")
        if len("".join(t.split())) < 20:
            empty += 1
        parts.append(f"\n\n===== page {i + 1} of {n} =====\n{t}")
    with open(out, "w", encoding="utf-8") as f:
        f.write("".join(parts))
    return n, first, last, empty


def work(job):
    fz = engine()
    cmd = job["cmd"]
    if cmd == "info":
        doc = _open(fz, job["input"])
        box = doc[0].rect if doc.page_count else None
        return {"pages": doc.page_count, "fields": sum(1 for _ in _widgets(doc)), "encrypted": bool(doc.is_encrypted),
                "width_pt": round(box.width) if box else None, "height_pt": round(box.height) if box else None}
    if cmd == "merge":
        out = fz.open()
        for p in job["inputs"]:
            out.insert_pdf(_open(fz, p))
        return {"pages": _save(out, job["out"])}
    if cmd == "pages":
        doc, out = _open(fz, job["input"]), fz.open()
        for p in job["keep"]:
            if p < 1 or p > doc.page_count:
                raise PdfError(f"page {p} is not in the file, which has {doc.page_count} pages")
            out.insert_pdf(doc, from_page=p - 1, to_page=p - 1)
        return {"pages": _save(out, job["out"]), "source_pages": doc.page_count}
    if cmd == "rotate":
        doc, n = _open(fz, job["input"]), 0
        for i, page in enumerate(doc):
            if job.get("pages") and (i + 1) not in job["pages"]:
                continue
            page.set_rotation((page.rotation + job["by"]) % 360)
            n += 1
        return {"pages": _save(doc, job["out"]), "rotated": n}
    if cmd == "images":
        out = fz.open()
        for p in job["inputs"]:
            try:
                img = fz.open(p)
                out.insert_pdf(fz.open("pdf", img.convert_to_pdf()))
            except Exception:
                raise PdfError(f"{p} is not an image this machine can read")
        return {"pages": _save(out, job["out"])}
    if cmd == "fields":
        doc = _open(fz, job["input"])
        return {"fields": [_describe(x) for x in _widgets(doc)]}
    if cmd == "fill":
        doc = _open(fz, job["input"])
        data, used, changed = job["data"], set(), 0
        for _, w in _widgets(doc):
            name = w.field_name
            if name is None or name not in data:
                continue
            v, kind = data[name], _kind(w)
            used.add(name)
            if kind == "signature":
                raise PdfError(f"field {name} is a signature; it has to be signed by a person")
            if kind == "radio":
                w.field_value = str(v) == str(w.on_state())
            elif kind == "checkbox":
                w.field_value = v is True or str(v).lower() in ("true", "yes", "on", "1", "x")
            else:
                w.field_value = "" if v is None else str(v)
            w.update()
            changed += 1
        missing = [k for k in data if k not in used]
        if missing:
            raise PdfError("no field named: " + ", ".join(missing) + '. Run "fields" to see the names.')
        return {"pages": _save(doc, job["out"]), "filled": len(used), "widgets": changed}
    if cmd == "render":
        doc = _open(fz, job["input"])
        if job["page"] < 1 or job["page"] > doc.page_count:
            raise PdfError(f"page {job['page']} is not in the file, which has {doc.page_count} pages")
        page = doc[job["page"] - 1]
        zoom = job["width"] / page.rect.width
        pix = page.get_pixmap(matrix=fz.Matrix(zoom, zoom), alpha=False)
        pix.save(job["out"])
        return {"pages": doc.page_count, "width": pix.width, "height": pix.height}
    raise PdfError("unknown command " + cmd)
