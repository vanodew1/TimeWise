"""Proves verify_erd.py catches mistakes: applies every kind of edit to every element, one at a time.

Run: python3 -I erd/test_verify_erd.py      (exit 0 = every broken copy was caught)

Each broken copy changes one thing in one file (the ERD, the SQL, the report, the schema image or a
PDF timestamp). The check must report at least one finding for it. The real files must report none.
"""
import os
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import verify_erd  # noqa: E402

LABEL = lambda c: re.sub(r"<.*?>", "", (c.get("value") or "").replace("<br>", " ")).strip()


class Workspace:
    """A copy of the four inputs laid out like the repo's erd/ and app/ui/, so the check finds the screens, schema.png and the PDFs."""

    def __init__(self, root):
        self.root = Path(root) / "erd"
        (self.root / "diagrams").mkdir(parents=True)
        (self.root / "prototype").mkdir()
        (Path(root) / "app").mkdir()
        os.symlink(HERE.parent / "app" / "ui", Path(root) / "app" / "ui")
        for rel in ("diagrams/erd.drawio", "diagrams/schema.png", "prototype/PROTOTYPE_schema.sql", "report.tex"):
            shutil.copyfile(HERE / rel, self.root / rel)
        self.originals = {rel: (self.root / rel).read_bytes() for rel in
                          ("diagrams/erd.drawio", "diagrams/schema.png", "prototype/PROTOTYPE_schema.sql", "report.tex")}
        for rel in ("diagrams/erd.pdf", "ERD_Group_6.pdf"):
            shutil.copyfile(HERE / rel, self.root / rel)
        self.reset()

    def reset(self):
        for rel, data in self.originals.items():
            (self.root / rel).write_bytes(data)
        # sources at t=100, ERD export at t=200, final PDF at t=300
        for rel in self.originals:
            os.utime(self.root / rel, (100, 100))
        os.utime(self.root / "diagrams/erd.pdf", (200, 200))
        os.utime(self.root / "ERD_Group_6.pdf", (300, 300))

    def run(self):
        r = self.root
        return verify_erd.check(r / "diagrams/erd.drawio", r / "prototype/PROTOTYPE_schema.sql", r / "report.tex",
                                r / "diagrams/erd.pdf")

    def write(self, rel, text):
        (self.root / rel).write_text(text)
        os.utime(self.root / rel, (100, 100))


# ---------------------------------------------------------------- ERD edits


