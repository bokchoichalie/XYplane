import math
import re
import struct
from pathlib import Path

from xyplane.io.table import values_from_cells
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet

MISSING = None
_MISSING_SENTINEL = -1.23456789e-300
_M64 = 2**64 - 1
MAX_ROWS = 10_000_000


class ProjectFileError(ValueError):
    pass


def import_opju(path, warnings=None):
    """Reads workbooks and graphs from an .opju file. Notes about skipped items are appended to `warnings`."""
    raw = Path(path).read_bytes()
    if raw[:5] == b"CPYA ":
        raise ProjectFileError("This file format is not supported.")
    if not is_project_archive(raw):
        raise ProjectFileError("Not an .opju project file")
    warnings = [] if warnings is None else warnings
    found, bad, ds_order = _datasets(raw)
    if not found:
        raise ProjectFileError("No readable workbook data. Projects with only matrices cannot be imported yet")
    warnings.extend(f"{n}: could not be read" for n in bad[:50])

    # Names are case-insensitive: a dataset name like A3Dhistogram_A must match the page name A3DHistogram.
    canon = {}
    for _, n in _pages(raw):
        canon.setdefault(n.lower(), n)

    def fix(k):
        return (canon.get(k[0].lower(), k[0]), k[1], k[2])

    found = {fix(k): v for k, v in found.items()}
    ds_order = [fix(k) for k in ds_order]
    cols = _columns(raw)
    ids = _id_map(raw, ds_order, cols)
    col_of = {ids[i]: c for i, c in cols.items() if i in ids}
    pnames = {short: (long, sheets) for _, short, long, sheets in _page_names(raw, {k[0] for k in ds_order})}
    rank = {k: c["pos"] for k, c in col_of.items()}

    books = {}
    for (bk, sh, col), vals in sorted(found.items(), key=lambda kv: rank.get(kv[0], 1 << 62)):
        if bk not in books:
            books[bk] = {"name": pnames.get(bk, ("", []))[0] or bk, "sheets": {}}
        snames = {num: nm for _, num, nm in pnames.get(bk, ("", []))[1]}
        sheet = books[bk]["sheets"].setdefault(sh, {"name": snames.get(sh) or f"Sheet{sh}", "cols": []})
        c = col_of.get((bk, sh, col))
        if c:
            long_name = c["long"]
            if long_name.startswith("?$OP:"):  # report-column label that cannot be resolved
                long_name = ""
            meta = {"name": col, "long": long_name, "unit": c["units"], "comments": c["comments"],
                    "role": _ROLES.get(c["des"], "Y")}
        else:
            meta = {"name": col, "long": "", "unit": "", "comments": "", "role": "X" if not sheet["cols"] else "Y"}
        vals = [MISSING if _is_cell_link(v) else v for v in vals]
        sheet["cols"].append((meta, vals))

    book_nodes, locate = [], {}
    for bk in dict.fromkeys(k[0] for k in ds_order):
        if bk not in books:
            continue
        b = books[bk]
        shown = [num for _, num, _ in pnames.get(bk, ("", []))[1]]
        nums = [n for n in dict.fromkeys(shown) if n in b["sheets"]]
        for n in sorted(x for x in b["sheets"] if x not in shown):
            nums.insert(next((i for i, m in enumerate(nums) if m > n), len(nums)), n)
        sheets = []
        for n in nums:
            s = b["sheets"][n]
            columns = [Column(m["name"], values_from_cells(v), long_name=m["long"], unit=m["unit"],
                              comments=m["comments"], role=m["role"]) for m, v in s["cols"]]
            sheets.append(Sheet(s["name"], columns))
            locate[(bk, n)] = (b["name"], s["name"], [m for m, _ in s["cols"]], columns)
        book_nodes.append(Book(b["name"], sheets))

    graph_nodes, skipped = [], 0
    for gname, plots, layers in _graphs(raw, set(books)):
        series = []
        for y, x, t, parent, layer, style in plots:
            if parent is not None:
                target = next((s for s in reversed(series) if s["_y"] == parent and "y_err" not in s), None)
                if target is not None and y in ids and parent in ids and ids[y][:2] == ids[parent][:2]:
                    target["y_err"] = ids[y][2]
                    ecol = _column_named(locate[ids[y][:2]][3], ids[y][2])
                    if ecol is not None:
                        target["y_err_id"] = ecol.id
                else:
                    skipped += 1
                continue
            if y not in ids or ids[y] not in found:
                skipped += 1
                continue
            bk, sh, ycol = ids[y]
            book_name, sheet_name, metas, columns = locate[(bk, sh)]
            if x in ids and ids[x][:2] == (bk, sh):
                xcol = ids[x][2]
            else:  # without an X reference the nearest X column to the left of Y applies
                names = [m["name"] for m in metas]
                left = [m for m in metas[:names.index(ycol)] if m["role"] == "X"] if ycol in names else []
                xcol = left[-1]["name"] if left else ""
            entry = {"book": book_name, "sheet": sheet_name, "x": xcol, "y": ycol,
                     "kind": _KINDS.get(t, "line+symbol"), "plot_type_id": t, "layer": layer,
                     "style": style, "_y": y}
            # Ids keep the series on these columns when another book has the same name.
            for key, name in (("y_id", ycol), ("x_id", xcol)):
                col = _column_named(columns, name)
                if col is not None:
                    entry[key] = col.id
            series.append(entry)
        long_name = pnames.get(gname, ("", []))[0]
        # The renderer draws layer 0 only, so a later layer is kept only when it can share the layer 0 axes.
        kept, refused = [], set()
        for s in series:
            if s["layer"] == 0 or _same_axes(layers, s["layer"]):
                s["layer"] = 0
                kept.append(s)
            else:
                refused.add(s["layer"])
        warnings.extend(f"Layer {n + 1} of graph {long_name or gname} was not imported." for n in sorted(refused))
        if not kept:
            continue
        for s in kept:
            del s["_y"]
        layer_settings = [layers[0] if layers else {}]
        graph_nodes.append(Graph(long_name or gname, {"short_name": gname, "series": kept, "layers": layer_settings}))
    if skipped:
        warnings.append(f"{skipped} graph plot(s) were omitted because their data could not be found")
    return Project(root=Folder("Project", book_nodes + graph_nodes))


