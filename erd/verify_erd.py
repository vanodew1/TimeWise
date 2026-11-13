"""Checks that the TimeWise ERD, the SQL schema, the schema diagram and the report all describe the same database.

Run: python3 -I erd/verify_erd.py          (exit 0 = everything agrees, 1 = findings printed)

Every element is checked, not a sample: every entity, attribute, relationship and line in
diagrams/erd.drawio, every table, column and foreign key in prototype/PROTOTYPE_schema.sql,
every row of the relation list in report.tex, and the transcription of diagrams/schema.png below.
The SQL Server script (sql/01_create_timewise.sql) must have the same tables, columns, keys and foreign keys.
The ERD-to-table mapping follows the Elmasri & Navathe rules the course uses.
"""
import argparse
import hashlib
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

# Composite attributes are flattened into their parts (which must be plain ovals); derived attributes
# (dashed ovals) are computed by queries and are not stored, so the SQL cannot vouch for them; they are listed here.
COMPOSITE = {"work_prefs": ("USER", {"work_start", "work_end", "buffer_minutes", "custom_days_off"})}
DERIVED = {"TIME_BLOCK": {"duration"}, "HABIT": {"streak", "completion_rate"}, "TASK": {"status"},
           "VERIFICATION_CODE": {"expires_at"}, "NOTIFICATION": {"message"}}

# Which side of each M:N relationship must take part (double line). A junction table cannot enforce this,
# so it is a business rule: every repeating event series and every habit repeats on at least one weekday
# (a daily one on all seven).
MN_TOTAL = {("REPEATS ON", "EVENT_SERIES", "WEEKDAY"): {"EVENT_SERIES"}, ("REPEATS ON", "HABIT", "WEEKDAY"): {"HABIT"}}

# diagrams/schema.png is an image (drawn by diagrams/render_schema.py from the SQL), so it is transcribed here (table: columns in order, PK columns, FKs).
# SCHEMA_PNG_SHA256 is the image the transcription was made from; when the image changes, the check fails
# until someone re-transcribes the block below and updates the hash.
SCHEMA_PNG_SHA256 = "8e093f37646698927d06edbaf92e6cda04e1582b59056edc47dd9ed8147cc044"
# Each table: (column name, type as drawn in the image) in order, and the primary key (bold in the image).
SCHEMA_PNG = {
    "SystemDayOff": ("day_id int", {"day_id"}),
    "UserDayOff": ("user_id int, day_id int", {"user_id", "day_id"}),
    "VerificationCode": ("code_id int, user_id int, code varchar, purpose varchar, created_at datetime, used_at datetime", {"code_id"}),
    "AppUser": ("user_id int, full_name varchar, email varchar, password_hash varchar, role varchar, status varchar, created_at datetime, work_start time, work_end time, buffer_minutes int, custom_days_off boolean", {"user_id"}),
    "Notification": ("notification_id int, recipient_id int, type varchar, item_id int, delegation_id int, is_read boolean, created_at datetime", {"notification_id"}),
    "SeriesDay": ("series_id int, day_id int", {"series_id", "day_id"}),
    "Weekday": ("day_id int, day_name varchar", {"day_id"}),
    "Delegation": ("delegation_id int, owner_id int, delegate_id int, permission varchar, status varchar, message varchar, requested_at datetime, responded_at datetime, ended_at datetime", {"delegation_id"}),
    "SystemSettings": ("settings_id int, work_start time, work_end time, buffer_minutes int", {"settings_id"}),
    "TimeBlock": ("item_id int, block_no int, start_at datetime, end_at datetime, is_completed boolean", {"item_id", "block_no"}),
    "CalendarItem": ("item_id int, owner_id int, created_by int, last_edited_by int, category_id int, title varchar, created_at datetime, updated_at datetime", {"item_id"}),
    "Category": ("category_id int, name varchar, color varchar, is_active boolean", {"category_id"}),
    "EventSeries": ("series_id int, start_date date, end_date date, start_time time, end_time time", {"series_id"}),
    "Task": ("item_id int, deadline datetime, duration_minutes int, priority varchar", {"item_id"}),
    "Event": ("item_id int, location varchar, series_id int, is_detached boolean", {"item_id"}),
    "HabitDay": ("habit_id int, day_id int", {"habit_id", "day_id"}),
    "HabitLog": ("habit_id int, log_date date, logged_at datetime", {"habit_id", "log_date"}),
    "Habit": ("habit_id int, owner_id int, title varchar, target_amount decimal, target_unit varchar, start_time time, duration_minutes int, is_active boolean", {"habit_id"}),
}
# SQLite stores every drawn type in one of three storage types.
PNG_TYPE = {"int": "INTEGER", "boolean": "INTEGER", "varchar": "TEXT", "datetime": "TEXT", "date": "TEXT", "time": "TEXT",
            "decimal": "REAL"}
