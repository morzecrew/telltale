"""telltale migrate: rfcs/NNNN-*.md and logs/rfc-NNNN-pN.md into .telltale/specs/.

Each RFC becomes a spec folder: design.md holds its Markdown with the decision
table's rows taken out, decisions.yaml holds the rows, and each phase log
logs/rfc-NNNN-pN.md becomes phases/pN.yaml, its divergence blocks as entries
and its prose as notes. No sentence is rewritten. Other logs and the other
files of the RFC directory move as they are. Links and path mentions across
the tree are rewritten to the new places, and a row whose text cites a
proposal's log file and instant gets `from:` pointing at that entry.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from . import core, yamlish

# --- the Markdown parser (the same one the format probe proved lossless on 176 RFCs) ---

H1 = re.compile(r"^# RFC (\d{4})(\s*(?:—|–|-|:)\s*)(.*)$")
HEADER_ITEM = re.compile(r"^- \*\*([^*]+?):\*\*(.*)$")
FENCE = re.compile(r"^\s*(```|~~~)")
PHASE_ITEM = re.compile(r"^- \*\*(P\d+)([^*]*)\*\*(.*)$")
PHASE_CELL = re.compile(r"^\s*\**(P\d+)\b")
POINTER = "The decision rows are in [decisions.yaml](decisions.yaml)."


# --- Markdown -> model -------------------------------------------------------


def split_sections(lines: list[str]) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """Preamble lines, then (heading, body lines) per '## ' heading outside fences."""
    pre: list[str] = []
    secs: list[tuple[str, list[str]]] = []
    fenced = False
    for line in lines:
        if FENCE.match(line):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            secs.append((line[3:], []))
        elif secs:
            secs[-1][1].append(line)
        else:
            pre.append(line)
    return pre, secs


def cells(row: str) -> list[str]:
    """GFM cells: split on unescaped pipes, strip the padding."""
    body = row.strip()
    body = body.removeprefix("|")
    body = body[:-1] if body.endswith("|") and not body.endswith("\\|") else body
    return [c.strip() for c in re.split(r"(?<!\\)\|", body)]


def column_key(name: str) -> str:
    if name.strip() == "#":
        return "id"
    return re.sub(r"[^0-9a-z]+", "_", name.strip().lower()).strip("_") or "column"


def find_table(body: list[str], want: re.Pattern[str]) -> tuple[int, int] | None:
    """First table whose header row matches want: (start, end) line indexes."""
    for i in range(len(body) - 1):
        if body[i].lstrip().startswith("|") and want.search(body[i]) and re.match(r"^\s*\|?\s*:?-{3,}", body[i + 1]):
            j = i + 2
            while j < len(body) and body[j].lstrip().startswith("|"):
                j += 1
            return i, j
    return None


def parse_table(rows: list[str]) -> tuple[list[str], list[dict[str, str]]]:
    columns = cells(rows[0])
    keys = [column_key(c) for c in columns]
    out = []
    for row in rows[2:]:
        values = cells(row)
        values += [""] * (len(keys) - len(values))
        out.append(dict(zip(keys, values)))
    return columns, out


def parse_header(pre: list[str]) -> dict[str, Any]:
    """'- **Key:** value' items (with continuation lines) and whatever follows them."""
    i = 1
    while i < len(pre) and pre[i] == "":
        i += 1
    lead = pre[1:i]
    items: list[list[str]] = []
    while i < len(pre):
        m = HEADER_ITEM.match(pre[i])
        if m:
            items.append([m.group(1), m.group(2)])
        elif items and pre[i].startswith(("  ", "\t")):
            items[-1][1] += "\n" + pre[i]
        else:
            break
        i += 1
    out: dict[str, Any] = {}
    if not items:
        out["preamble"] = text(pre[1:])
        return out
    if lead != [""]:
        out["header_lead"] = text(lead)
    clean = all(v.startswith(" ") and all(c.startswith("  ") for c in v.split("\n")[1:]) for _, v in items)
    if clean:  # drop the space after the label and the list's two-space indent; render puts them back
        items = [[k, "\n".join([v.split("\n")[0][1:]] + [c[2:] for c in v.split("\n")[1:]])] for k, v in items]
    else:
        out["header_raw"] = True
    out["header"] = {k: v for k, v in items}
    out["preamble"] = text(pre[i:])
    return out


def parse_phases(body: list[str]) -> dict[str, Any] | None:
    """A phasing section as a list of '- **Pn...**' items, or a table whose first cell is Pn."""
    starts = [i for i, line in enumerate(body) if PHASE_ITEM.match(line)]
    if starts:
        first, phases, end = starts[0], [], starts[0]
        for n, s in enumerate(starts):
            stop = starts[n + 1] if n + 1 < len(starts) else len(body)
            j = s + 1
            while j < stop:
                if body[j] == "" and j + 1 < stop and body[j + 1] and not body[j + 1].startswith((" ", "\t")):
                    break
                j += 1
            if n + 1 < len(starts) and j < stop:  # an item that stops early leaves text a list cannot hold
                return None
            m = PHASE_ITEM.match(body[s])
            assert m
            phases.append({"id": m.group(1), "title": m.group(1) + m.group(2), "body": "\n".join([m.group(3)] + body[s + 1 : j])})
            end = j
        return {"style": "list", "before": body[:first], "phases": phases, "after": body[end:]}
    span = find_table(body, re.compile(r"(?i)phase"))
    if span:
        a, b = span
        columns, rows = parse_table(body[a:b])
        if rows and all(PHASE_CELL.match(next(iter(r.values()))) for r in rows):
            for r in rows:
                m = PHASE_CELL.match(next(iter(r.values())))
                assert m
                r["id_"] = m.group(1)
            return {"style": "table", "before": body[:a], "columns": columns, "phases": rows, "after": body[b:]}
    return None


def text(lines: list[str]) -> str:
    """Lines as a string that keeps [] apart from [""]: every line ends in a newline."""
    return "".join(line + "\n" for line in lines)


def untext(s: str) -> list[str]:
    return s.split("\n")[:-1] if s else []


def parse_md(md: str) -> dict[str, Any]:
    lines = md.split("\n")
    pre, secs = split_sections(lines)
    doc: dict[str, Any] = {}
    m = H1.match(pre[0]) if pre else None
    if m:
        doc["number"] = int(m.group(1))
        doc["title"] = m.group(3)
        if m.group(2) != " — ":
            doc["title_separator"] = m.group(2)
    else:
        doc["h1"] = pre[0] if pre else ""
    doc.update(parse_header(pre))
    sections, decided, phased = [], False, False
    for heading, body in secs:
        entry: dict[str, Any] = {"heading": heading}
        span = None if decided else find_table(body, re.compile(r"(?i)\|\s*#\s*\|(.*\|)?\s*(grade|state)\s*\|"))
        if span and re.search(r"(?i)decision", heading):
            a, b = span
            doc["decision_columns"], doc["decisions"] = parse_table(body[a:b])
            entry["body"] = text(body[:a])
            entry["rows"] = "decisions"
            entry["after"] = text(body[b:])
            decided = True
        elif not phased and re.search(r"(?i)phas", heading) and (ph := parse_phases(body)):
            entry["body"] = text(ph["before"])
            entry["rows"] = "phases"
            entry["after"] = text(ph["after"])
            if ph["style"] == "table":
                doc["phase_columns"] = ph["columns"]
            doc["phases"] = ph["phases"]
            phased = True
        else:
            entry["body"] = text(body)
        sections.append(entry)
    doc["sections"] = sections
    return doc


# --- model -> Markdown (the human view) ------------------------------------


def table_md(columns: list[str], rows: list[dict[str, str]]) -> list[str]:
    keys = [column_key(c) for c in columns]
    out = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for r in rows:
        out.append("| " + " | ".join(r.get(k, "") for k in keys) + " |")
    return out


def phases_md(doc: dict[str, Any]) -> list[str]:
    if "phase_columns" in doc:
        rows = [{k: v for k, v in p.items() if k != "id_"} for p in doc["phases"]]
        return table_md(doc["phase_columns"], rows)
    out: list[str] = []
    for p in doc["phases"]:
        first, *rest = p["body"].split("\n")
        out.append(f"- **{p['title']}**{first}")
        out.extend(rest)
    return out


def render_md(doc: dict[str, Any], decisions_inline: bool = True) -> str:
    if "number" in doc:
        lines = [f"# RFC {doc['number']:04d}{doc.get('title_separator', ' — ')}{doc['title']}"]
    else:
        lines = [doc["h1"]]
    if "header" in doc:
        lines.extend(untext(doc["header_lead"]) if "header_lead" in doc else [""])
        for k, v in doc["header"].items():
            if not doc.get("header_raw"):
                v = " " + "\n".join([v.split("\n")[0]] + ["  " + c for c in v.split("\n")[1:]])
            lines.append(f"- **{k}:**{v}")
    lines.extend(untext(doc["preamble"]))
    for s in doc["sections"]:
        lines.append("## " + s["heading"])
        lines.extend(untext(s["body"]))
        if s.get("rows") == "decisions":
            lines.extend(table_md(doc["decision_columns"], doc["decisions"]) if decisions_inline else [POINTER])
        elif s.get("rows") == "phases":
            lines.extend(phases_md(doc))
        lines.extend(untext(s.get("after", "")))
    return "\n".join(lines)


# --- logs ----------------------------------------------------------------------

BLOCK = re.compile(r"^```divergence[ \t]*$\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL)
FIELD = re.compile(r"^([a-z_]+):[ \t]*(.*)$")


def log_entries(md: str) -> list[dict[str, Any]]:
    """Prose between blocks becomes notes; each divergence block becomes an entry, every field kept."""
    entries: list[dict[str, Any]] = []
    pos = 0
    for m in list(BLOCK.finditer(md)) + [None]:
        prose = md[pos : m.start() if m else len(md)].strip("\n")
        if prose.strip():
            entries.append({"note": prose})
        if m is None:
            break
        fields: dict[str, Any] = {}
        last = None
        for raw in m.group(1).split("\n"):
            f = FIELD.match(raw)
            if f and f.group(1) not in fields:
                last = f.group(1)
                fields[last] = f.group(2).strip()
            elif raw.strip() and last:
                fields[last] = f"{fields[last]}\n{raw.strip()}"
        if "decision" in fields:
            d = str(fields["decision"]).strip()
            fields["decision"] = "unlisted" if d.lower() == "unlisted" else core.as_id(core.row_id(d))
        if str(fields.get("attempt", "")).isdigit():
            fields["attempt"] = int(fields["attempt"])
        entries.append(fields)
        pos = m.end()
    return [{"n": i, **e} for i, e in enumerate(entries, 1)]


def rows_of(doc: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for r in doc.get("decisions", []):
        row: dict[str, Any] = {"id": core.as_id(core.row_id(r.get("id", "")))}
        cell = str(r.get("grade", "")).strip()
        token = re.fullmatch(r"`?(LOCKED|ASSUMED|OPEN)`?", cell)
        if token:
            row["grade"] = token.group(1)
        elif cell:
            row["grade_cell"] = cell
        text = next((k for k in ("decision", "row", "question") if r.get(k)), "decision")
        row["text"] = r.get(text) or ""
        for k, v in r.items():
            if k in ("id", "grade", "decision", text):
                continue
            row["origin" if k == "from" else k] = v
        out.append(row)
    return out


def cites(row_text: str, log_name: str, entry: dict[str, Any]) -> bool:
    """The legacy handle: a row naming the log file, the entry's instant and, unless unlisted, its decision."""
    if log_name not in row_text:
        return False
    if entry.get("at") and str(entry["at"]) not in row_text:
        return False
    d = str(entry.get("decision", ""))
    return d == "unlisted" or bool(re.search(rf"(?:\bD-|\bdecision\s+|\brow\s+){re.escape(d)}\b", row_text))


