"""The YAML telltale writes, and a reader for it, with the standard library only.

The subset: mappings, sequences of scalars or mappings, integers, plain and
double-quoted strings, and literal block strings (`|`, `|-`, `|+`, with an
indent indicator when the text starts with a space). Anything telltale writes
reads back to the same value; a file outside the subset is refused by line.
"""

from __future__ import annotations

import json
import re
from typing import Any

PLAIN = re.compile(r"^[A-Za-z0-9_/(][A-Za-z0-9_ ./@#()+:,-]*$")
RESERVED = {"", "true", "false", "null", "yes", "no", "on", "off", "~"}


class YamlError(ValueError):
    pass


def _scalar(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        raise YamlError(f"cannot write {value!r}: telltale files hold strings, integers, lists and mappings")
    if isinstance(value, int):
        return str(value)
    s = str(value)
    if s == s.strip() and PLAIN.match(s) and s.lower() not in RESERVED and not s.endswith(":") and ": " not in s and " #" not in s and not re.match(r"[-+.\d]", s):  # YAML 1.1 reads those as numbers or dates
        return s
    return json.dumps(s, ensure_ascii=False)


def _block(s: str, indent: int) -> list[str]:
    trailing = len(s) - len(s.rstrip("\n"))
    chomp = "-" if trailing == 0 else ("" if trailing == 1 else "+")
    body = s[: len(s) - trailing] if trailing else s
    lines = body.split("\n") + [""] * (trailing - 1 if trailing > 1 else 0)
    first = next((line for line in lines if line), "")
    hint = "2" if first.startswith(" ") else ""  # content starting with a space needs the indent stated
    pad = " " * (indent + 2)
    return ["|" + hint + chomp] + [pad + line if line else "" for line in lines]


def _wants_block(s: str) -> bool:
    if re.search(r"[ \t](\n|$)", s) or not s.strip("\n"):  # trailing spaces do not survive a block; quote instead
        return False
    return "\n" in s or len(s) > 72


def _emit(value: Any, indent: int) -> list[str]:
    pad = " " * indent
    out: list[str] = []
    if isinstance(value, dict):
        for k, v in value.items():
            key = _scalar(k)
            if isinstance(v, dict) and v:
                out.append(f"{pad}{key}:")
                out.extend(_emit(v, indent + 2))
            elif isinstance(v, list) and v:
                out.append(f"{pad}{key}:")
                out.extend(_emit(v, indent))
            elif isinstance(v, (list, dict)):
                out.append(f"{pad}{key}: {'[]' if isinstance(v, list) else '{}'}")
            elif isinstance(v, str) and _wants_block(v):
                first, *rest = _block(v, indent)
                out.append(f"{pad}{key}: {first}")
                out.extend(rest)
            else:
                out.append(f"{pad}{key}: {_scalar(v)}")
        return out
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict) and item:
                inner = _emit(item, indent + 2)
                out.append(f"{pad}- {inner[0].lstrip()}")
                out.extend(inner[1:])
            elif isinstance(item, (list, dict)):
                raise YamlError("telltale files do not nest a list directly in a list")
            elif isinstance(item, str) and _wants_block(item):
                first, *rest = _block(item, indent)
                out.append(f"{pad}- {first}")
                out.extend(rest)
            else:
                out.append(f"{pad}- {_scalar(item)}")
        return out
    raise YamlError("the top of a telltale file is a mapping")


def dump(value: dict[str, Any]) -> str:
    return "\n".join(_emit(value, 0)) + "\n"


# --- reading -------------------------------------------------------------------