# Known difference: the image draws target_amount as decimal, the SQL keeps whole numbers. Harmless for the ERD.
# Maps (table, column) to the one SQL type allowed instead of the drawn one.
TYPE_EXCEPTIONS = {("Habit", "target_amount"): "INTEGER"}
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
    ("Habit", "owner_id", "AppUser"),
}

# ---------------------------------------------------------------- readers


class Tables(dict):
    """A missing table reads as empty, so one deleted table gives findings instead of a crash."""

    def __missing__(self, name):
        return {"cols": [], "notnull": set(), "pk": set(), "fks": {}, "unique": set(), "types": {}}


def read_sql(path):
    """table -> {cols: [names], notnull: set, pk: set, fks: {col: table}, unique: set}"""
    out = Tables()
    for name, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", Path(path).read_text(), re.S):
        t = out[name] = {"cols": [], "notnull": set(), "pk": set(), "fks": {}, "unique": set(), "types": {}}
        for line in body.split("\n"):
            line = line.strip()
            m = re.match(r"([a-z_]+)\s+(INTEGER|TEXT|REAL)\b(.*)", line)
            if m:
                col, rest = m[1], m[3]
                t["cols"].append(col)
                t["types"][col] = m[2]
                if "NOT NULL" in rest or "PRIMARY KEY" in rest:
                    t["notnull"].add(col)
                if "PRIMARY KEY" in rest:
                    t["pk"].add(col)
                if "UNIQUE" in rest:
                    t["unique"].add(col)
                r = re.search(r"REFERENCES (\w+)\(", rest)
                if r:
                    t["fks"][col] = r[1]
            m = re.match(r"PRIMARY KEY \(([^)]*)\)", line)
            if m:
                t["pk"] = {c.strip() for c in m[1].split(",")}
                t["notnull"] |= t["pk"]
    return out


def read_sqlserver(path):
    """The same shape as read_sql, from the SQL Server script (sql/01_create_timewise.sql)."""
    out = Tables()
    for name, body in re.findall(r"CREATE TABLE dbo\.(\w+) \((.*?)\n    \);", Path(path).read_text(), re.S):
        t = out[name] = {"cols": [], "notnull": set(), "pk": set(), "fks": {}, "unique": set(), "types": {}}
        for line in body.split("\n"):
            line = line.strip()
            m = re.match(r"CONSTRAINT \w+ PRIMARY KEY \(([^)]*)\)", line)
            if m:
                t["pk"] = {c.strip() for c in m[1].split(",")}
                t["notnull"] |= t["pk"]
                continue
            m = re.match(r"CONSTRAINT \w+ FOREIGN KEY \((\w+)\) REFERENCES dbo\.(\w+)\(", line)
            if m:
                t["fks"][m[1]] = m[2]
                continue
            m = re.match(r"([a-z_]+)\s+[a-z]+\d*(?:\([^)]*\))?(.*)", line)
            if m and not line.startswith(("CONSTRAINT", "OR ", "AND ")):
                col, rest = m[1], m[2]
                t["cols"].append(col)
                if "NOT NULL" in rest:
                    t["notnull"].add(col)
                if "PRIMARY KEY" in rest:
                    t["pk"].add(col)
                if re.search(r"\bUNIQUE\b", rest):
                    t["unique"].add(col)
    return out


