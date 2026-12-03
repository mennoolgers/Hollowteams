"""Reading stories from a Jira paste or CSV export: no Jira connection or admin rights needed.

Works with what anyone can copy from a Jira list or export as CSV:
  - tab separated (copied from a web table or a spreadsheet) or comma / semicolon separated (CSV)
  - flexible column names: Issue key / Key, Summary, Status, Resolved, Sprint (may appear in several
    columns), Story Points / Story point estimate / Custom field (Story Points), ...
  - when a needed column is not found, the window asks which column it is (the mapping step), and
    that choice is remembered for next time
  - dates like "03/Dec/26 2:15 PM", "2026-12-03", "2026-12-03T14:15:00.000+0100", "3-12-2026"
Rows that cannot be read are listed with the reason, never silently dropped.

People are never read: assignee, reporter and similar columns are skipped on purpose.
"""
import csv
import io
import re
from datetime import date, datetime

FIELDS = ("key", "title", "points", "status", "resolved", "created", "sprint")
REQUIRED = ("key", "points")
LABELS = {"key": "Issue key", "title": "Summary", "points": "Story points", "status": "Status",
          "resolved": "Resolved date", "created": "Created date", "sprint": "Sprint"}

# column names as Jira (cloud, server, other languages' exports) and spreadsheets write them
ALIASES = {
    "key": ["issue key", "key", "issuekey", "issue", "ticket", "id key"],
    "title": ["summary", "title", "issue summary", "name", "story"],
    "points": ["story points", "story point estimate", "custom field (story points)",
               "custom field (story point estimate)", "story points estimate", "points", "sp", "estimate",
               "storypoints", "story point"],
    "status": ["status", "issue status", "state"],
    "resolved": ["resolved", "resolution date", "resolutiondate", "resolved date", "done date", "date resolved"],
    "created": ["created", "created date", "creation date", "date created", "aangemaakt"],
    "sprint": ["sprint", "sprints", "custom field (sprint)"],
}
# never read these: scores stay at team level
PEOPLE = re.compile(r"assignee|reporter|creator|owner|watcher|user|person|developer|tester", re.I)

MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
MONTHS.update({"mrt": 3, "mei": 5, "okt": 10, "sept": 9})          # Dutch Jira exports


def norm(name):
    return re.sub(r"\s+", " ", str(name or "").replace("﻿", "").strip().lower())


# ---------------------------------------------------------------- the table
def decode(data):
    """File bytes to text: UTF-8 (with or without the Excel marker), else Windows/Mac Latin."""
    if isinstance(data, str):
        return data
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def read_table(text):
    """(headers, rows): rows are lists of cells. Tabs win when the first line has them, otherwise
    comma or semicolon, whichever the header uses most."""
    text = decode(text).replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    lines = [ln for ln in text.split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return [], []
    first = lines[0]
    if "\t" in first:
        delim = "\t"
    else:
        delim = ";" if first.count(";") > first.count(",") else ","
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)
    table = [row for row in reader]
    if not table:
        return [], []
    headers = [h.strip() for h in table[0]]
    rows = [r for r in table[1:] if any(c.strip() for c in r)]
    return headers, rows


def find_columns(headers, mapping=None):
    """{field: [column indexes]}. A remembered mapping (field -> header name) goes first; then the
    known names. Sprint may have several columns; the others use the first match."""
    found = {}
    names = [norm(h) for h in headers]
    for field, header in (mapping or {}).items():
        if field in FIELDS and norm(header) in names:
            found[field] = [i for i, n in enumerate(names) if n == norm(header)]
            if field != "sprint":
                found[field] = found[field][:1]
    for field in FIELDS:
        if field in found:
            continue
        many = field in ("sprint", "points")       # several Sprint columns; two points columns in Jira cloud
        idx = []
        for alias in ALIASES[field]:
            idx += [i for i, n in enumerate(names) if n == alias and not PEOPLE.search(n) and i not in idx]
            if idx and not many:
                break
        if idx:
            found[field] = sorted(idx) if field == "sprint" else idx[:None if many else 1]
    return found


# ---------------------------------------------------------------- cells
def column_order(values):
    """For numeric dates like 04/12/2026: True (day first) unless some date in the column can only
    be month first (like 12/15/2026)."""
    for v in values:
        m = re.match(r"^\s*(\d{1,2})[/\-.](\d{1,2})[/\-.]\d{2,4}", str(v or ""))
        if m and int(m[2]) > 12 >= int(m[1]):
            return False
    return True


