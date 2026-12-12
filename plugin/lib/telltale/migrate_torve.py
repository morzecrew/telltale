"""torve's specs into telltale's: telltale migrate --from torve.

Each .torve/specs/S-NNNN/ (and .torve/archive/S-NNNN/) becomes .telltale/specs/NNNN-slug/ with the same number:
document.yaml and phasing.yaml become design.md, and decisions.yaml the rows, numbered as torve numbered them (D-3 is
row 3; a retired id stays a gap, never reused). A row's consequence, check and successor go into its text; its rationale
and citations into the design's Decisions section. Amendments and execution landings are not carried: design.md names the
commit whose git history holds them. torve's own files beside its specs (config, schemas) are left for the owner.

Reading torve's YAML needs PyYAML; nothing else in telltale does.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from . import core, yamlish

QUALIFIED = [
    (re.compile(r"\bS-(\d{4})/D-(\d+)\b"), r"Spec \1 row \2"),
    (re.compile(r"\bS-(\d{4})/P-(\d+)\b"), r"Spec \1 phase \2"),
    (re.compile(r"\bS-(\d{4})/([IQA])-(\d+)\b"), r"Spec \1 \2-\3"),
    (re.compile(r"\bS-(\d{4})/([a-z_]+)\b"), r"Spec \1 (\2)"),
    (re.compile(r"\bS-(\d{4})\b"), r"Spec \1"),
]
LOCAL_ROW = re.compile(r"(?<![\w/-])D-(\d+)\b")
STATUS = {
    ("accepted", "complete"): "✅ Complete",
    ("accepted", "partial"): "🚧 In progress",
    ("accepted", "none"): "✅ Accepted, not built yet",
    ("draft", "complete"): "✅ Complete; built before torve's document was accepted",
}


def load_yaml(path: Path) -> Any:
    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError:
        raise core.TelltaleError("reading torve's YAML needs PyYAML: python3 -m pip install --user pyyaml "
                                 "(telltale itself never needs it)") from None
    return yaml.safe_load(path.read_text()) if path.exists() else None


def rewrite(text: str, ids: set[int]) -> str:
    """torve's identifiers as telltale names them: S-0002/D-9 is Spec 0002 row 9; a bare D-n is a row of this spec."""
    for pattern, repl in QUALIFIED:
        text = pattern.sub(repl, text)
    return LOCAL_ROW.sub(lambda m: f"row {m.group(1)}" if int(m.group(1)) in ids else m.group(0), text)


def status(doc: dict[str, Any], archived: bool) -> str:
    state, built = str(doc.get("status")), str(doc.get("implementation") or "none")
    if archived or state == "superseded":
        after = doc.get("superseded_by")
        return "⛔ Superseded" + (f" by {rewrite(str(after), set())}" if after else "")
    if state == "draft" and built != "complete":
        return "📝 Draft"
    return STATUS.get((state, built), f"{state}, implementation {built} (torve's words)")


def heading(key: Any) -> str:
    """A torve key as a heading: current_state reads Current state."""
    words = str(key).replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def sentence(text: Any) -> str:
    """One line, ending in its full stop, so what follows it reads as another sentence."""
    s = " ".join(str(text).split())
    return s if s.endswith((".", "!", "?", ":")) else s + "."


def ids_of(items: list[Any] | None) -> list[int]:
    return [int(str(x)[2:]) for x in items or [] if re.fullmatch(r"D-\d+", str(x))]


def header(doc: dict[str, Any], number: int, title: str, archived: bool, after: list[str]) -> list[str]:
    change = doc.get("change") or {}
    scope = str(doc.get("kind") or "design") + (f"; change {change.get('type')}({change.get('scope')})" if change else "")
    related = [f"{word} {', '.join(rewrite(str(x), set()) for x in doc.get(key) or [])}"
               for key, word in (("depends_on", "depends on"), ("informed_by", "informed by"), ("supersedes", "supersedes"))
               if doc.get(key)]
    if after:
        related.append("builds on " + ", ".join(rewrite(x, set()) for x in after))
    return [f"# Spec {number:04d} — {title}", "", f"- **Status:** {status(doc, archived)}",
            f"- **Scope:** {scope}. Moved from torve's `{doc.get('id')}`.", f"- **Related:** {'; '.join(related) or 'none'}",
            "", "---", ""]


