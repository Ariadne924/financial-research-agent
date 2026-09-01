"""Load project-local research skills and pin their exact runtime versions."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from agent.schemas import SkillVersion


@dataclass(frozen=True)
class LoadedSkill:
    version: SkillVersion
    instructions: str


def load_skills(root: Path, names: list[str]) -> list[LoadedSkill]:
    loaded = []
    for name in names:
        path = (root / name / "SKILL.md").resolve()
        if root.resolve() not in path.parents:
            raise ValueError(f"Skill 路径越界：{name}")
        raw = path.read_bytes()
        # Git may materialize Markdown with CRLF on Windows runners.  Parse a
        # normalized view while hashing the original bytes for exact replay.
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        if not text.startswith("---\n"):
            raise ValueError(f"Skill 缺少 YAML frontmatter：{name}")
        parts = text.split("---", 2)
        if len(parts) != 3:
            raise ValueError(f"Skill frontmatter 未闭合：{name}")
        declared = re.search(r"(?m)^name:\s*([^\n]+)$", parts[1])
        if declared is None or declared.group(1).strip() != name:
            raise ValueError(f"Skill 名称与目录不一致：{name}")
        loaded.append(
            LoadedSkill(
                version=SkillVersion(
                    name=name,
                    sha256=hashlib.sha256(raw).hexdigest(),
                    path=str(path),
                ),
                instructions=parts[2].strip(),
            )
        )
    return loaded