def erd_mutants(xml):
    base = ET.fromstring(xml)
    ids = [c.get("id") for c in base.iter("mxCell")]

    def mutant(fn):
        root = ET.fromstring(xml)
        g = root.find(".//root")
        cells = {c.get("id"): c for c in g.findall("mxCell")}
        if fn(root, g, cells) is False:
            return None
        return ET.tostring(root, encoding="unicode")

    def kind(c):
        st = c.get("style") or ""
        if st.startswith("edgeLabel"):
            return "label"
        if c.get("edge"):
            return "edge"
        if "rhombus" in st:
            return "rel"
        if st.startswith("ellipse"):
            return "attr"
        return "entity"

    def remove(g, cells, i):
        gone = {i} | {c.get("id") for c in cells.values() if i in (c.get("source"), c.get("target"))}
        gone |= {c.get("id") for c in cells.values() if c.get("parent") in gone}
        for c in list(g.findall("mxCell")):
            if c.get("id") in gone:
                g.remove(c)

    kinds = {c.get("id"): kind(c) for c in base.iter("mxCell") if c.get("parent") not in (None, "0")}
    vertices = [i for i, k in kinds.items() if k in ("entity", "rel", "attr")]
    entities = [i for i, k in kinds.items() if k == "entity"]
    edges = [i for i, k in kinds.items() if k == "edge"]
    labels = [i for i, k in kinds.items() if k == "label"]
    bcells = {c.get("id"): c for c in base.iter("mxCell")}
    name = lambda i: LABEL(bcells[i]) or i
    ends = lambda e: (bcells[e].get("source"), bcells[e].get("target"))

    for i in vertices:
        yield "ERD: delete shape", name(i), mutant(lambda r, g, c: remove(g, c, i))
        yield "ERD: rename shape", name(i), mutant(lambda r, g, c: c[i].set("value", (c[i].get("value") or "") + "x"))
    for e in edges:
        a, b = ends(e)
        desc = f"{name(a)}--{name(b)}"
        yield "ERD: delete line", desc, mutant(lambda r, g, c: remove(g, c, e))
        if "rel" in (kinds[a], kinds[b]):
            def flip(r, g, c):
                st = c[e].get("style")
                c[e].set("style", st.replace("shape=link;", "endArrow=none;") if "shape=link" in st else "shape=link;" + st)
            yield "ERD: flip single/double line", desc, mutant(flip)
        # reconnect the entity end of the line to a different entity
        ent_end = "source" if kinds[a] == "entity" else "target" if kinds[b] == "entity" else None
        if ent_end:
            for other in entities:
                if other not in (a, b):
                    yield "ERD: reconnect line to another entity", f"{desc} -> {name(other)}", \
                        mutant(lambda r, g, c, o=other, k=ent_end: c[e].set(k, o))
        # put a cardinality label on every attribute line
        if "attr" in (kinds[a], kinds[b]):
            def card_on_attr(r, g, c):
                v = ET.SubElement(g, "mxCell", id="zl", value="1", style="edgeLabel;html=1;labelBackgroundColor=#ffffff;",
                                  vertex="1", connectable="0", parent=e)
                ET.SubElement(v, "mxGeometry", relative="1", **{"as": "geometry"})
            yield "ERD: cardinality on an attribute line", desc, mutant(card_on_attr)
    for lab in labels:
        desc = f"label '{name(lab)}' on {'--'.join(name(x) for x in ends(bcells[lab].get('parent')))}"
        for v in ("1", "N", "M"):
            if v != LABEL(bcells[lab]):
                yield "ERD: change cardinality", f"{desc} -> {v}", mutant(lambda r, g, c, v=v: c[lab].set("value", v))
        yield "ERD: delete cardinality", desc, mutant(lambda r, g, c: g.remove(c[lab]))
        yield "ERD: label without white background", desc, mutant(
            lambda r, g, c: c[lab].set("style", c[lab].get("style").replace("labelBackgroundColor=#ffffff;", "")))
    for i in vertices:
        st = bcells[i].get("style")
        toggles = []
        if kinds[i] == "entity":
            toggles.append(("weak <-> strong entity", st.replace("shape=ext;margin=3;double=1;", "") if "shape=ext" in st
                            else "shape=ext;margin=3;double=1;" + st))
        if kinds[i] == "rel":
            toggles.append(("identifying <-> plain diamond", st.replace("double=1;", "") if "double=1" in st
                            else st.replace("shape=rhombus;", "shape=rhombus;double=1;")))
        if kinds[i] == "attr":
            toggles.append(("key <-> plain attribute", st.replace("fontStyle=4;", "") if "fontStyle=4" in st else st + "fontStyle=4;"))
            toggles.append(("derived <-> stored attribute", st.replace("dashed=1;", "") if "dashed=1" in st else st + "dashed=1;"))
        for what, new in toggles:
            yield f"ERD: {what}", name(i), mutant(lambda r, g, c, new=new: c[i].set("style", new))
        if "dashed;" in (bcells[i].get("value") or ""):
            yield "ERD: partial key -> plain attribute", name(i), mutant(lambda r, g, c: c[i].set("value", name(i)))
    # move each attribute oval onto a line it is not attached to
    def geo(c):
        g = c.find("mxGeometry")
        return [float(g.get(k)) for k in ("x", "y", "width", "height")]
    for i in [v for v in vertices if kinds[v] == "attr"]:
        far = next(e for e in edges if i not in ends(e) and all(kinds[x] == "entity" for x in ends(e)) is False)
        (ax, ay, aw, ah), (bx, by, bw, bh) = geo(bcells[ends(far)[0]]), geo(bcells[ends(far)[1]])
        mx, my = (ax + aw / 2 + bx + bw / 2) / 2, (ay + ah / 2 + by + bh / 2) / 2

        def move(r, g, c, mx=mx, my=my):
            gg = c[i].find("mxGeometry")
            gg.set("x", str(mx - float(gg.get("width")) / 2))
            gg.set("y", str(my - float(gg.get("height")) / 2))
        yield "ERD: oval moved onto a line", f"{name(i)} onto {'--'.join(name(x) for x in ends(far))}", mutant(move)

    rels = [i for i, k in kinds.items() if k == "rel"]
    for d in rels:
        lab_ids = [x for x in labels if d in ends(bcells[x].get("parent"))]
        # swapping M and N on an M:N relationship means the same thing, so only 1:N ones are swapped
        if len(lab_ids) == 2 and {LABEL(bcells[x]) for x in lab_ids} == {"1", "N"}:
            def swap(r, g, c, l=lab_ids):
                v0, v1 = c[l[0]].get("value"), c[l[1]].get("value")
                c[l[0]].set("value", v1)
                c[l[1]].set("value", v0)
            yield "ERD: swap the two cardinalities", name(d), mutant(swap)
        for other in {name(x) for x in rels} - {name(d)}:
            yield "ERD: rename diamond to another relationship", f"{name(d)} -> {other}", \
                mutant(lambda r, g, c, o=other: c[d].set("value", o))

    def link(x, y):
        def fn(r, g, c):
            e = ET.SubElement(g, "mxCell", id="zx", style="endArrow=none;", edge="1", parent="1", source=x, target=y)
            ET.SubElement(e, "mxGeometry", relative="1", **{"as": "geometry"})
        return fn
    for x, y in zip(entities, entities[1:]):
        yield "ERD: line straight between two entities", f"{name(x)}--{name(y)}", mutant(link(x, y))
    attrs_only = [v for v in vertices if kinds[v] == "attr"]
    for x, y in zip(attrs_only, attrs_only[1:]):
        if not ({name(x), name(y)} & {"work_prefs"}):
            yield "ERD: line between two ovals", f"{name(x)}--{name(y)}", mutant(link(x, y))

    def add(style, value, edge_to=None):
        def fn(r, g, c):
            v = ET.SubElement(g, "mxCell", id="zz", value=value, style=style, vertex="1", parent="1")
            ET.SubElement(v, "mxGeometry", x="5000", y="5000", width="60", height="40", **{"as": "geometry"})
            if edge_to:
                e = ET.SubElement(g, "mxCell", id="zze", style="endArrow=none;", edge="1", parent="1", source="zz", target=edge_to)
                ET.SubElement(e, "mxGeometry", relative="1", **{"as": "geometry"})
        return fn
    yield "ERD: extra shape", "floating text box", mutant(add("text;html=1;", "owner"))
    yield "ERD: extra shape", "ISA triangle", mutant(add("triangle;direction=north;", "ISA", entities[0]))
    yield "ERD: extra shape", "specialization circle", mutant(add("ellipse;aspect=fixed;", "d", entities[0]))
    yield "ERD: extra shape", "duplicate entity box", mutant(add("whiteSpace=wrap;html=1;fontStyle=1;", name(entities[0])))
    for lab in labels[:1]:
        def role(r, g, c):
            v = ET.SubElement(g, "mxCell", id="zr", value="owner", style=c[lab].get("style"), vertex="1",
                              connectable="0", parent=c[lab].get("parent"))
            ET.SubElement(v, "mxGeometry", relative="1", **{"as": "geometry"})
        yield "ERD: extra shape", "role name on a line", mutant(role)
    yield "ERD: background", "not white", mutant(lambda r, g, c: r.find(".//mxGraphModel").attrib.pop("background"))


