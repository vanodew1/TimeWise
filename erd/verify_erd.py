"""Checks that the TimeWise ERD, the SQL schema, the schema diagram and the report all describe the same database.

Run: python3 -I erd/verify_erd.py          (exit 0 = everything agrees, 1 = findings printed)

Every element is checked, not a sample: every entity, attribute, relationship and line in
diagrams/erd.drawio, every table, column and foreign key in prototype/PROTOTYPE_schema.sql,
every row of the relation list in report.tex, and the transcription of diagrams/schema.png below.
The ERD-to-table mapping follows the Elmasri & Navathe rules the course uses.
"""
import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent

# ---------------------------------------------------------------- the mapping (the part a human decides)

# ERD entity -> SQL table. USER is a reserved word in SQL Server, so it becomes AppUser.
TABLE = {
    "USER": "AppUser", "VERIFICATION_CODE": "VerificationCode", "DELEGATION": "Delegation",
    "NOTIFICATION": "Notification", "CATEGORY": "Category", "CALENDAR_ITEM": "CalendarItem",
    "TIME_BLOCK": "TimeBlock", "EVENT": "Event", "TASK": "Task", "EVENT_SERIES": "EventSeries",
    "WEEKDAY": "Weekday", "SYSTEM_SETTINGS": "SystemSettings", "HABIT": "Habit", "HABIT_LOG": "HabitLog",
}

# 1:N and 1:1 relationships -> the foreign key that implements them, on the N (or dependent) side.
# Keyed by (diamond label, the two entities), because REPEATS ON, ABOUT and IS A each appear twice.
FK_REL = {
    ("OWNS", "CALENDAR_ITEM", "USER"): ("CalendarItem", "owner_id"),
    ("CREATES", "CALENDAR_ITEM", "USER"): ("CalendarItem", "created_by"),
    ("LAST EDITS", "CALENDAR_ITEM", "USER"): ("CalendarItem", "last_edited_by"),
    ("CLASSIFIES", "CALENDAR_ITEM", "CATEGORY"): ("CalendarItem", "category_id"),
    ("OCCUPIES", "CALENDAR_ITEM", "TIME_BLOCK"): ("TimeBlock", "item_id"),
    ("IS A", "CALENDAR_ITEM", "EVENT"): ("Event", "item_id"),
    ("IS A", "CALENDAR_ITEM", "TASK"): ("Task", "item_id"),
    ("GENERATES", "EVENT", "EVENT_SERIES"): ("Event", "series_id"),
    ("SETS UP", "EVENT_SERIES", "USER"): ("EventSeries", "owner_id"),
    ("TRACKS", "HABIT", "USER"): ("Habit", "owner_id"),
    ("LOGGED", "HABIT", "HABIT_LOG"): ("HabitLog", "habit_id"),
    ("RECEIVES CODE", "USER", "VERIFICATION_CODE"): ("VerificationCode", "user_id"),
    ("REQUESTS", "DELEGATION", "USER"): ("Delegation", "delegate_id"),
    ("GRANTS", "DELEGATION", "USER"): ("Delegation", "owner_id"),
    ("NOTIFIES", "NOTIFICATION", "USER"): ("Notification", "recipient_id"),
    ("ABOUT", "DELEGATION", "NOTIFICATION"): ("Notification", "delegation_id"),
    ("ABOUT", "CALENDAR_ITEM", "NOTIFICATION"): ("Notification", "item_id"),
}

# M:N relationships -> junction table. SystemDayOff has no settings_id column because
# SystemSettings always has exactly one row (CHECK settings_id = 1); that is the one allowed gap.
MN_REL = {
    ("REPEATS ON", "EVENT_SERIES", "WEEKDAY"): ("SeriesDay", {"series_id", "day_id"}),
    ("REPEATS ON", "HABIT", "WEEKDAY"): ("HabitDay", {"habit_id", "day_id"}),
    ("TAKES OFF", "USER", "WEEKDAY"): ("UserDayOff", {"user_id", "day_id"}),
    ("DEFAULT OFF", "SYSTEM_SETTINGS", "WEEKDAY"): ("SystemDayOff", {"day_id"}),
}

# Composite attributes are flattened into their parts; derived attributes are not stored.
COMPOSITE = {"work_prefs"}