# --- links -----------------------------------------------------------------------

LINK = re.compile(r"(\]\()([^)\s#]+)((?:#[^)\s]*)?\))")
TEXT = {".md", ".markdown", ".yaml", ".yml", ".go", ".py", ".toml", ".json", ".txt", ".sh", ".rst", ".mdx", ".ts", ".js"}


def relink(body: str, old_dir: str, new_dir: str, moves: dict[str, str]) -> str:
    def fix(m: re.Match[str]) -> str:
        target = m.group(2)
        if re.match(r"^[a-z]+:", target) or target.startswith("/"):
            return m.group(0)
        resolved = os.path.normpath(os.path.join(old_dir, target))
        if resolved.startswith(".."):
            return m.group(0)
        moved = moves.get(resolved) or moves.get(resolved + "/", resolved)
        if moved.endswith("/"):
            moved = moved.rstrip("/")
            return m.group(1) + os.path.relpath(moved, new_dir or ".") + ("/" if target.endswith("/") else "") + m.group(3)
        if moved == resolved and old_dir == new_dir:
            return m.group(0)
        return m.group(1) + os.path.relpath(moved, new_dir or ".") + m.group(3)

    return LINK.sub(fix, body)


def mentions(body: str, moves: dict[str, str]) -> str:
    """Bare repository paths in prose and code comments: each moved file's old path becomes its new one."""
    if not moves:
        return body
    names = sorted((n for n in moves if not n.endswith("/")), key=len, reverse=True)
    pattern = re.compile(r"(?<![\w./-])((?:\.\./)*)(" + "|".join(re.escape(n) for n in names) + r")(?![\w-])")
    out, pos = [], 0
    for link in LINK.finditer(body):  # a link target was already rewritten by relink, relative to its file
        out.append(pattern.sub(lambda m: m.group(1) + moves[m.group(2)], body[pos : link.start(2)]))
        out.append(body[link.start(2) : link.end(2)])
        pos = link.end(2)
    out.append(pattern.sub(lambda m: m.group(1) + moves[m.group(2)], body[pos:]))
    return "".join(out)