# ---------------------------------------------------------------- SQL edits


def sql_mutants(sql):
    tables = list(re.finditer(r"CREATE TABLE (\w+) \((.*?)\n\);", sql, re.S))
    names = [m[1] for m in tables]
    for m in tables:
        t, body, start = m[1], m[2], m.start(2)
        lines = body.split("\n")
        col_lines = [(k, l) for k, l in enumerate(lines) if re.match(r"\s+[a-z_]+\s+(INTEGER|TEXT|REAL)\b", l)]
        # columns in a composite primary key are NOT NULL whatever the column says, so toggling it changes nothing
        composite_pk = {c.strip() for pk in re.findall(r"PRIMARY KEY \(([^)]*)\)", body) for c in pk.split(",")}

        def rebuild(new_lines):
            return sql[:start] + "\n".join(new_lines) + sql[m.end(2):]
        for k, l in col_lines:
            col = l.split()[0]
            fk = "REFERENCES" in l
            others = lines[:k] + lines[k + 1:]
            if k == len(lines) - 1 or all(not x.strip() or x.strip().startswith("--") for x in lines[k + 1:]):
                prev = max(j for j, _ in col_lines if j < k) if any(j < k for j, _ in col_lines) else None
                if prev is not None:
                    others[prev] = others[prev].rstrip().rstrip(",")
            yield "SQL: delete column", f"{t}.{col}", rebuild(others)
            ty = l.split()[1]
            new_ty = "TEXT" if ty == "INTEGER" else "INTEGER"
            yield "SQL: change column type", f"{t}.{col} {ty}->{new_ty}", rebuild(lines[:k] + [l.replace(ty, new_ty, 1)] + lines[k + 1:])
            yield "SQL: rename column", f"{t}.{col}", rebuild(lines[:k] + [l.replace(col, col + "x", 1)] + lines[k + 1:])
            if fk:
                yield "SQL: drop REFERENCES", f"{t}.{col}", rebuild(lines[:k] + [re.sub(r" REFERENCES \w+\(\w+\)", "", l)] + lines[k + 1:])
                ref = re.search(r"REFERENCES (\w+)\(", l)[1]
                other = next(n for n in names if n not in (ref, t) and n in ("Category", "Weekday", "Habit"))
                yield "SQL: REFERENCES another table", f"{t}.{col} -> {other}", rebuild(lines[:k] + [l.replace(f"REFERENCES {ref}", f"REFERENCES {other}")] + lines[k + 1:])
                flipped = l.replace(" NOT NULL", "") if "NOT NULL" in l else l.replace(col + " ", col + " ", 1).replace("INTEGER", "INTEGER NOT NULL", 1)
                if "PRIMARY KEY" not in l and col not in composite_pk and flipped != l:
                    yield "SQL: toggle NOT NULL on a foreign key", f"{t}.{col}", rebuild(lines[:k] + [flipped] + lines[k + 1:])
                if "UNIQUE" not in l and "PRIMARY KEY" not in l:
                    yield "SQL: make a foreign key UNIQUE", f"{t}.{col}", rebuild(lines[:k] + [l.replace("INTEGER", "INTEGER UNIQUE", 1)] + lines[k + 1:])
            if "PRIMARY KEY" in l:
                yield "SQL: drop inline PRIMARY KEY", f"{t}.{col}", rebuild(lines[:k] + [l.replace(" PRIMARY KEY", "")] + lines[k + 1:])
        # add a column
        yield "SQL: add column", f"{t}.notes", rebuild([lines[0], "  notes TEXT,"] + lines[1:])
        # composite primary key: drop one column from it
        for k, l in enumerate(lines):
            pk = re.match(r"(\s+)PRIMARY KEY \(([^)]*)\)(.*)", l)
            if pk:
                cols = [c.strip() for c in pk[2].split(",")]
                for c in cols:
                    rest = ", ".join(x for x in cols if x != c)
                    yield "SQL: drop a column from a composite PRIMARY KEY", f"{t}({c})", rebuild(
                        lines[:k] + [f"{pk[1]}PRIMARY KEY ({rest}){pk[3]}"] + lines[k + 1:])
        # swap the first two columns
        if len(col_lines) > 1:
            (k1, l1), (k2, l2) = col_lines[0], col_lines[1]
            sw = list(lines)
            sw[k1], sw[k2] = l2.rstrip(",") + ("," if l1.rstrip().endswith(",") else ""), l1.rstrip(",") + ("," if l2.rstrip().endswith(",") else "")
            yield "SQL: swap column order", t, rebuild(sw)
        yield "SQL: delete table", t, sql[:m.start()] + sql[m.end() + 1:]