# diagrams/schema.png is an image, so it is transcribed here (table: columns in order, PK columns, FKs).
# Re-transcribe this block whenever the image is replaced.
SCHEMA_PNG = {
    "SystemDayOff": (["day_id"], {"day_id"}),
    "UserDayOff": (["user_id", "day_id"], {"user_id", "day_id"}),
    "VerificationCode": (["code_id", "user_id", "code", "purpose", "created_at", "expires_at", "used_at"], {"code_id"}),
    "AppUser": (["user_id", "full_name", "email", "password_hash", "role", "status", "created_at", "work_start",
                 "work_end", "buffer_minutes", "custom_days_off"], {"user_id"}),
    "Notification": (["notification_id", "recipient_id", "type", "message", "item_id", "delegation_id", "is_read",
                      "created_at"], {"notification_id"}),
    "SeriesDay": (["series_id", "day_id"], {"series_id", "day_id"}),
    "Weekday": (["day_id", "day_name"], {"day_id"}),
    "Delegation": (["delegation_id", "owner_id", "delegate_id", "permission", "status", "message", "requested_at",
                    "responded_at", "ended_at"], {"delegation_id"}),
    "SystemSettings": (["settings_id", "work_start", "work_end", "buffer_minutes"], {"settings_id"}),
    "TimeBlock": (["item_id", "block_no", "start_at", "end_at", "is_completed"], {"item_id", "block_no"}),
    "CalendarItem": (["item_id", "owner_id", "created_by", "last_edited_by", "category_id", "title", "item_type",
                      "created_at", "updated_at"], {"item_id"}),
    "Category": (["category_id", "name", "color", "is_active"], {"category_id"}),
    "EventSeries": (["series_id", "owner_id", "frequency", "start_date", "end_date", "start_time", "end_time"],
                    {"series_id"}),
    "Task": (["item_id", "deadline", "duration_minutes", "priority", "status"], {"item_id"}),
    "Event": (["item_id", "location", "series_id", "is_detached"], {"item_id"}),
    "HabitDay": (["habit_id", "day_id"], {"habit_id", "day_id"}),
    "HabitLog": (["habit_id", "log_date", "logged_at"], {"habit_id", "log_date"}),
    "Habit": (["habit_id", "owner_id", "title", "frequency", "target_amount", "target_unit", "start_time",
               "duration_minutes", "is_active"], {"habit_id"}),
}
SCHEMA_PNG_FKS = {
    ("UserDayOff", "user_id", "AppUser"), ("UserDayOff", "day_id", "Weekday"), ("SystemDayOff", "day_id", "Weekday"),
    ("SeriesDay", "series_id", "EventSeries"), ("SeriesDay", "day_id", "Weekday"), ("HabitDay", "habit_id", "Habit"),
    ("HabitDay", "day_id", "Weekday"), ("HabitLog", "habit_id", "Habit"), ("VerificationCode", "user_id", "AppUser"),
    ("Notification", "recipient_id", "AppUser"), ("Notification", "item_id", "CalendarItem"),
    ("Notification", "delegation_id", "Delegation"), ("Delegation", "owner_id", "AppUser"),
    ("Delegation", "delegate_id", "AppUser"), ("CalendarItem", "owner_id", "AppUser"),
    ("CalendarItem", "created_by", "AppUser"), ("CalendarItem", "last_edited_by", "AppUser"),
    ("CalendarItem", "category_id", "Category"), ("TimeBlock", "item_id", "CalendarItem"),
    ("Task", "item_id", "CalendarItem"), ("Event", "item_id", "CalendarItem"), ("Event", "series_id", "EventSeries"),
    ("EventSeries", "owner_id", "AppUser"), ("Habit", "owner_id", "AppUser"),
}

# ---------------------------------------------------------------- readers


def read_sql(path):
    """table -> {cols: [names], notnull: set, pk: set, fks: {col: table}}"""
    out = {}
    for name, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", Path(path).read_text(), re.S):
        t = out[name] = {"cols": [], "notnull": set(), "pk": set(), "fks": {}}
        for line in body.split("\n"):
            line = line.strip()
            m = re.match(r"([a-z_]+)\s+(INTEGER|TEXT|REAL)\b(.*)", line)
            if m:
                col, rest = m[1], m[3]
                t["cols"].append(col)
                if "NOT NULL" in rest or "PRIMARY KEY" in rest:
                    t["notnull"].add(col)
                if "PRIMARY KEY" in rest:
                    t["pk"].add(col)
                r = re.search(r"REFERENCES (\w+)\(", rest)
                if r:
                    t["fks"][col] = r[1]
            m = re.match(r"PRIMARY KEY \(([^)]*)\)", line)
            if m:
                t["pk"] = {c.strip() for c in m[1].split(",")}
                t["notnull"] |= t["pk"]
    return out