def _column_named(columns, name):
    return next((c for c in columns if c.name == name), None)


def _same_axes(layers, n):
    """True when layer `n` has no axis ranges of its own or the same ones as layer 0."""
    if n >= len(layers) or not layers:
        return True
    base, other = layers[0], layers[n]
    return all(other.get(k) is None or other.get(k) == base.get(k)
               for ax in ("x", "y") for k in (f"{ax}_range", f"{ax}_scale"))


def is_project_archive(raw):
    return raw[:5] in (b"CPYUA", b"CPYA ")


_ROLES = {"X": "X", "Y": "Y", "Z": "Z", "E": "YErr", "L": "Label", "N": "Y"}


def _is_cell_link(v):
    # Report cells and embedded graphs store a link instead of a value.
    return isinstance(v, str) and v[:10].lower().startswith(("cell://", "graph://", "embedding:"))


def _leb(b, p):
    v = s = 0
    while True:
        x = b[p]
        p += 1
        v |= (x & 127) << s
        s += 7
        if x < 128:
            return v, p
        if s > 63:
            raise ProjectFileError("LEB128 too long")


def _fpc(b, p, n):
    if n > MAX_ROWS:
        raise ProjectFileError("too many rows")
    size = 4096
    mask = size - 1
    fcm = [0] * size
    dfcm = [0] * size
    h1 = h2 = last = 0
    out = []
    while len(out) < n:
        c = b[p]
        p += 1
        for nib in (c & 15, c >> 4):
            if len(out) >= n:
                break
            k = nib & 7
            ln = k if k < 4 else k + 1
            r = int.from_bytes(b[p:p + ln], "little")
            p += ln
            v = ((dfcm[h2] + last) & _M64 if nib & 8 else fcm[h1]) ^ r
            fcm[h1] = v
            h1 = ((h1 << 6) ^ (v >> 48)) & mask
            d = (v - last) & _M64
            dfcm[h2] = d
            h2 = ((h2 << 2) ^ (d >> 40)) & mask
            last = v
            out.append(struct.unpack("<d", v.to_bytes(8, "little"))[0])
    return out, p


def _single(b, p):
    c = b[p]
    p += 1
    if c == 0x64:
        return 0.0, p
    if c == 0x65:
        return MISSING, p
    if c < 17 or c > 80 or (c - 8) % 9:
        raise ProjectFileError(f"value code {c:#x}")
    n = (c - 8) // 9
    return struct.unpack("<d", bytes(8 - n) + b[p:p + n])[0], p + n


