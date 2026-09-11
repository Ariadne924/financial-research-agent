"""Reproducible, inspectable run artifacts."""

import json
from pathlib import Path

from agent.schemas import RunResult


class RunStore:
    def __init__(self, root: Path):
        self.root = root

    def save(self, result: RunResult) -> Path:
        run_dir = self.root / result.run_id
        run_dir.mkdir(parents=True, exist_ok=False)
        self._write_json(run_dir / "task.json", result.task.model_dump(mode="json"))
        self._write_json(
            run_dir / "plan.json",
            None if result.plan is None else result.plan.model_dump(mode="json"),
        )
        self._write_json(run_dir / "verification.json", result.verification.model_dump(mode="json"))
        if result.benchmark is not None:
            self._write_json(
                run_dir / "benchmark.json",
                result.benchmark.model_dump(mode="json"),
            )
        with (run_dir / "tool_calls.jsonl").open("w", encoding="utf-8") as handle:
            for item in result.tool_results:
                handle.write(json.dumps(item.model_dump(mode="json"), ensure_ascii=False) + "\n")
        with (run_dir / "fact_ledger.jsonl").open("w", encoding="utf-8") as handle:
            for item in result.fact_ledger:
                handle.write(json.dumps(item.model_dump(mode="json"), ensure_ascii=False) + "\n")
        with (run_dir / "model_calls.jsonl").open("w", encoding="utf-8") as handle:
            for item in result.model_calls:
                handle.write(json.dumps(item.model_dump(mode="json"), ensure_ascii=False) + "\n")
        with (run_dir / "events.jsonl").open("w", encoding="utf-8") as handle:
            for item in result.events:
                handle.write(json.dumps(item.model_dump(mode="json"), ensure_ascii=False) + "\n")
        report_lines = ["# 智能体研究输出", "", f"- 运行：`{result.run_id}`", ""]
        for claim in result.publishable_claims:
            refs = "、".join(claim.evidence_ids) or "无"
            report_lines.append(f"- **{claim.kind}** {claim.text}（证据：{refs}）")
        if not result.publishable_claims:
            report_lines.append("- 没有通过可信性门禁的可发布结论。")
        if result.benchmark is not None:
            benchmark = result.benchmark
            report_lines.extend(
                [
                    "",
                    "## 基本面必查基准",
                    "",
                    f"- 覆盖率：{benchmark.coverage_rate:.0%}",
                    f"- 完整结论允许：{'是' if benchmark.full_conclusion_allowed else '否'}",
                    f"- 自主延伸允许：{'是' if benchmark.free_extension_allowed else '否'}",
                    "",
                ]
            )
            for declaration in benchmark.declarations:
                label = benchmark.dimension_labels.get(
                    declaration.dimension_id, declaration.dimension_id
                )
                evidence_ids = "、".join(declaration.evidence_ids) or "无"
                report_lines.append(
                    f"- **{label}** `{declaration.status.value}`："
                    f"{declaration.reason}（证据：{evidence_ids}）"
                )
            if benchmark.unchecked_dimensions:
                report_lines.append("- 未检查：" + "、".join(benchmark.unchecked_dimensions))
            if benchmark.unknown_dimensions:
                report_lines.append("- 证据缺口：" + "、".join(benchmark.unknown_dimensions))
        (run_dir / "final_report.md").write_text("\n".join(report_lines), encoding="utf-8")
        manifest = result.model_copy(update={"manifest_path": str(run_dir / "manifest.json")})
        self._write_json(run_dir / "manifest.json", manifest.model_dump(mode="json"))
        return run_dir / "manifest.json"

    @staticmethod
    def _write_json(path: Path, value) -> None:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