# --- the run -----------------------------------------------------------------------


def source_dir(root: Path) -> Path | None:
    for name in ("rfcs", "rfc"):
        d = root / name
        if d.is_dir() and any(RFC_NAME.match(p.name) for p in d.iterdir()):
            return d
    return None


RFC_NAME = re.compile(r"^(\d{4})-.+\.md$")
PHASE_LOG = re.compile(r"^rfc-(\d{4})-p(\d+)\.md$")


def run(root: Path, dry_run: bool = False) -> int:
    src = source_dir(root)
    if src is None:
        print("nothing to migrate: no rfcs/ or rfc/ directory holding NNNN-*.md")
        return 0
    rfc_files = sorted(p for p in src.iterdir() if p.is_file() and RFC_NAME.match(p.name))
    have = {r.number for r in core.all_specs(root)}
    clash = [p.name for p in rfc_files if int(p.name[:4]) in have]
    if clash:
        print(f"telltale: .telltale/specs/ already holds {', '.join(clash[:5])}; nothing moved")
        return 1
    folder = {int(p.name[:4]): f".telltale/specs/{p.stem}" for p in rfc_files}
    moves: dict[str, str] = {}
    for p in rfc_files:
        moves[str(p.relative_to(root))] = folder[int(p.name[:4])] + "/design.md"
    for p in sorted(src.rglob("*")):
        rel = str(p.relative_to(root))
        if p.is_file() and rel not in moves:
            moves[rel] = ".telltale/specs/" + str(p.relative_to(src))
    logs = root / "logs"
    dirs = {str(src.relative_to(root)) + "/": ".telltale/specs/"}
    if logs.is_dir():
        dirs["logs/"] = ".telltale/logs/"
    phase_logs: dict[str, tuple[int, int]] = {}
    if logs.is_dir():
        for p in sorted(logs.rglob("*")):
            if not p.is_file():
                continue
            rel = str(p.relative_to(root))
            m = PHASE_LOG.match(p.name)
            if m and p.parent == logs and int(m.group(1)) in folder:
                n, ph = int(m.group(1)), int(m.group(2))
                moves[rel] = f"{folder[n]}/phases/p{ph}.yaml"
                phase_logs[rel] = (n, ph)
            elif (m2 := re.match(r"^rfc-(\d{4})(?:-|\.md$)", p.name)) and p.parent == logs and int(m2.group(1)) in folder:
                moves[rel] = f"{folder[int(m2.group(1))]}/logs/{p.name}"
            else:
                moves[rel] = ".telltale/logs/" + str(p.relative_to(logs))

    files_only = dict(moves)
    moves.update(dirs)
    writes: dict[str, str | bytes] = {}
    stats = {"specs": 0, "rows": 0, "phase_logs": 0, "entries": 0, "from": 0, "other_files": 0, "relinked": 0}
    rows_by_spec: dict[int, dict[str, Any]] = {}
    original: dict[int, list[str]] = {}
    for p in rfc_files:
        n = int(p.name[:4])
        rel = str(p.relative_to(root))
        new = moves[rel]
        text = relink(p.read_text(), str(Path(rel).parent), str(Path(new).parent), moves)
        text = mentions(text, moves)
        doc = parse_md(text)
        rows = rows_of(doc)
        writes[new] = render_md(doc, decisions_inline=False) if rows else text
        rows_by_spec[n] = {"spec": n, "decisions": rows}
        original[n] = [str(r.get("text", "")) for r in rows_of(parse_md(p.read_text()))]
        stats["specs"] += 1
        stats["rows"] += len(rows)
    for rel, (n, ph) in phase_logs.items():
        entries = log_entries(mentions(relink((root / rel).read_text(), "logs", str(Path(moves[rel]).parent), moves), moves))
        writes[moves[rel]] = core.log_header(n, ph) + yamlish.dump({"spec": n, "phase": ph, "migrated_from": rel, "entries": entries})
        stats["phase_logs"] += 1
        stats["entries"] += len(entries)
        for e in entries:
            if not e.get("proposal"):
                continue
            for row, said in zip(rows_by_spec[n]["decisions"], original[n]):
                if "from" not in row and cites(said, Path(rel).name, e):
                    row["from"] = f"p{ph}#{e['n']}"
                    stats["from"] += 1
                    break
    for n, data in rows_by_spec.items():
        writes[folder[n] + "/decisions.yaml"] = core.rows_header(n) + yamlish.dump(data)
    for rel, new in files_only.items():
        if new in writes:
            continue
        p = root / rel
        if p.suffix in TEXT:
            try:
                writes[new] = mentions(relink(p.read_text(), str(Path(rel).parent), str(Path(new).parent), moves), moves)
            except UnicodeDecodeError:
                writes[new] = p.read_bytes()
        else:
            writes[new] = p.read_bytes()
        stats["other_files"] += 1
    edits: dict[str, str] = {}
    for p in root.rglob("*"):
        rel = str(p.relative_to(root))
        if not p.is_file() or rel in files_only or p.suffix not in TEXT or rel.startswith((".git/", ".telltale/")) or "/node_modules/" in rel:
            continue
        try:
            body = p.read_text()
        except (UnicodeDecodeError, OSError):
            continue
        d = str(Path(rel).parent)
        d = "" if d == "." else d
        new_body = mentions(relink(body, d, d, moves), moves)
        if new_body != body:
            edits[rel] = new_body
    stats["relinked"] = len(edits)

    print(f"{'would migrate' if dry_run else 'migrated'}: {stats['specs']} specs ({stats['rows']} rows), "
          f"{stats['phase_logs']} phase logs ({stats['entries']} entries; {stats['from']} rows linked to the proposal they answer), "
          f"{stats['other_files']} other files moved, {stats['relinked']} files elsewhere relinked")
    if dry_run:
        return 0
    for new, content in writes.items():
        dest = root / new
        dest.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            dest.write_bytes(content)
        else:
            dest.write_text(content)
    for rel, body in edits.items():
        (root / rel).write_text(body)
    for rel in files_only:
        (root / rel).unlink()
    for d in (src, logs):
        if d.is_dir():
            for sub in sorted((x for x in d.rglob("*") if x.is_dir()), reverse=True):
                if not any(sub.iterdir()):
                    sub.rmdir()
            if not any(d.iterdir()):
                d.rmdir()
    rep = core.check(root)
    print(f"telltale check after the move: {len(rep.problems)} problem(s)" + ("" if not rep.problems else "; first: " + rep.problems[0]))
    if stats["rows"]:
        print("next: telltale audit lists the specs with LOCKED rows. No migrated log checked them against the code as it "
              "stands; a fresh subagent per spec does, and each contradiction waits in telltale pending")
    return 0