class _Ref(int):
    pass


def _numeric(b, q):
    ln = struct.unpack("<Q", b[q - 16:q - 8])[0]
    if ln > len(b) - q:
        raise ProjectFileError("bad length")
    end = q + 1 + ln
    if b[end - 2:end] == b"\xce\xfa":
        end -= 2
    _, p = _leb(b, q + 2)
    out = []
    inline = b[q + 1] == 5

    def special(p):
        n, p = _leb(b, p)
        if not inline:
            return _Ref(n), p
        if n > 1 << 20:
            raise ProjectFileError("text too long")
        return (b[p:p + n].decode("utf-8", "replace") if n else MISSING), p + n

    def pairs(p, n, mode):
        got = []
        while len(got) < n:
            z, p = _leb(b, p)
            k = (z >> 1) ^ -(z & 1)
            if k == 0:
                raise ProjectFileError("zero count")
            if mode == 1:
                if k > 0:
                    v, p = special(p)
                    got += [v] * k
                else:
                    for _ in range(-k):
                        v, p = special(p)
                        got.append(v)
            elif k > 0:
                v, p = _single(b, p)
                got += [v] * k
            elif b[p] == 0x0C:
                vals, p = _fpc(b, p + 1, -k)
                got += vals
            else:
                for _ in range(-k):
                    v, p = _single(b, p)
                    got.append(v)
            if len(got) > MAX_ROWS:
                raise ProjectFileError("too many rows")
        return got, p

    while p < end:
        t = b[p:p + 2]
        if t == b"\x00\x00":
            v, p = _single(b, p + 2)
            out.append(v)
        elif t == b"\x01\x00":
            v, p = special(p + 2)
            out.append(v)
        elif t == b"\xff\xff":
            n, p = _leb(b, p + 2)
            if b[p] not in (0, 1):
                raise ProjectFileError("block header")
            vals, p = pairs(p + 1, n, b[p])
            out += vals
        else:
            vals, p = pairs(p, 1, 0)
            out += vals
    if p != end:
        raise ProjectFileError("record size")
    return [MISSING if (v is None or v == _MISSING_SENTINEL or v != v) else v for v in out]


def _lz4(b, p, end, limit):
    out = bytearray()
    while p < end and len(out) < limit:
        tok = b[p]
        p += 1
        ll = tok >> 4
        if ll == 15:
            while p < end:
                x = b[p]
                p += 1
                ll += x
                if x != 255:
                    break
        out += b[p:p + ll]
        p += ll
        if p + 2 > end:
            break
        off = b[p] | b[p + 1] << 8
        p += 2
        if off == 0 or off > len(out):
            break
        ml = (tok & 15) + 4
        if tok & 15 == 15:
            while p < end:
                x = b[p]
                p += 1
                ml += x
                if x != 255:
                    break
        for _ in range(ml):
            out.append(out[-off])
    return bytes(out[:limit])


def _strings(raw, start, stop, refs):
    i = raw.find(b"#_MSER_STRINGS_PSET", start, stop)
    if i < 0:
        return {}
    h = i + 19
    if raw[h:h + 2] != b"\x05\x01":
        return {}
    cl, p = _leb(raw, h + 2)
    dl = struct.unpack("<I", raw[p + 1:p + 5])[0]
    if not 0 < dl <= 64 * 1024 * 1024:
        return {}
    d = _lz4(raw, p + 5, min(p + 5 + cl, len(raw)), dl)
    if len(d) < 24:
        return {}
    ln, cnt = struct.unpack("<II", d[16:24])
    out, pos = {}, 0
    for s in d[24:24 + ln].split(b"\x00")[:cnt]:
        out[pos + 1] = s.decode("utf-8", "replace")[:200]
        pos += len(s) + 1
    return out if all(r in out for r in refs) else {}


def _text(b, q):
    n, p = _leb(b, q + 2)
    if n > MAX_ROWS:
        raise ProjectFileError("too many rows")
    out = []
    for _ in range(n):
        k, p = _leb(b, p)
        out.append(b[p:p + k].decode("utf-8", "replace")[:200] if k else MISSING)
        p += k
    return out


def _rle(b, p, n):
    out = bytearray()
    while len(out) < n and p < len(b):
        c = b[p]
        p += 1
        if c < 0x80:
            out += b[p:p + c]
            p += c
        elif c < 0xC0:
            out += bytes(c - 0x80 + 3)
        else:
            out += bytes([b[p]]) * (c - 0xC0 + 3)
            p += 1
    return bytes(out), p