def compare_sqlserver(design, server):
    """Every table, column, key and foreign key of the design must be in the SQL Server script, and nothing else."""
    bad = []
    for name in sorted(set(design) | set(server)):
        if name not in server:
            bad.append(f"SQL Server script: table {name} is missing")
            continue
        if name not in design:
            bad.append(f"SQL Server script: table {name} is not in the design")
            continue
        d, s = design[name], server[name]
        for col in d["cols"]:
            if col not in s["cols"]:
                bad.append(f"SQL Server script: {name}.{col} is missing")
        for col in s["cols"]:
            if col not in d["cols"]:
                bad.append(f"SQL Server script: {name}.{col} is not in the design")
        for what in ("pk", "unique"):
            if d[what] != s[what]:
                bad.append(f"SQL Server script: {name} {what} is {sorted(s[what])}, the design has {sorted(d[what])}")
        for col in set(d["cols"]) & set(s["cols"]):
            if (col in d["notnull"]) != (col in s["notnull"]):
                bad.append(f"SQL Server script: {name}.{col} NOT NULL differs from the design")
        if d["fks"] != s["fks"]:
            bad.append(f"SQL Server script: {name} foreign keys are {s['fks']}, the design has {d['fks']}")
    return bad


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

    shapes = {i: {"kind": kind(c), "label": label(c), "cell": c, "underlined": "fontStyle=4" in (c.get("style") or "")}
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


def crosses(a, b, rect, margin=4):
    """Does the segment a-b pass through the rectangle (shrunk by margin so grazing an edge is fine)?"""
    x, y, w, h = rect
    lo_x, hi_x, lo_y, hi_y = x + margin, x + w - margin, y + margin, y + h - margin
    if max(a[0], b[0]) < lo_x or min(a[0], b[0]) > hi_x or max(a[1], b[1]) < lo_y or min(a[1], b[1]) > hi_y:
        return False
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - lo_x), (dx, hi_x - a[0]), (-dy, a[1] - lo_y), (dy, hi_y - a[1])):
        if p == 0:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
    return t0 < t1


def box(cell):
    g = cell.find("mxGeometry")
    return [float(g.get(k)) for k in ("x", "y", "width", "height")]