def phase_md(p: dict[str, Any], ids: set[int]) -> str:
    def one(x: Any) -> str:
        return " ".join(str(x).split())

    parts = [f"- **P{p.get('phase')} — {one(p.get('title', ''))}.** {rewrite(one(p.get('intent', '')), ids)}"]
    if p.get("scope"):
        parts.append("Scope: " + ", ".join(f"`{s}`" for s in p["scope"]) + ".")
    if p.get("acceptance"):
        parts.append("Acceptance: " + "; ".join(f"`{one(a)}`" for a in p["acceptance"]) + ".")
    if p.get("depends_on"):
        parts.append("Waits on " + ", ".join(f"P{d}" for d in p["depends_on"]) + ".")
    return " ".join(parts)


def design_md(doc: dict[str, Any], dec: dict[str, Any], phasing: dict[str, Any], number: int, title: str, archived: bool,
              ids: set[int], commit: str) -> str:
    md = header(doc, number, title, archived, [str(x) for x in phasing.get("after") or []])
    n = 0

    def section(name: str, body: str | None) -> None:
        nonlocal n
        if body and body.strip():
            n += 1
            md.extend([f"## {n}. {name}", "", rewrite(body.strip(), ids), ""])

    def text(key: str) -> str:
        return str(doc.get(key) or "")

    section("Summary", text("summary"))
    section("Motivation", text("motivation"))
    section("Current state", text("current_state"))
    section("Goals / Non-goals", "\n\n".join(f"**{h}**\n\n{text(k).strip()}" for k, h in (("goals", "Goals"), ("non_goals", "Non-goals"))
                                             if text(k).strip()))
    if doc.get("design"):
        n += 1
        md.extend([f"## {n}. Design", ""])
        for i, d in enumerate(doc["design"], 1):
            md.extend([f"### {n}.{i} {heading(d.get('key'))}", "", rewrite(str(d.get("md") or "").strip(), ids), ""])
    section("Tests", text("tests"))
    section("Docs", text("docs"))
    section("Out of scope", text("out_of_scope"))
    section("Risks", text("risks"))
    for s in doc.get("sections") or []:
        section(heading(s.get("key")), str(s.get("md") or ""))
    section("Alternatives", "\n".join(f"- {' '.join(str(a.get('option', '')).split())} Rejected because "
                                      f"{' '.join(str(a.get('rejected_because', '')).split())}" for a in doc.get("alternatives") or []))
    section("Questions torve recorded", "\n".join(
        f"- **{q.get('id')}.** {' '.join(str(q.get('text', '')).split())}"
        + (f" (settled by {rewrite(str(q['settled_by']), ids)})" if q.get("settled_by") else f" ({q.get('status', 'open')})")
        for q in doc.get("questions") or []))
    section("Invariants", "\n".join(
        f"- **{i.get('id')}.** {' '.join(str(i.get('statement', '')).split())}"
        + (f" Governs {', '.join(f'`{p}`' for p in i['paths'])}." if i.get("paths") else "")
        + (f" Checked by `{i['check']}`." if i.get("check") else "") for i in dec.get("invariants") or []))
    n += 1
    md.extend([f"## {n}. Decisions", "", core.POINTER, ""])
    why = [f"- **Row {str(r['id'])[2:]}.** {rewrite(sentence(r['rationale']), ids)}"
           + (f" Cites {', '.join(rewrite(str(c), ids) for c in r['cites'])}." if r.get("cites") else "")
           for r in dec.get("decisions") or [] if str(r.get("rationale") or "").strip()]
    if why:
        md.extend(["Each row's rationale, as torve recorded it:", "", *why, ""])
    retired = ids_of(dec.get("retired"))
    if retired:
        md.extend([f"torve retired {', '.join(f'row {i}' for i in retired)}; the numbers stay unused.", ""])
    if phasing.get("phasing"):
        n += 1
        md.extend([f"## {n}. Phasing", "", *(phase_md(p, ids) for p in phasing["phasing"]), ""])
    md.extend([(f"This spec was moved from torve's `{doc.get('id')}` at commit {commit}; its amendments and execution "
                "landings stay in git there."), ""])
    return "\n".join(md)