def _rle_exact(b, p, end):
    out = bytearray()
    while p < end:
        c = b[p]
        p += 1
        if c < 0x80:
            out += b[p:p + c]
            p += c
        elif c < 0xC0:
            out += bytes(c - 0x80 + 3)
        else:
            out += bytes([b[p]]) * (c - 0xC0 + 3)
            p += 1
    return bytes(out) if p == end else None


_COLREC = re.compile(rb"\x10(?=[\x80-\xbf]|\x01\x00\x00|\x01[\x80-\xbf])")
_SHORT_RE = re.compile(r"[A-Za-z][A-Za-z0-9]{0,24}")
_DES = {0: "Y", 1: "N", 2: "E", 3: "X", 4: "L", 5: "Z", 6: "N"}


def _label(raw, start, stop):
    for k in range(start, min(stop, len(raw) - 2)):
        ln = raw[k]
        if ln < 2 or k + 1 + ln >= len(raw) or raw[k + 1 + ln] != 0x0A:
            continue
        text = _rle_exact(raw, k + 1, k + 1 + ln)
        if (text and text.endswith(b"\x00") and b"\x00" not in text[:-1]
                and all(c >= 0x20 or c in (9, 10, 13) for c in text[:-1])):
            parts = text[:-1].decode("utf-8", "replace").split("\r\n")
            return (parts + ["", "", ""])[:3]
    return None


def _label_before(raw, end):
    for k in range(end - 1, max(1, end - 70000), -1):
        if not 0x80 <= raw[k - 1] <= 0xBF:
            continue
        try:
            n, q = _leb(raw, k)
        except (ProjectFileError, IndexError):
            continue
        if q + n == end and n >= 1 and raw[end - 1] == 0 and b"\x00" not in raw[q:end - 1]:
            t = raw[q:end - 1]
            if all(c >= 0x20 or c in (9, 10, 13) for c in t):
                return t.decode("utf-8", "replace").split("\r\n")[0][:200]
    return None


def _text_before(raw, end, nul):
    best = None
    for k in range(end - 1, max(0, end - 300), -1):
        if not 0x80 <= raw[k - 1] <= 0xBF:
            continue
        t = _rle_exact(raw, k, end)
        if t is None:
            continue
        if nul:
            if not t.endswith(b"\x00") or b"\x00" in t[:-1]:
                continue
            t = t[:-1]
        if t and all(c >= 0x20 for c in t):
            best = t
        elif not t and nul and best is None:
            best = b""
    return best.decode("utf-8", "replace")[:200] if best is not None else None


_SHEET_MARK = b"\x7b\x14\xae\x47\xe1\x7a\xb4\x3f"
_SHEET_NAME = re.compile(rb"[\x80-\xbf]([\x01-\x7f])")
_PAGE_STORE = re.compile(rb"\x00\x0a(?:[\x80-\xff][\x00-\x7f]|[\x00-\x7f])\x01[\x03-\x20][A-Za-z_]")


def _sheets(raw, start, end):
    out = []
    p = start
    while True:
        p = raw.find(_SHEET_MARK, p + 1, end)
        if p < 0:
            break
        ks = [m.start() + 2 for m in re.finditer(rb"\xc0\xff[\x80-\xbf]\x01\x06", raw[max(0, p - 30):p])]
        if not ks:
            continue
        k = max(0, p - 30) + ks[-1]
        d, _ = _rle(raw, k + 3, 8)
        if len(d) < 8 or any(d[:3]) or any(d[4:7]):
            continue
        name = None
        for m in _SHEET_NAME.finditer(raw, p + 8, min(p + 80, end)):
            n = m.group(1)[0]
            s = raw[m.end():m.end() + n]
            if len(s) == n and all(c >= 0x20 for c in s) and raw[m.end() + n:m.end() + n + 1] == b"\x0a":
                name = s.decode("utf-8", "replace")[:100]
                break
        # The same marker appears in other objects; a real sheet header always has a name, and each sheet counts once.
        if name is not None and all(num != d[3] + 1 for _, num, _ in out):
            out.append((p, d[3] + 1, name))
    return out