# ---------------------------------------------------------------- report edits


def report_mutants(tex):
    for m in re.finditer(r"^\\item (\w+)\((.*)\)\s*$", tex, re.M):
        t, cols = m[1], [c.strip() for c in m[2].split(",")]
        row = lambda cs: tex[:m.start()] + f"\\item {t}({', '.join(cs)})" + tex[m.end():]
        for k, c in enumerate(cols):
            yield "report: drop column from relation list", f"{t}.{c}", row(cols[:k] + cols[k + 1:])
            yield "report: rename column in relation list", f"{t}.{c}", row(cols[:k] + [c.replace("(PK)", "") + "x" + ("(PK)" if "(PK)" in c else "")] + cols[k + 1:])
            yield "report: toggle (PK)", f"{t}.{c}", row(cols[:k] + [c.replace("(PK)", "") if "(PK)" in c else c + "(PK)"] + cols[k + 1:])
        yield "report: delete relation row", t, tex[:m.start()] + tex[m.end() + 1:]
    body_start = tex.index("\\begin{document}")
    seen = set()
    for m in re.finditer(r"\b[A-Z][a-z]+(?:[A-Z][a-z]*)+\b|\b[a-z]+(?:\\_[a-z]+)+\b", tex[body_start:]):
        w = m[0]
        if w in seen or w in ("TimeWise", "PyQt", "CamelCase"):
            continue
        a = body_start + m.start()
        if tex[:a].endswith("\\shot{") or tex[:a].endswith("\\item "):
            continue
        seen.add(w)
        yield "report: misspell a table or column in the text", w, tex[:a] + w + "x" + tex[a + len(w):]
    for m in re.finditer(r"\bthe ((?:(?!the\b)[a-z]+ ){0,5}?(?!the\b)[a-z]+) tables?\b", tex):
        yield "report: misspell a table named in plain words", m[0], tex[:m.start(1)] + m[1] + "x" + tex[m.end(1):]
    m = re.search(r"Time block and habit log are weak entities", tex)
    yield "report: wrong weak entities", "user instead of habit log", tex[:m.start()] + "Time block and user are weak entities" + tex[m.end():]
    yield "report: mention ISA", "ISA", tex.replace("5. Consistency justification}", "5. Consistency justification}\nThe ISA link joins events.", 1)