def read_drawio(path):
    root = ET.parse(path).getroot()
    model = root.find(".//mxGraphModel")
    cells = {c.get("id"): c for c in root.iter("mxCell")}
    label = lambda c: re.sub(r"<.*?>", "", (c.get("value") or "").replace("<br>", " ")).strip()

    def kind(c):
        st = c.get("style") or ""
        if st.startswith("text;"):
            return "text"
        if "triangle" in st:
            return "triangle"
        if "aspect=fixed" in st and st.startswith("ellipse"):
            return "circle"
        if "rhombus" in st:
            return "idrel" if "double=1" in st else "rel"
        if st.startswith("ellipse"):
            if "dashed=1" in st:
                return "derived"
            if "fontStyle=4" in st:
                return "key"
            if "dashed;" in (c.get("value") or ""):
                return "partial"
            return "attr"
        if "shape=ext" in st and "double=1" in st:
            return "weak"
        return "entity"

    shapes = {i: {"kind": kind(c), "label": label(c), "cell": c}
              for i, c in cells.items() if c.get("vertex") and c.get("parent") == "1"}
    edges = []
    for c in cells.values():
        if not c.get("edge"):
            continue
        labels = [(label(x), x) for x in cells.values() if x.get("parent") == c.get("id")]
        edges.append({"src": c.get("source"), "dst": c.get("target"), "total": "shape=link" in (c.get("style") or ""),
                      "labels": labels, "cell": c})
    return model, shapes, edges


def read_report(path):
    rows = {}
    text = Path(path).read_text().replace("\\_", "_")
    for t, cols in re.findall(r"^\\item (\w+)\((.*)\)\s*$", text, re.M):
        rows[t] = [c.replace("(PK)", "").strip() for c in cols.split(",")], \
                  {c.replace("(PK)", "").strip() for c in cols.split(",") if "(PK)" in c}
    return rows, text


# ---------------------------------------------------------------- checks


def box(cell):
    g = cell.find("mxGeometry")
    return [float(g.get(k)) for k in ("x", "y", "width", "height")]