def parse_date(value, day_first=True):
    """A date, None for an empty cell, or raises ValueError for something unreadable."""
    s = str(value or "").strip()
    if not s:
        return None
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)                       # 2026-12-03, ISO with time
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"^(\d{1,2})[/\- .]([A-Za-z]{3,4})\.?[/\- .](\d{2,4})", s)  # 03/Dec/26 2:15 PM, 3 Dec 2026
    if m and m[2].lower() in MONTHS:
        return date(_year(m[3]), MONTHS[m[2].lower()], int(m[1]))
    m = re.match(r"^([A-Za-z]{3,9})\.? (\d{1,2}),? (\d{4})", s)               # Dec 3, 2026
    if m and m[1][:3].lower() in MONTHS:
        return date(int(m[3]), MONTHS[m[1][:3].lower()], int(m[2]))
    m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", s)              # 3-12-2026, 12/03/2026
    if m:
        a, b, y = int(m[1]), int(m[2]), _year(m[3])
        if (b > 12 and a <= 12) or (not day_first and a <= 12):              # month first
            a, b = b, a
        return date(y, b, a)                                                  # day first
    raise ValueError(f"unreadable date '{s}'")


def _year(y):
    y = int(y)
    return y + 2000 if y < 100 else y


def parse_points(value):
    """Story points as a number (0 for an empty cell); raises ValueError for text."""
    s = str(value or "").strip().replace(",", ".")
    if not s:
        return 0.0
    try:
        p = float(s)
    except ValueError:
        raise ValueError(f"points '{value}' is not a number") from None
    if p < 0:
        raise ValueError(f"points '{value}' is negative")
    return p


# ---------------------------------------------------------------- the whole import
def parse(text, mapping=None):
    """Read a paste or CSV. Returns a dict:
      ok: True when the stories could be read (otherwise needs_mapping is set)
      headers, columns ({field: header name}), missing (needed fields not found)
      stories: {key: {key, title, points, status, resolved, sprint}}
      errors: [{row, reason, text}] for rows that could not be read
      sprints: sprint names found (the last Sprint column of a row is its current sprint)
    """
    headers, rows = read_table(text)
    out = {"ok": False, "headers": headers, "columns": {}, "missing": [], "stories": {}, "errors": [],
           "sprints": [], "rows": len(rows), "needs_mapping": False}
    if not headers:
        out["missing"] = list(REQUIRED)
        out["message"] = "Nothing to read: paste the rows with the header line, or choose a CSV file."
        return out
    cols = find_columns(headers, mapping)
    out["columns"] = {f: headers[i[0]] for f, i in cols.items()}
    out["missing"] = [f for f in REQUIRED if f not in cols]
    if out["missing"]:
        out["needs_mapping"] = True
        out["message"] = "Which column holds " + " and ".join(LABELS[f].lower() for f in out["missing"]) + "?"
        return out

    def cell(row, field):
        """The first filled cell of the field's columns."""
        for i in cols.get(field, []):
            if i < len(row) and row[i].strip():
                return row[i].strip()
        return ""

    day_first = column_order([row[cols[f][0]] for f in ("resolved", "created") for row in rows
                              if cols.get(f) and cols[f][0] < len(row)])
    sprints = []
    for n, row in enumerate(rows, start=2):                          # line 1 is the header
        key = cell(row, "key")
        snippet = " | ".join(c.strip() for c in row[:4])[:80]
        if not key:
            out["errors"].append({"row": n, "reason": "no issue key", "text": snippet})
            continue
        try:
            points = parse_points(cell(row, "points"))
            resolved = parse_date(cell(row, "resolved"), day_first) if "resolved" in cols else None
        except ValueError as e:
            out["errors"].append({"row": n, "reason": str(e), "text": snippet})
            continue
        try:
            created = parse_date(cell(row, "created"), day_first) if "created" in cols else None
        except ValueError:
            created = None                                  # only for cycle time: never a reason to skip a story
        sprint = ""
        for i in cols.get("sprint", []):
            if i < len(row) and row[i].strip():
                sprint = row[i].strip()                               # the last one is the current sprint
        if sprint and sprint not in sprints:
            sprints.append(sprint)
        out["stories"][key] = {"key": key[:40], "title": (cell(row, "title") or key)[:120], "points": points,
                               "status": cell(row, "status")[:40],
                               "resolved": resolved.isoformat() if resolved else "",
                               "created": created.isoformat() if created else "", "sprint": sprint[:80]}
    out["sprints"] = sprints
    out["ok"] = True
    n = len(out["stories"])
    out["message"] = f"{n} stor{'y' if n == 1 else 'ies'} read" + \
        (f", {len(out['errors'])} row(s) could not be read" if out["errors"] else "")
    return out