# ---------------------------------------------------------------- run


def main():
    with tempfile.TemporaryDirectory() as tmp:
        ws = Workspace(tmp)
        baseline = ws.run()
        if baseline:
            print("The real files already have findings, fix those first:")
            for b in baseline:
                print("  ", b)
            return 1
        cases = []
        for op, what, text in erd_mutants(ws.originals["diagrams/erd.drawio"].decode()):
            cases.append((op, what, "diagrams/erd.drawio", text))
        for op, what, text in sql_mutants(ws.originals["prototype/PROTOTYPE_schema.sql"].decode()):
            cases.append((op, what, "prototype/PROTOTYPE_schema.sql", text))
        for op, what, text in report_mutants(ws.originals["report.tex"].decode()):
            cases.append((op, what, "report.tex", text))
        caught, missed = Counter(), []
        for op, what, rel, text in cases:
            if text is None:
                continue
            if text == ws.originals[rel].decode():
                missed.append((op, what + " (the edit did not apply; update test_verify_erd.py)"))
                continue
            ws.reset()
            ws.write(rel, text)
            if ws.run():
                caught[op] += 1
            else:
                missed.append((op, what))
        for op, what, fn in [
            ("other: schema.png replaced", "one byte changed", lambda: (ws.root / "diagrams/schema.png").write_bytes(ws.originals["diagrams/schema.png"] + b"\0")),
            ("other: ERD PDF older than the diagram", "erd.pdf", lambda: os.utime(ws.root / "diagrams/erd.pdf", (50, 50))),
            ("other: final PDF older than the report", "ERD_Group_6.pdf", lambda: os.utime(ws.root / "ERD_Group_6.pdf", (150, 150))),
        ]:
            ws.reset()
            fn()
            (caught.__setitem__(op, caught[op] + 1) if ws.run() else missed.append((op, what)))
        ws.reset()
        after = ws.run()

    width = max(len(op) for op in list(caught) + [m[0] for m in missed])
    for op in sorted(set(caught) | {m[0] for m in missed}):
        n_miss = sum(1 for m in missed if m[0] == op)
        print(f"{op:<{width}}  caught {caught[op]:>4}" + (f"   MISSED {n_miss}" if n_miss else ""))
    total = sum(caught.values()) + len(missed)
    print(f"\n{sum(caught.values())} of {total} broken copies caught")
    for op, what in missed:
        print(f"MISSED  {op}: {what}")
    if after:
        print("The real files report findings after the run; the workspace was not restored")
    return 1 if missed or after else 0


if __name__ == "__main__":
    sys.exit(main())