def check(drawio, sql_path, report_path, erd_pdf):
    bad = []
    sql = read_sql(sql_path)
    model, shapes, edges = read_drawio(drawio)
    rows, report_text = read_report(report_path)
    ents = {i: s for i, s in shapes.items() if s["kind"] in ("entity", "weak")}
    rels = {i: s for i, s in shapes.items() if s["kind"] in ("rel", "idrel")}
    attrs = {i: s for i, s in shapes.items() if s["kind"] in ("key", "partial", "attr", "derived")}
    nbr = {i: [] for i in shapes}
    for e in edges:
        nbr[e["src"]].append((e["dst"], e))
        nbr[e["dst"]].append((e["src"], e))

    # --- Chen notation only, as agreed: no ISA triangle, no specialization circle, no loose text, no role names
    for i, s in shapes.items():
        if s["kind"] in ("text", "triangle", "circle"):
            bad.append(f"ERD style: '{s['label']}' is a {s['kind']}; only rectangles, diamonds and ovals are allowed")
    for e in edges:
        for text, cell in e["labels"]:
            if text not in ("1", "N", "M"):
                bad.append(f"ERD style: line label '{text}' is not a cardinality (1, N or M); role names were removed")
            if "labelBackgroundColor=#ffffff" not in (cell.get("style") or ""):
                bad.append(f"ERD style: label '{text}' has no white background, so the line runs through it")
    if model.get("background") != "#ffffff":
        bad.append("ERD style: the diagram background is not white, so it shows through in see-through viewers")

    # --- everything is connected
    for i, s in shapes.items():
        if not nbr[i]:
            bad.append(f"ERD wiring: '{s['label']}' has no line")
    for i, s in attrs.items():
        owners = [o for o, _ in nbr[i] if shapes[o]["kind"] in ("entity", "weak") or shapes[o]["label"] in COMPOSITE]
        if len(owners) != 1:
            bad.append(f"ERD wiring: attribute '{s['label']}' is attached to {len(owners)} entities, expected 1")
    for i, s in rels.items():
        ends = [o for o, _ in nbr[i] if o in ents]
        if len(ends) != 2:
            bad.append(f"ERD wiring: relationship '{s['label']}' connects {len(ends)} entities, expected 2")
        for o, e in nbr[i]:
            if o in ents and [t for t, _ in e["labels"]] == []:
                bad.append(f"ERD wiring: line {s['label']}--{shapes[o]['label']} has no cardinality")

    # --- no line passes through a shape it is not attached to
    for e in edges:
        (x1, y1, w1, h1), (x2, y2, w2, h2) = box(shapes[e["src"]]["cell"]), box(shapes[e["dst"]]["cell"])
        a, b = (x1 + w1 / 2, y1 + h1 / 2), (x2 + w2 / 2, y2 + h2 / 2)
        for i, s in shapes.items():
            if i in (e["src"], e["dst"]):
                continue
            x, y, w, h = box(s["cell"])
            if any(x + 4 < a[0] + (b[0] - a[0]) * k / 100 < x + w - 4 and y + 4 < a[1] + (b[1] - a[1]) * k / 100 < y + h - 4
                   for k in range(1, 100)):
                bad.append(f"ERD layout: line {shapes[e['src']]['label']}--{shapes[e['dst']]['label']} crosses '{s['label']}'")

    # --- entities -> tables, attributes -> columns, keys -> primary keys
    names = {s["label"] for s in ents.values()}
    for missing in sorted(set(TABLE) - names):
        bad.append(f"ERD vs SQL: entity {missing} is missing from the ERD")
    for extra in sorted(names - set(TABLE)):
        bad.append(f"ERD vs SQL: ERD entity {extra} has no table mapping")
    fk_cols = {}  # table -> set of columns that come from relationships
    for i, s in ents.items():
        table = TABLE.get(s["label"])
        if table not in sql:
            bad.append(f"ERD vs SQL: table {table} for {s['label']} is not in the SQL")
            continue
        stored, keys, partial = set(), set(), set()
        for o, _ in nbr[i]:
            a = shapes[o]
            if a["kind"] == "derived":
                continue
            if a["label"] in COMPOSITE:
                stored |= {shapes[p]["label"] for p, _ in nbr[o] if p != i}
            elif a["kind"] in ("attr", "key", "partial"):
                stored.add(a["label"])
                if a["kind"] == "key":
                    keys.add(a["label"])
                if a["kind"] == "partial":
                    partial.add(a["label"])
        cols = set(sql[table]["cols"])
        for c in sorted(stored - cols):
            bad.append(f"ERD vs SQL: {s['label']}.{c} has no column in {table}")
        if s["kind"] == "entity" and not keys:
            bad.append(f"ERD notation: strong entity {s['label']} has no underlined key attribute")
        if s["kind"] == "weak":
            if not partial:
                bad.append(f"ERD notation: weak entity {s['label']} has no partial key")
            if not any(shapes[o]["kind"] == "idrel" and e["total"] for o, e in nbr[i]):
                bad.append(f"ERD notation: weak entity {s['label']} is not joined to an identifying relationship by a double line")
        expected_pk = keys | partial
        if not expected_pk <= sql[table]["pk"]:
            bad.append(f"ERD vs SQL: key {sorted(expected_pk)} of {s['label']} is not the primary key of {table} {sorted(sql[table]['pk'])}")
        fk_cols[table] = cols - stored

    # --- relationships -> foreign keys and junction tables, participation -> NOT NULL
    seen_fk, seen_mn = set(), set()
    for i, s in rels.items():
        ends = [(shapes[o]["label"], e) for o, e in nbr[i] if o in ents]
        if len(ends) != 2:
            continue
        key = (s["label"], *sorted(n for n, _ in ends))
        cards = {n: (e["labels"][0][0] if e["labels"] else "") for n, e in ends}
        if key in FK_REL:
            table, col = FK_REL[key]
            seen_fk.add(key)
            child = next(n for n, _ in ends if TABLE[n] == table)
            parent = next(n for n, _ in ends if n != child)
            child_edge = next(e for n, e in ends if n == child)
            if cards[parent] != "1":
                bad.append(f"ERD vs SQL: {s['label']} should have 1 on the {parent} side (it becomes FK {table}.{col})")
            if col not in sql[table]["fks"] or sql[table]["fks"][col] != TABLE[parent]:
                bad.append(f"ERD vs SQL: {s['label']} needs FK {table}.{col} -> {TABLE[parent]}, the SQL has none")
            total = child_edge["total"]
            if total != (col in sql[table]["notnull"]):
                want = "a double line (NOT NULL in SQL)" if col in sql[table]["notnull"] else "a single line (column allows NULL)"
                bad.append(f"ERD vs SQL: {s['label']} on the {child} side should be {want}")
        elif key in MN_REL:
            table, cols = MN_REL[key]
            seen_mn.add(key)
            if sorted(cards.values()) != ["M", "N"]:
                bad.append(f"ERD notation: M:N relationship {s['label']} ({' / '.join(key[1:])}) should be labelled M and N")
            if table not in sql or set(sql[table]["cols"]) != cols or sql[table]["pk"] != cols:
                bad.append(f"ERD vs SQL: {s['label']} ({' / '.join(key[1:])}) needs junction table {table}{sorted(cols)}")
        else:
            bad.append(f"ERD vs SQL: relationship {s['label']} between {key[1]} and {key[2]} has no mapping in verify_erd.py")
    for k in sorted(set(FK_REL) - seen_fk):
        bad.append(f"ERD vs SQL: relationship {k[0]} ({k[1]} / {k[2]}) is missing from the ERD")
    for k in sorted(set(MN_REL) - seen_mn):
        bad.append(f"ERD vs SQL: relationship {k[0]} ({k[1]} / {k[2]}) is missing from the ERD")

    # every SQL foreign key is explained by exactly one relationship
    explained = {v for v in FK_REL.values()} | {(t, c) for t, cs in MN_REL.values() for c in cs}
    for t, d in sql.items():
        for col, ref in d["fks"].items():
            if (t, col) not in explained:
                bad.append(f"SQL vs ERD: FK {t}.{col} -> {ref} has no relationship in the ERD")
    # every column is either an ERD attribute or a relationship FK
    for t, d in sql.items():
        if t in fk_cols:
            for col in sorted(fk_cols[t] - {c for (tt, c) in explained if tt == t}):
                bad.append(f"SQL vs ERD: column {t}.{col} is neither an ERD attribute nor a relationship key")

    # --- the schema image and the report list agree with the SQL
    for t in sorted(set(sql) | set(SCHEMA_PNG)):
        if t not in SCHEMA_PNG:
            bad.append(f"schema.png: table {t} is missing")
        elif t not in sql:
            bad.append(f"schema.png: table {t} is not in the SQL")
        else:
            cols, pk = SCHEMA_PNG[t]
            if cols != sql[t]["cols"]:
                bad.append(f"schema.png: {t} columns {cols} differ from the SQL {sql[t]['cols']}")
            if pk != sql[t]["pk"]:
                bad.append(f"schema.png: {t} primary key {sorted(pk)} differs from the SQL {sorted(sql[t]['pk'])}")
    sql_fks = {(t, c, r) for t, d in sql.items() for c, r in d["fks"].items()}
    for f in sorted(sql_fks ^ SCHEMA_PNG_FKS):
        bad.append(f"schema.png: arrow {f[0]}.{f[1]} -> {f[2]} is {'missing from the image' if f in sql_fks else 'not in the SQL'}")
    for t in sorted(set(sql) | set(rows)):
        if t not in rows:
            bad.append(f"report.tex: relation {t} is missing from the relation list")
        elif t not in sql:
            bad.append(f"report.tex: relation {t} is not in the SQL")
        elif rows[t] != (sql[t]["cols"], sql[t]["pk"]):
            bad.append(f"report.tex: {t}{rows[t][0]} differs from the SQL {sql[t]['cols']} (PK {sorted(sql[t]['pk'])})")
    for word in ("ISA", "triangle", "specialization", "specialisation", "subtype"):
        if re.search(rf"\b{word}\b", report_text, re.I):
            bad.append(f"report.tex: mentions '{word}', but the ERD uses plain IS A relationships")

    # --- the exported PDF is not older than the diagram
    if erd_pdf and Path(erd_pdf).stat().st_mtime < Path(drawio).stat().st_mtime:
        bad.append("diagrams/erd.pdf is older than erd.drawio; run `make` to re-export it")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--drawio", default=HERE / "diagrams/erd.drawio")
    ap.add_argument("--sql", default=HERE / "prototype/PROTOTYPE_schema.sql")
    ap.add_argument("--report", default=HERE / "report.tex")
    ap.add_argument("--erd-pdf", default=HERE / "diagrams/erd.pdf")
    a = ap.parse_args()
    bad = check(a.drawio, a.sql, a.report, a.erd_pdf)
    for b in bad:
        print("FAIL", b)
    print(f"{len(bad)} finding(s)" if bad else "OK: ERD, SQL schema, schema.png and report agree")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