def _columns(raw):
    recs = []
    for m in _COLREC.finditer(raw):
        d, _ = _rle(raw, m.end(), 46)
        if raw[m.end():m.end() + 3] == b"\x01\x00\x00":
            h, _ = _rle(raw, m.end() + 6, 40)
            d = bytes(3) + raw[m.end() + 3:m.end() + 6] + h
        elif raw[m.end()] == 0x01:
            h, _ = _rle(raw, m.end() + 1, 45)
            d = b"\x01" + h
        if len(d) < 18 or d[0] > 1 or any(d[1:3]) or d[5] >= 0x80:
            continue
        head = d[6:]
        if head[10] > 6:
            continue
        name = head[11:].split(b"\x00")[0].decode("ascii", "replace")
        if not _SHORT_RE.fullmatch(name):
            continue
        recs.append((m, d[3] | d[4] << 8, head, name))
    out = {}
    for i, (m, idx, head, name) in enumerate(recs):
        stop = recs[i + 1][0].start() if i + 1 < len(recs) else m.end() + 600
        lab = _label(raw, m.end() + 20, min(stop, m.end() + 600)) or ["", "", ""]
        out[idx] = {"des": _DES.get(head[10], "Y"), "short": name, "long": lab[0][:200], "units": lab[1][:200],
                    "comments": lab[2][:2000], "pos": m.start()}
    return out


def _id_map(raw, order, cols):
    books = {k[0] for k in order}
    # Minigraph pages can sit inside a workbook page, so only workbook pages count.
    pages = [(p, n) for p, n in _pages(raw) if n in books]
    keys = set(order)
    heads = {n: _sheets(raw, p, next((q for q, _ in pages if q > p), len(raw))) for p, n in pages}
    used, out = set(), {}
    for idx, c in sorted(cols.items(), key=lambda kv: kv[1]["pos"]):
        pg = [n for p, n in pages if p < c["pos"]]
        if not pg:
            continue
        sh = [num for hp, num, _ in heads.get(pg[-1], []) if hp < c["pos"]]
        cand = sorted((k for k in keys if k[0] == pg[-1] and k[2] == c["short"] and k not in used
                       and (not sh or k[1] == sh[-1])), key=lambda k: k[1])
        if cand:
            out[idx] = cand[0]
            used.add(cand[0])
    if not out:
        return {i: k for i, k in enumerate(order, 1)}
    rest = [k for k in order if k not in used]
    for i, k in enumerate(order, 1):
        if i not in out and k in rest:
            out[i] = k
    return out


def _page_names(raw, books=None):
    pages = _pages(raw)
    out = []
    for i, (pos, short) in enumerate(pages):
        if short.startswith("sparkline"):
            continue
        if books and short in books:
            nxt = next((p for p, n in pages[i + 1:] if n in books), len(raw))
        else:
            nxt = next((p for p, n in pages[i + 1:] if not n.startswith("sparkline")), len(raw))
        sm = _PAGE_STORE.search(raw, pos, min(nxt, pos + 4000))
        long = (_label_before(raw, sm.start() + 1) or _text_before(raw, sm.start() + 1, True)) if sm else None
        out.append((pos, short, long or "", _sheets(raw, pos, nxt)))
    return out


_NAME = re.compile(rb"([A-Za-z][A-Za-z0-9']{0,40})_([A-Za-z][A-Za-z0-9]{0,8})(?:@(\d{1,3}))?")