class _Reader:
    def __init__(self, text: str) -> None:
        self.lines = text.split("\n")
        if self.lines and self.lines[-1] == "":
            self.lines.pop()
        self.i = 0

    def fail(self, why: str) -> YamlError:
        return YamlError(f"line {self.i + 1}: {why}")

    def skip(self) -> None:
        while self.i < len(self.lines) and (not self.lines[self.i].strip() or self.lines[self.i].lstrip().startswith("#")):
            self.i += 1

    def indent_here(self) -> int:
        line = self.lines[self.i]
        return len(line) - len(line.lstrip(" "))

    def value(self, indent: int) -> Any:
        self.skip()
        if self.i >= len(self.lines):
            return None
        if self.lines[self.i].lstrip().startswith("- ") or self.lines[self.i].strip() == "-":
            return self.seq(self.indent_here())
        return self.mapping(self.indent_here())

    def mapping(self, indent: int, first: str | None = None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        while True:
            if first is None:
                self.skip()
                if self.i >= len(self.lines) or self.indent_here() < indent:
                    return out
                if self.indent_here() > indent:
                    raise self.fail("unexpected indentation")
                text = self.lines[self.i].strip()
                if text.startswith("- "):
                    return out
            else:
                text, first = first, None
            m = re.match(r'^("(?:[^"\\]|\\.)*"|[^:"]+?):(?:\s+(.*))?$', text)
            if not m:
                raise self.fail(f"expected 'key: value', got {text[:40]!r}")
            key = json.loads(m.group(1)) if m.group(1).startswith('"') else m.group(1)
            if key in out:
                raise self.fail(f"duplicate key {key!r}")
            rest = m.group(2)
            self.i += 1
            if rest is None or rest == "":
                self.skip()
                if self.i < len(self.lines) and self.lines[self.i].lstrip().startswith("- ") and self.indent_here() >= indent:
                    out[key] = self.seq(self.indent_here())
                elif self.i < len(self.lines) and self.indent_here() > indent:
                    out[key] = self.mapping(self.indent_here())
                else:
                    out[key] = ""
            else:
                out[key] = self.inline(rest, indent)

    def seq(self, indent: int) -> list[Any]:
        out: list[Any] = []
        while True:
            self.skip()
            if self.i >= len(self.lines) or self.indent_here() != indent or not self.lines[self.i].lstrip().startswith("-"):
                return out
            text = self.lines[self.i].strip()[1:].lstrip()
            if re.match(r'^("(?:[^"\\]|\\.)*"|[A-Za-z0-9_]+[^:"]*?):(\s|$)', text):
                out.append(self.mapping(indent + 2, first=text))
            else:
                self.i += 1
                out.append(self.inline(text, indent))

    def inline(self, text: str, indent: int) -> Any:
        if text in ("[]", "{}"):
            return [] if text == "[]" else {}
        m = re.match(r"^\|([1-9]?)([-+]?)$", text)
        if m:
            return self.block(indent, int(m.group(1)) if m.group(1) else None, m.group(2))
        if text.startswith('"'):
            try:
                return json.loads(text)
            except json.JSONDecodeError as e:
                raise YamlError(f"line {self.i}: bad quoted string ({e.msg})") from e
        if re.fullmatch(r"[-+]?\d+", text):
            return int(text)
        if text.startswith(("'", "[", "{", "&", "*", "!", ">", "|")):
            raise YamlError(f"line {self.i}: {text[:20]!r} is outside the YAML telltale writes")
        return text

    def block(self, indent: int, hint: int | None, chomp: str) -> str:
        lines: list[str] = []
        content = indent + hint if hint else None
        while self.i < len(self.lines):
            line = self.lines[self.i]
            if line.strip() == "":
                lines.append("")
                self.i += 1
                continue
            here = len(line) - len(line.lstrip(" "))
            if content is None:
                if here <= indent:
                    break
                content = here
            if here < content:
                break
            lines.append(line[content:])
            self.i += 1
        while lines and lines[-1] == "" and self.i <= len(self.lines):
            # trailing blank lines belong to the block only under '+'; give the rest back
            if chomp == "+":
                break
            lines.pop()
        text = "\n".join(lines)
        if chomp == "-":
            return text.rstrip("\n") if not lines else text
        if chomp == "":
            return text + "\n"
        return text + "\n"


def load(text: str) -> dict[str, Any]:
    reader = _Reader(text)
    reader.skip()
    if reader.i >= len(reader.lines):
        return {}
    value = reader.value(0)
    reader.skip()
    if reader.i < len(reader.lines):
        raise reader.fail("text after the document")
    if not isinstance(value, dict):
        raise YamlError("the top of a telltale file is a mapping")
    return value
