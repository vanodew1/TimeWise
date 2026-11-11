"""Draws diagrams/schema.png (the relation schema diagram) from prototype/PROTOTYPE_schema.sql.

  QT_QPA_PLATFORM=offscreen ../.venv/bin/python diagrams/render_schema.py     (run from erd/)

Every table, column, primary key and foreign key comes from the SQL, so the picture cannot drift from it.
The SQLite prototype stores every type as INTEGER or TEXT, so the SQL Server types drawn here come from TYPES.
"""
import re
import sys
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen

HERE = Path(__file__).parent
SQL = HERE.parent / "prototype" / "PROTOTYPE_schema.sql"
OUT = HERE / "schema.png"

# SQL Server type drawn for each column whose SQLite type doesn't say it; anything else is int (INTEGER) or varchar (TEXT).
TYPES = {
    "created_at": "datetime", "used_at": "datetime", "updated_at": "datetime", "deadline": "datetime",
    "start_at": "datetime", "end_at": "datetime", "requested_at": "datetime", "responded_at": "datetime",
    "ended_at": "datetime", "logged_at": "datetime", "log_date": "date", "start_date": "date", "end_date": "date",
    "work_start": "time", "work_end": "time", "start_time": "time", "end_time": "time",
    "custom_days_off": "boolean", "is_active": "boolean", "is_detached": "boolean", "is_completed": "boolean",
    "is_read": "boolean", "target_amount": "decimal",
}

# Where each table goes: columns left to right, tables top to bottom inside a column.
# Chosen so every foreign key joins neighbouring columns (or loops within one), and no line runs under a table.
LAYOUT = [
    ["SystemSettings", "SystemDayOff", "SeriesDay"],
    ["Weekday", "EventSeries", "HabitDay", "HabitLog"],
    ["UserDayOff", "VerificationCode", "Event", "Task", "TimeBlock", "Habit"],
    ["AppUser", "CalendarItem"],
    ["Notification", "Delegation", "Category"],
]

W, HEAD, ROW, GAP_X, GAP_Y, MARGIN = 230, 28, 19, 110, 34, 40
BLUE, LINE, TEXT, GREY, BG = QColor("#3a81c8"), QColor("#3a81c8"), QColor("#2b2b2b"), QColor("#555555"), QColor("#f7f8fa")


def read_sql(path):
    tables = {}
    for name, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", path.read_text(), re.S):
        cols, pk, fks = [], set(), {}
        for line in body.split("\n"):
            line = line.strip()
            m = re.match(r"([a-z_]+)\s+(INTEGER|TEXT|REAL)\b(.*)", line)
            if m:
                cols.append((m[1], TYPES.get(m[1], {"INTEGER": "int", "TEXT": "varchar", "REAL": "decimal"}[m[2]])))
                if "PRIMARY KEY" in m[3]:
                    pk.add(m[1])
                ref = re.search(r"REFERENCES (\w+)\((\w+)\)", m[3])
                if ref:
                    fks[m[1]] = (ref[1], ref[2])
            m = re.match(r"PRIMARY KEY \(([^)]*)\)", line)
            if m:
                pk |= {c.strip() for c in m[1].split(",")}
        tables[name] = {"cols": cols, "pk": pk, "fks": fks}
    return tables


def main():
    tables = read_sql(SQL)
    placed = [t for col in LAYOUT for t in col]
    missing = set(tables) - set(placed)
    if missing or set(placed) - set(tables):
        sys.exit(f"LAYOUT and the SQL disagree: not placed {sorted(missing)}, unknown {sorted(set(placed) - set(tables))}")

    box = {}
    for i, col in enumerate(LAYOUT):
        x, y = MARGIN + i * (W + GAP_X), MARGIN
        for name in col:
            h = HEAD + ROW * len(tables[name]["cols"]) + 6
            box[name] = QRectF(x, y, W, h)
            y += h + GAP_Y
    width = int(MARGIN * 2 + len(LAYOUT) * W + (len(LAYOUT) - 1) * GAP_X)
    height = int(max(r.bottom() for r in box.values()) + MARGIN)

    img = QImage(width * 2, height * 2, QImage.Format.Format_ARGB32)
    img.setDevicePixelRatio(2)
    img.fill(BG)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    body, bold, head = QFont("Roboto", 9), QFont("Roboto", 9), QFont("Roboto", 10)
    bold.setBold(True)
    head.setBold(True)

    def row_y(name, col):
        i = [c for c, _ in tables[name]["cols"]].index(col)
        return box[name].top() + HEAD + ROW * i + ROW / 2 + 3

    # foreign key lines first, so the tables sit on top of them
    p.setPen(QPen(LINE, 1.3))
    for name, t in tables.items():
        for col, (ref, ref_col) in t["fks"].items():
            a, b = box[name], box[ref]
            ya, yb = row_y(name, col), row_y(ref, ref_col)
            if a is b:
                continue
            if abs(a.left() - b.left()) < 1:  # same column: loop out on the left
                start, end = QPointF(a.left(), ya), QPointF(b.left(), yb)
                c1, c2 = start + QPointF(-55, 0), end + QPointF(-55, 0)
            elif a.left() < b.left():
                start, end = QPointF(a.right(), ya), QPointF(b.left(), yb)
                d = (end.x() - start.x()) / 2
                c1, c2 = start + QPointF(d, 0), end - QPointF(d, 0)
            else:
                start, end = QPointF(a.left(), ya), QPointF(b.right(), yb)
                d = (start.x() - end.x()) / 2
                c1, c2 = start - QPointF(d, 0), end + QPointF(d, 0)
            path = QPainterPath(start)
            path.cubicTo(c1, c2, end)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setBrush(LINE)
            p.drawEllipse(start, 2.5, 2.5)
            sign = 1 if end.x() >= c2.x() else -1  # arrowhead on the referenced key
            p.drawPolygon([end, end + QPointF(-7 * sign, -4), end + QPointF(-7 * sign, 4)])

    for name, t in tables.items():
        r = box[name]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawRect(r)
        p.setBrush(BLUE)
        p.drawRect(QRectF(r.left(), r.top(), r.width(), HEAD))
        p.setPen(QColor("#ffffff"))
        p.setFont(head)
        p.drawText(QRectF(r.left() + 10, r.top(), r.width() - 20, HEAD), Qt.AlignmentFlag.AlignVCenter, name)
        for i, (col, typ) in enumerate(t["cols"]):
            rr = QRectF(r.left() + 10, r.top() + HEAD + 3 + ROW * i, r.width() - 20, ROW)
            key = col in t["pk"]
            p.setFont(bold if key else body)
            p.setPen(TEXT if key else GREY)
            p.drawText(rr, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, col)
            p.drawText(rr, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, typ)
            if i:
                p.setPen(QPen(QColor("#ececec"), 1))
                p.drawLine(QPointF(r.left() + 6, rr.top()), QPointF(r.right() - 6, rr.top()))
    p.end()
    img.save(str(OUT))
    print(f"wrote {OUT.name}: {len(tables)} tables, {sum(len(t['fks']) for t in tables.values())} foreign keys")


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    main()