def _datasets(raw):
    found, bad, order = {}, [], []
    recs = {}
    names = [m for m in _NAME.finditer(raw) if m.start() > 0 and raw[m.start() - 1] == len(m.group())]
    for i, m in enumerate(names):
        stop = names[i + 1].start() if i + 1 < len(names) else len(raw)
        # A record starts with 0a 05 or 0a 04 and is preceded by an 18 00.. header; hashes and string tables can contain 0a 05 by chance.
        q = next((c.start() for c in re.finditer(rb"\x0a[\x04\x05]", raw[m.end():min(stop, m.end() + 200)])
                  if raw[m.end() + c.start() - 24:m.end() + c.start() - 16] == b"\x18" + bytes(7)), None)
        if q is None:
            continue
        q += m.end()
        key = (m.group(1).decode(), int(m.group(3) or 1), m.group(2).decode())
        # A run of 3 or more equal characters in the name is stored as a repeat, so the name continues after it.
        if raw[m.end()] >= 0xC0:
            full, _ = _rle(raw, m.start() - 1, 64)
            fm = _NAME.match(full)
            if fm and len(fm.group()) > len(m.group()):
                key = (fm.group(1).decode(), int(fm.group(3) or 1), fm.group(2).decode())
        recs.setdefault(q, key)
    # A repeat inside the book name splits the name before "_", so such records are recovered from the record header.
    for hm in re.finditer(rb"\x18\x00\x00\x00\x00\x00\x00\x00", raw):
        q = hm.start() + 24
        if q in recs or raw[q:q + 1] != b"\x0a" or raw[q + 1:q + 2] not in (b"\x04", b"\x05"):
            continue
        best = None
        for k in range(max(0, hm.start() - 80), hm.start()):
            if raw[k] >= 0x80 or not chr(raw[k + 1]).isalpha():
                continue
            d, _ = _rle(raw, k, 70)
            fm = _NAME.match(d)
            if fm and fm.end() < len(d) and not (chr(d[fm.end()]).isalnum() or d[fm.end()] in b"_@'"):
                if best is None or len(fm.group()) > len(best.group()):
                    best = fm
        if best:
            recs[q] = (best.group(1).decode(), int(best.group(3) or 1), best.group(2).decode())
    qs = sorted(recs)
    for i, q in enumerate(qs):
        key = recs[q]
        stop = qs[i + 1] if i + 1 < len(qs) else len(raw)
        order.append(key)
        try:
            vals = _text(raw, q) if raw[q - 16:q] == b"\x22" * 16 else _numeric(raw, q)
        except (ProjectFileError, IndexError, ValueError, struct.error):
            bad.append("%s_%s@%d" % (key[0], key[2], key[1]))
            continue
        if any(type(v) is _Ref for v in vals):
            table = _strings(raw, q, stop, {int(v) for v in vals if type(v) is _Ref and v})
            vals = [table.get(int(v), MISSING) if type(v) is _Ref else v for v in vals]
        while vals and vals[-1] is MISSING:
            vals.pop()
        found[key] = vals
    return found, bad, order


_PAGE = re.compile(rb"(?:(?<=\x0a\x80)|(?<=\x0a\x00\x80)|(?<=\x40\x80))(?:[\x80-\xff][\x00-\x7f]|[\x00-\x7f])"
                   rb"([\x03-\x1b])\x00\x00([A-Za-z0-9][A-Za-z0-9'\-]{0,24})[\x80-\xff]")
_PAGE_NAME = re.compile(rb"[A-Za-z0-9][A-Za-z0-9'\-]{0,24}")


def _pages(raw):
    out = []
    for m in _PAGE.finditer(raw):
        name = m.group(2)
        if raw[m.end() - 1] >= 0xC0:
            if m.group(1)[0] != len(name) + 2 or raw[m.end() - 1] > 0xC5:
                continue
            d, _ = _rle(raw, m.start(1), 40)
            nm = _PAGE_NAME.match(d, 2)
            if not (d[:2] == b"\x00\x00" and nm):
                continue
            name = nm.group()
        elif m.group(1)[0] != len(name) + 2:
            continue
        out.append((m.start(), name.decode()))
    return out


_PLOT = re.compile(rb"\x01\x01\x01(?=[\x80-\xbf])")
_KINDS = {200: "line", 201: "symbol", 202: "line+symbol", 203: "column", 204: "area", 206: "box", 213: "column",
          214: "area", 215: "bar", 216: "bar", 219: "hist", 193: "symbol", 194: "symbol", 247: "symbol", 248: "symbol"}
_COLOR_TABLE = ["#000000", "#FF0000", "#00FF00", "#0000FF", "#00FFFF", "#FF00FF", "#FFFF00", "#808000", "#000080",
                "#800080", "#800000", "#008000", "#008080", "#0000A0", "#FF8000", "#8000FF", "#FF0080", "#FFFFFF",
                "#C0C0C0", "#808080", "#FFFF80", "#80FFFF", "#FF80FF", "#404040"]
_MARKER_TABLE = {1: "square", 2: "circle", 3: "triangle_up", 4: "triangle_down", 5: "diamond", 6: "plus", 7: "cross",
                 8: "asterisk", 9: "hline", 10: "vline", 15: "triangle_left", 16: "triangle_right", 17: "hexagon",
                 18: "star", 19: "pentagon", 20: "ball"}
_DASH_TABLE = ["solid", "dash", "dot", "dashdot", "dashdotdot", "shortdash", "shortdot", "shortdashdot"]


