"""Executable dependency rules for the documented project layers."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ArchitectureTests(unittest.TestCase):
    def test_computation_layer_does_not_depend_on_agent_runtime(self) -> None:
        violations = []
        for layer in ("financial_core", "computation"):
            for path in sorted((ROOT / layer).rglob("*.py")):
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    module = ""
                    if isinstance(node, ast.ImportFrom):
                        module = node.module or ""
                    elif isinstance(node, ast.Import):
                        module = node.names[0].name if node.names else ""
                    if module == "agent" or module.startswith("agent."):
                        violations.append(
                            f"{path.relative_to(ROOT)}:{node.lineno} imports {module}"
                        )

        self.assertEqual(violations, [], "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