def row_of(r: dict[str, Any], ids: set[int]) -> dict[str, Any]:
    text = rewrite(str(r.get("text") or "").strip(), ids)
    if str(r.get("consequence") or "").strip():
        text += f"\n\nConsequence: {rewrite(' '.join(str(r['consequence']).split()).rstrip('.'), ids)}."
    if r.get("check"):
        text += f"\n\nChecked by `{' '.join(str(r['check']).split())}`."
    if r.get("superseded_by"):
        text += f"\n\nSuperseded by {rewrite(str(r['superseded_by']), ids)}."
    row: dict[str, Any] = {"id": int(str(r["id"])[2:]), "grade": str(r.get("grade") or "ASSUMED").upper(), "text": text}
    if r.get("paths"):
        row["paths"] = [str(p) for p in r["paths"]]
    return row


def sources(root: Path) -> list[tuple[Path, bool]]:
    found = []
    for where, archived in (("specs", False), ("archive", True)):
        d = root / ".torve" / where
        if d.is_dir():
            found += [(p, archived) for p in sorted(d.iterdir()) if p.is_dir() and re.fullmatch(r"S-\d{4}", p.name)]
    return sorted(found, key=lambda x: x[0].name)


def run(root: Path, dry_run: bool = False) -> int:
    found = sources(root)
    if not found:
        print("nothing to migrate: no .torve/specs/S-NNNN/ or .torve/archive/S-NNNN/")
        return 0
    have = {s.number for s in core.all_specs(root)}
    clash = [p.name for p, _ in found if int(p.name[2:]) in have]
    if clash:
        print(f"telltale: .telltale/specs/ already holds {', '.join(clash[:5])}; nothing moved")
        return 1
    commit = (core.git(root, "rev-parse", "--short", "HEAD") or "HEAD").strip()
    writes: dict[Path, str] = {}
    stats = {"specs": 0, "archived": 0, "rows": 0, "locked": 0, "phases": 0}
    for path, archived in found:
        doc = load_yaml(path / "document.yaml") or {}
        dec = load_yaml(path / "decisions.yaml") or {}
        phasing = load_yaml(path / "phasing.yaml") or {}
        number = int(path.name[2:])
        title = " ".join(str(doc.get("title") or path.name).split())
        ids = {int(str(r["id"])[2:]) for r in dec.get("decisions") or []} | set(ids_of(dec.get("retired")))
        rows = [row_of(r, ids) for r in dec.get("decisions") or []]
        folder = core.specs_dir(root) / f"{number:04d}-{core.slugify(title)}"
        writes[folder / "design.md"] = design_md(doc, dec, phasing, number, title, archived, ids, commit)
        writes[folder / "decisions.yaml"] = core.rows_header(number) + yamlish.dump({"spec": number, "decisions": rows})
        stats["specs"] += 1
        stats["archived"] += archived
        stats["rows"] += len(rows)
        stats["locked"] += sum(1 for r in rows if r["grade"] == "LOCKED")
        stats["phases"] += len(phasing.get("phasing") or [])
    print(f"{'would migrate' if dry_run else 'migrated'}: {stats['specs']} torve specs ({stats['archived']} from the archive), "
          f"{stats['rows']} rows ({stats['locked']} LOCKED), {stats['phases']} phases into the designs")
    if dry_run:
        return 0
    for dest, content in writes.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content)
    for path, _ in found:
        shutil.rmtree(path)
    for where in ("specs", "archive"):
        d = root / ".torve" / where
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    rep = core.check(root)
    print(f"telltale check after the move: {len(rep.problems)} problem(s)" + ("" if not rep.problems else "; first: " + rep.problems[0]))
    left = sorted(p.name for p in (root / ".torve").iterdir()) if (root / ".torve").is_dir() else []
    if left:
        print(f"left in .torve/, torve's own: {', '.join(left)}. Remove them when the repository no longer runs torve")
    cited = [f for f in (core.git(root, "grep", "-l", "-E", r"S-[0-9]{4}/D-[0-9]+", "--", ".", ":(exclude).torve", ":(exclude).telltale")
                         or "").splitlines()]
    if cited:
        print(f"{len(cited)} file(s) still cite torve's ids, such as {cited[0]}: S-NNNN/D-n reads as Spec NNNN row n")
    if stats["locked"]:
        print("next: telltale audit lists the specs with LOCKED rows. No migrated log checked them against the code as it "
              "stands; a fresh subagent per spec does, and each contradiction waits in telltale pending")
    return 0