def _color(v):
    # 0x01515151 means automatic and 0xfffffff7 means follow the line color; neither has a fixed value.
    if v in (0x01515151, 0xFFFFFFF7):
        return None
    if v >> 24 == 1:
        return "#%02X%02X%02X" % (v & 255, (v >> 8) & 255, (v >> 16) & 255)
    return _COLOR_TABLE[v] if v < len(_COLOR_TABLE) else None


def _plot_record(raw, pos):
    d, _ = _rle(raw, pos, 366)
    if len(d) < 365 or any(d[:3]):
        return None

    def u16(o):
        return d[o] | d[o + 1] << 8

    def u32(o):
        return int.from_bytes(d[o:o + 4], "little")

    y, xr, t = u16(3), u16(34), u16(75)
    err = d[36] == 0x30 or t in (231, 233)
    if not y or not (err or 100 <= t <= 1000):
        return None
    st = {}
    if d[17] < len(_DASH_TABLE):
        st["dash"] = _DASH_TABLE[d[17]]
    if 0 < u16(20) <= 50000:
        st["linewidth"] = round(u16(20) / 500, 3)
    if d[22] in _MARKER_TABLE:
        st["marker"] = _MARKER_TABLE[d[22]]
    if 0 < u16(24) <= 50000:
        st["markersize"] = round(u16(24) / 500, 3)
    line_color, edge_color = _color(u32(361)), _color(u32(305))
    if line_color:
        st["color"] = line_color
    if edge_color and edge_color != line_color:
        st["marker_color"] = edge_color
    if t in (203, 213, 215, 216) and d[196] == 1:
        st["color"] = "#%02X%02X%02X" % (d[193], d[194], d[195])
        st.pop("marker_color", None)
    return {"y": y, "x": xr if d[36] != 0x20 and xr else None, "err": err, "type": t, "style": st}


_SCALE = re.compile(rb"\x0a\x00?\x80[\x00-\xff]\x01\x03\x00\x00[\x00-\xff]")


def _scale(raw, start, end):
    ms = list(_SCALE.finditer(raw, start, end))
    if not ms:
        return None
    d, _ = _rle(raw, ms[-1].end(), 100)
    if len(d) < 96:
        return None

    def f(o):
        return struct.unpack("<d", d[o:o + 8])[0]

    sc = {"x": (f(12), f(20), f(28), d[52]), "y": (f(55), f(63), f(71), d[95])}
    for lo, hi, inc, _ in sc.values():
        if not (all(map(math.isfinite, (lo, hi, inc))) and lo < hi and abs(lo) < 1e300 and abs(hi) < 1e300):
            return None
    return sc


def _layer_settings(sc):
    if not sc:
        return {}
    out = {}
    for ax in ("x", "y"):
        lo, hi, inc, typ = sc[ax]
        out[f"{ax}_range"] = [lo, hi]
        out[f"{ax}_scale"] = "log10" if typ == 8 else "linear"
        if typ != 8 and inc > 0:
            out[f"{ax}_step"] = inc
    return out


def _graphs(raw, book_names):
    """[(page name, [(Y id, X id, plot type, parent Y id of an error bar, layer, style)], [layer settings])]"""
    pages = _pages(raw)
    out, layers = {}, {}
    for m in _PLOT.finditer(raw):
        pg = [(p, n) for p, n in pages if p < m.start()]
        if not pg or pg[-1][1] in book_names:
            continue
        start, gname = pg[-1]
        if gname.startswith("sparkline"):
            continue
        layer = max(raw.count(b"_cart_object", start, m.start()) - 1, 0)
        if gname not in layers:
            nxt = min([p for p, _ in pages if p > start] + [len(raw)])
            carts = [start + i.start() for i in re.finditer(rb"_cart_object", raw[start:nxt])]
            layers[gname] = [_layer_settings(_scale(raw, carts[k - 1] if k else start, c)) for k, c in enumerate(carts)]
        if not layers[gname]:
            continue
        r = _plot_record(raw, m.end())
        if r is None:
            continue
        if r["err"]:
            out.setdefault(gname, []).append((r["y"], None, None, r["x"], layer, {}))
        else:
            out.setdefault(gname, []).append((r["y"], r["x"], r["type"], None, layer, r["style"]))
    return [(g, plots, layers.get(g, [])) for g, plots in out.items()]
