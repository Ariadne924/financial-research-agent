"""Cross-platform contract tests for project-local skill loading."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent.skill_loader import load_skills


class SkillLoaderTests(unittest.TestCase):
    def test_accepts_windows_line_endings(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            skill_directory = root / "research-planner"
            skill_directory.mkdir()
            (skill_directory / "SKILL.md").write_bytes(
                b"---\r\nname: research-planner\r\ndescription: test\r\n---\r\n\r\nDo work.\r\n"
            )

            loaded = load_skills(root, ["research-planner"])

            self.assertEqual(loaded[0].version.name, "research-planner")
            self.assertEqual(loaded[0].instructions, "Do work.")

    def test_accepts_utf8_bom_without_changing_source_hash(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            skill_directory = root / "research-planner"
            skill_directory.mkdir()
            raw = (
                b"\xef\xbb\xbf---\nname: research-planner\ndescription: test\n---\n\nDo work.\n"
            )
            (skill_directory / "SKILL.md").write_bytes(raw)

            loaded = load_skills(root, ["research-planner"])

            self.assertEqual(
                loaded[0].version.sha256,
                __import__("hashlib").sha256(raw).hexdigest(),
            )


if __name__ == "__main__":
    unittest.main()