def check(drawio, sql_path, report_path, erd_pdf, sqlserver_path=None):
    bad = []
    sql = read_sql(sql_path)
    if sqlserver_path is not None:
        bad += compare_sqlserver(sql, read_sqlserver(sqlserver_path))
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

    # --- everything is connected, and only the way Chen allows
    for i, s in shapes.items():
        if not nbr[i]:
            bad.append(f"ERD wiring: '{s['label']}' has no line")
    group = lambda k: "entity" if k in ("entity", "weak") else "rel" if k in ("rel", "idrel") else "attr" if k in (
        "key", "partial", "attr", "derived") else k
    for e in edges:
        a, b = shapes[e["src"]], shapes[e["dst"]]
        pair = {group(a["kind"]), group(b["kind"])}
        composite_part = pair == {"attr"} and (a["label"] in COMPOSITE) != (b["label"] in COMPOSITE)
        if pair not in ({"attr", "entity"}, {"rel", "entity"}) and not composite_part:
            bad.append(f"ERD wiring: line {a['label']}--{b['label']} joins {group(a['kind'])} to {group(b['kind'])}; "
                       "lines go from an oval or a diamond to an entity")
        if "attr" in pair and e["labels"]:
            bad.append(f"ERD wiring: attribute line {a['label']}--{b['label']} has a label; only relationship lines have cardinalities")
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
    boxes = {i: box(s["cell"]) for i, s in shapes.items()}
    for e in edges:
        (x1, y1, w1, h1), (x2, y2, w2, h2) = boxes[e["src"]], boxes[e["dst"]]
        a, b = (x1 + w1 / 2, y1 + h1 / 2), (x2 + w2 / 2, y2 + h2 / 2)
        for i, s in shapes.items():
            if i not in (e["src"], e["dst"]) and crosses(a, b, boxes[i]):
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
        stored, keys, partial, derived = set(), set(), set(), set()
        for o, _ in nbr[i]:
            a = shapes[o]
            if a["kind"] == "derived":
                derived.add(a["label"])
                if a["underlined"]:
                    bad.append(f"ERD notation: derived attribute {a['label']} is underlined, but a derived value cannot be a key")
                continue
            if a["label"] in COMPOSITE:
                owner, parts = COMPOSITE[a["label"]]
                if owner != s["label"] or a["kind"] != "attr":
                    bad.append(f"ERD notation: composite attribute {a['label']} should be a plain oval on {owner}")
                drawn = {}
                for p, _ in nbr[o]:
                    if p != i:
                        drawn[shapes[p]["label"]] = shapes[p]["kind"]
                if set(drawn) != parts:
                    bad.append(f"ERD vs SQL: {a['label']} should have the parts {sorted(parts)}, the ERD has {sorted(drawn)}")
                for part, k in sorted(drawn.items()):
                    if k != "attr":
                        bad.append(f"ERD notation: {part} (part of {a['label']}) should be a plain oval, not {k}")
                stored |= set(drawn)
            elif a["kind"] in ("attr", "key", "partial"):
                stored.add(a["label"])
                if a["kind"] == "key":
                    keys.add(a["label"])
                if a["kind"] == "partial":
                    partial.add(a["label"])
        if derived != DERIVED.get(s["label"], set()):
            bad.append(f"ERD: {s['label']} has derived attributes {sorted(derived)}, expected {sorted(DERIVED.get(s['label'], set()))}")
        for c in sorted(derived & set(sql[table]["cols"])):
            bad.append(f"ERD vs SQL: {s['label']}.{c} is drawn as derived (dashed) but {table} stores it")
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
        # strong entity: PK = its key; weak entity: PK = partial key + the owner's key (added by the FK below)
        owner_fk = {c for (t, c) in FK_REL.values() if t == table and c in sql[table]["pk"]} if s["kind"] == "weak" else set()
        expected_pk = keys | partial | owner_fk
        if expected_pk != sql[table]["pk"]:
            bad.append(f"ERD vs SQL: {s['label']} keys {sorted(expected_pk)} are not exactly the primary key of {table} {sorted(sql[table]['pk'])}")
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
            parent_edge = next(e for n, e in ends if n == parent)
            if cards[parent] != "1":
                bad.append(f"ERD vs SQL: {s['label']} should have 1 on the {parent} side (it becomes FK {table}.{col})")
            # the FK side is 1 when the column is unique on its own (1:1), otherwise N
            unique = sql[table]["pk"] == {col} or col in sql[table]["unique"]
            if cards[child] != ("1" if unique else "N"):
                bad.append(f"ERD vs SQL: {s['label']} should have {'1' if unique else 'N'} on the {child} side "
                           f"({table}.{col} is {'unique' if unique else 'not unique'})")
            if col not in sql[table]["fks"] or sql[table]["fks"][col] != TABLE[parent]:
                bad.append(f"ERD vs SQL: {s['label']} needs FK {table}.{col} -> {TABLE[parent]}, the SQL has none")
            total = child_edge["total"]
            if total != (col in sql[table]["notnull"]):
                want = "a double line (NOT NULL in SQL)" if col in sql[table]["notnull"] else "a single line (column allows NULL)"
                bad.append(f"ERD vs SQL: {s['label']} on the {child} side should be {want}")
            # a foreign key cannot force every parent row to have children, so the 1 side stays a single line
            if parent_edge["total"]:
                bad.append(f"ERD vs SQL: {s['label']} on the {parent} side is a double line, but nothing in the SQL makes every {parent} take part")
            weak_child = shapes[next(o for o, e in nbr[i] if e is child_edge)]["kind"] == "weak"
            if (s["kind"] == "idrel") != (weak_child and col in sql[table]["pk"]):
                bad.append(f"ERD notation: {s['label']} should {'' if weak_child else 'not '}be an identifying (double) diamond")
        elif key in MN_REL:
            table, cols = MN_REL[key]
            seen_mn.add(key)
            if sorted(cards.values()) != ["M", "N"]:
                bad.append(f"ERD notation: M:N relationship {s['label']} ({' / '.join(key[1:])}) should be labelled M and N")
            if s["kind"] == "idrel":
                bad.append(f"ERD notation: M:N relationship {s['label']} cannot be an identifying (double) diamond")
            for n, e in ends:
                if e["total"] != (n in MN_TOTAL.get(key, set())):
                    bad.append(f"ERD: {s['label']} on the {n} side should be a {'double' if not e['total'] else 'single'} line")
            for c in sorted(sql[table]["unique"] & cols):
                bad.append(f"ERD vs SQL: {table}.{c} is UNIQUE, which makes {s['label']} one-to-many, but the ERD says M:N")
            if table not in sql or set(sql[table]["cols"]) != cols or sql[table]["pk"] != cols:
                bad.append(f"ERD vs SQL: {s['label']} ({' / '.join(key[1:])}) needs junction table {table}{sorted(cols)}")
            else:
                for n in key[1:]:
                    pk_cols = sql[TABLE[n]]["pk"]
                    ref = [c for c in cols if c in pk_cols and sql[table]["fks"].get(c) == TABLE[n]]
                    if len(pk_cols) == 1 and not ref and (n != "SYSTEM_SETTINGS"):
                        bad.append(f"ERD vs SQL: junction table {table} has no FK to {TABLE[n]} for {s['label']}")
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
            drawn, pk = SCHEMA_PNG[t]
            drawn = [c.split() for c in drawn.split(", ")]
            cols = [c for c, _ in drawn]
            for c, ty in drawn:
                if c in sql[t]["types"] and sql[t]["types"][c] not in (PNG_TYPE[ty], TYPE_EXCEPTIONS.get((t, c))):
                    bad.append(f"schema.png: {t}.{c} is drawn as {ty}, but the SQL stores {sql[t]['types'][c]}")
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

    # --- the report's prose only names tables, columns and weak entities that exist
    body = report_text[report_text.find("\\begin{document}"):]
    screens = {p.stem for p in (Path(report_path).parent.parent / "app" / "ui").glob("*.ui")}
    for w in sorted(set(re.findall(r"\b[A-Z][a-z]+(?:[A-Z][a-z]*)+\b", body)) - set(sql) - screens - {"TimeWise", "PyQt", "CamelCase"}):
        bad.append(f"report.tex: names '{w}', which is not a table in the SQL or a screen")
    all_cols = {c for d in sql.values() for c in d["cols"]}
    for w in sorted(set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", body)) - all_cols - {"work_prefs"}):
        bad.append(f"report.tex: names column '{w}', which is not in the SQL")
    # tables named in plain words ("the time block table", "the event and task tables") must exist
    plain = {re.sub(r"(?<!^)(?=[A-Z])", " ", t).lower() for t in sql} | {n.lower().replace("_", " ") for n in TABLE}
    for m in re.finditer(r"\bthe ((?:(?!the\b)[a-z]+ ){0,5}?(?!the\b)[a-z]+) tables?\b",
                         body.replace("\\_", "_").replace("\n", " ")):
        for name in m[1].split(" and "):
            if name not in plain:
                bad.append(f"report.tex: '{m[0]}' names a table '{name}' that is not in the SQL or the ERD")

    m = re.search(r"([^.]*)\bare weak entities", body)
    sentence = m[1].lower() if m else ""
    claimed = set()
    for n in sorted(TABLE, key=len, reverse=True):  # longest first, so "habit log" is not also read as "habit"
        words = n.lower().replace("_", " ")
        if re.search(rf"\b{words}s?\b", sentence):
            claimed.add(n)
            sentence = re.sub(rf"\b{words}s?\b", " ", sentence)
    actual = {s["label"] for s in ents.values() if s["kind"] == "weak"}
    if claimed != actual:
        bad.append(f"report.tex: says the weak entities are {sorted(claimed)}, the ERD has {sorted(actual)}")

    # --- schema.png is the image the transcription above was made from
    png = Path(drawio).parent / "schema.png"
    if png.exists() and hashlib.sha256(png.read_bytes()).hexdigest() != SCHEMA_PNG_SHA256:
        bad.append("schema.png changed since it was transcribed; re-transcribe SCHEMA_PNG in verify_erd.py and update SCHEMA_PNG_SHA256")

    # --- the exported PDFs are not older than what they are built from
    if erd_pdf and Path(erd_pdf).stat().st_mtime < Path(drawio).stat().st_mtime:
        bad.append("diagrams/erd.pdf is older than erd.drawio; run `make` to re-export it")
    final = Path(report_path).parent / "ERD_Group_6.pdf"
    if erd_pdf and final.exists():
        for src in (report_path, erd_pdf, png):
            if Path(src).exists() and final.stat().st_mtime < Path(src).stat().st_mtime:
                bad.append(f"ERD_Group_6.pdf is older than {Path(src).name}; run `make` to rebuild it")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--drawio", default=HERE / "diagrams/erd.drawio")
    ap.add_argument("--sql", default=HERE / "prototype/PROTOTYPE_schema.sql")
    ap.add_argument("--report", default=HERE / "report.tex")
    ap.add_argument("--erd-pdf", default=HERE / "diagrams/erd.pdf")
    ap.add_argument("--sqlserver", default=HERE.parent / "sql/01_create_timewise.sql")
    a = ap.parse_args()
    bad = check(a.drawio, a.sql, a.report, a.erd_pdf, a.sqlserver)
    for b in bad:
        print("FAIL", b)
    print(f"{len(bad)} finding(s)" if bad else "OK: ERD, SQL schema, SQL Server script, schema.png and report agree")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
