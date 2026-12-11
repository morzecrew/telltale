"""The YAML subset telltale writes reads back to the same value, and a reader outside it is refused."""

from __future__ import annotations

import random
import unittest

import support  # noqa: F401  (puts the plugin's package on the path)
from telltale import yamlish

TRICKY = [
    "", "true", "123", "1.5", "2026-12-10T10:00:00Z", "#hash", "a #b", "key: value", "- dash", "@at", "`tick`",
    " leading", "trailing ", "line one\n\n  indented\nlast\n", "\n\nlead blank", "ends\n\n\n", "tab\there\n",
    "\n", " \n", "quote \" and ' both", "x" * 200, "ünïcödé — dash", "{not: a map}", "[not, a list]", "|", ">",
]


class RoundTrip(unittest.TestCase):
    def test_tricky_strings_come_back_unchanged(self) -> None:
        for s in TRICKY:
            for doc in ({"k": s}, {"l": [s]}, {"l": [{"z": s, "w": [s]}]}):
                with self.subTest(s=s, doc=doc):
                    self.assertEqual(yamlish.load(yamlish.dump(doc)), doc)

    def test_random_strings_come_back_unchanged(self) -> None:
        rng = random.Random(20261210)
        alphabet = "ab :#-|\"'\n\t {}[]>&*!%@`,.?xyz0123456789\n  _/()+"
        for _ in range(3000):
            s = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 80)))
            doc = {"k": s, "l": [s, {"z": s}]}
            self.assertEqual(yamlish.load(yamlish.dump(doc)), doc, repr(s))

    def test_integers_lists_and_empties(self) -> None:
        doc = {"spec": 7, "decisions": [], "m": {}, "rows": [{"id": 1, "paths": ["a/**", "b.go"]}]}
        self.assertEqual(yamlish.load(yamlish.dump(doc)), doc)

    def test_pyyaml_reads_the_same_values(self) -> None:
        try:
            import yaml  # type: ignore[import-untyped]
        except ImportError:
            self.skipTest("PyYAML not installed")
        for s in TRICKY:
            doc = {"k": s, "l": [{"z": s}]}
            self.assertEqual(yaml.safe_load(yamlish.dump(doc)), doc, repr(s))


class Refusals(unittest.TestCase):
    def test_flow_and_anchor_syntax_is_refused_by_line(self) -> None:
        for text in ("a: [1, 2]\n", "a: {b: 1}\n", "a: &x 1\n", "a: 'single'\n"):
            with self.subTest(text=text), self.assertRaises(yamlish.YamlError):
                yamlish.load(text)

    def test_duplicate_keys_are_refused(self) -> None:
        with self.assertRaisesRegex(yamlish.YamlError, "duplicate key"):
            yamlish.load("a: 1\na: 2\n")

    def test_booleans_are_not_written(self) -> None:
        with self.assertRaises(yamlish.YamlError):
            yamlish.dump({"a": True})


if __name__ == "__main__":
    unittest.main()
