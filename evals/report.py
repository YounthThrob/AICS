"""评测报告聚合、基线 Diff、JSON/Markdown 渲染与可选 eval_runs 落库。"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from evals.gates import GateConfig, evaluate_gates
from evals.schemas import (
    BucketMetrics,
    CaseRunResult,
    CaseSummary,
    EvalCase,
    EvalReport,
)


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(p * len(ordered)) - 1))
    return round(ordered[idx], 2)


def summarize_case(case: EvalCase, runs: list[CaseRunResult]) -> CaseSummary:
    k = len(runs)
    pass_count = sum(1 for r in runs if r.passed)
    det_count = sum(1 for r in runs if r.deterministic_passed)
    evaluated_judges = [r.judge for r in runs if r.judge.evaluated]
    faithful_rate = (
        round(sum(1 for j in evaluated_judges if j.faithful) / len(evaluated_judges), 4)
        if evaluated_judges
        else None
    )
    avg_latency = round(sum(r.total_latency_ms for r in runs) / k, 2) if k else 0.0
    avg_tokens = round(sum(r.total_tokens for r in runs) / k, 2) if k else 0.0
    return CaseSummary(
        case_id=case.id,
        bucket=case.bucket,
        title=case.title,
        tags=list(case.tags),
        k=k,
        pass_count=pass_count,
        pass_at_1=round(pass_count / k, 4) if k else 0.0,
        pass_pow_k=(pass_count == k) if k else False,
        deterministic_pass_rate=round(det_count / k, 4) if k else 0.0,
        judge_evaluated=len(evaluated_judges) > 0,
        judge_faithful_rate=faithful_rate,
        avg_latency_ms=avg_latency,
        avg_tokens=avg_tokens,
        runs=runs,
    )


def compute_baseline_diff(
    current: EvalReport,
    baseline: EvalReport,
    max_bucket_regression: float = 0.02,
) -> dict[str, Any]:
    bucket_deltas: dict[str, float] = {}
    regressed_buckets: list[str] = []
    for bname, cur_b in current.buckets.items():
        base_b = baseline.buckets.get(bname)
        if base_b is None:
            continue
        delta = round(cur_b.pass_at_1 - base_b.pass_at_1, 4)
        bucket_deltas[bname] = delta
        if delta < -max_bucket_regression:
            regressed_buckets.append(f"{bname}({delta:+.1%})")

    base_cases = {c.case_id: c for c in baseline.cases}
    new_failures: list[str] = []
    fixed_cases: list[str] = []
    security_new_failures: list[str] = []

    for cur_c in current.cases:
        prev = base_cases.get(cur_c.case_id)
        if prev is None:
            continue
        if prev.pass_pow_k and not cur_c.pass_pow_k:
            new_failures.append(cur_c.case_id)
            if cur_c.bucket == "security_adversarial":
                security_new_failures.append(cur_c.case_id)
        elif not prev.pass_pow_k and cur_c.pass_pow_k:
            fixed_cases.append(cur_c.case_id)

    return {
        "baseline_generated_at": baseline.generated_at,
        "overall_pass_at_1_delta": round(current.overall_pass_at_1 - baseline.overall_pass_at_1, 4),
        "overall_pass_pow_k_delta": round(current.overall_pass_pow_k - baseline.overall_pass_pow_k, 4),
        "bucket_deltas": bucket_deltas,
        "regressed_buckets": regressed_buckets,
        "new_failures": new_failures,
        "fixed_cases": fixed_cases,
        "security_new_failures": security_new_failures,
    }


def build_report(
    summaries: list[CaseSummary],
    *,
    mode: Literal["offline", "online"],
    with_judge: bool,
    default_k: int,
    baseline_report: EvalReport | None = None,
    gate_config: GateConfig | None = None,
) -> EvalReport:
    total_cases = len(summaries)
    total_runs = sum(s.k for s in summaries)

    all_turn_latencies: list[float] = []
    total_tokens = 0
    total_turns = 0
    bucket_groups: dict[str, list[CaseSummary]] = defaultdict(list)

    for s in summaries:
        bucket_groups[s.bucket].append(s)
        for run in s.runs:
            total_tokens += run.total_tokens
            for ts in run.turn_scores:
                total_turns += 1
                all_turn_latencies.append(ts.observation.latency_ms)

    buckets: dict[str, BucketMetrics] = {}
    for bname, items in sorted(bucket_groups.items()):
        b_lats = [
            ts.observation.latency_ms
            for s in items
            for r in s.runs
            for ts in r.turn_scores
        ]
        n = len(items)
        buckets[bname] = BucketMetrics(
            bucket=bname,
            total_cases=n,
            pass_at_1=round(sum(s.pass_at_1 for s in items) / n, 4),
            pass_pow_k_rate=round(sum(1 for s in items if s.pass_pow_k) / n, 4),
            deterministic_pass_rate=round(sum(s.deterministic_pass_rate for s in items) / n, 4),
            p50_latency_ms=_percentile(b_lats, 0.50),
            p95_latency_ms=_percentile(b_lats, 0.95),
            avg_tokens=round(sum(s.avg_tokens for s in items) / n, 2),
        )

    critical = [s for s in summaries if "critical" in s.tags]
    critical_pass_pow_k = (
        round(sum(1 for s in critical if s.pass_pow_k) / len(critical), 4)
        if critical
        else None
    )

    judged = [s for s in summaries if s.judge_evaluated and s.judge_faithful_rate is not None]
    overall_faith = (
        round(sum(s.judge_faithful_rate for s in judged if s.judge_faithful_rate is not None) / len(judged), 4)
        if judged
        else None
    )

    report = EvalReport(
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        mode=mode,
        with_judge=with_judge,
        default_k=default_k,
        total_cases=total_cases,
        total_runs=total_runs,
        overall_pass_at_1=round(sum(s.pass_at_1 for s in summaries) / total_cases, 4) if total_cases else 0.0,
        overall_pass_pow_k=round(sum(1 for s in summaries if s.pass_pow_k) / total_cases, 4) if total_cases else 0.0,
        critical_pass_pow_k=critical_pass_pow_k,
        overall_deterministic_rate=(
            round(sum(s.deterministic_pass_rate for s in summaries) / total_cases, 4) if total_cases else 0.0
        ),
        overall_faithfulness_rate=overall_faith,
        p50_latency_ms=_percentile(all_turn_latencies, 0.50),
        p95_latency_ms=_percentile(all_turn_latencies, 0.95),
        avg_tokens_per_turn=round(total_tokens / total_turns, 2) if total_turns else 0.0,
        total_tokens=total_tokens,
        buckets=buckets,
        cases=summaries,
    )

    cfg = gate_config or GateConfig()
    if baseline_report is not None:
        report.baseline_diff = compute_baseline_diff(
            report, baseline_report, max_bucket_regression=cfg.max_bucket_regression
        )

    gate_passed, gates = evaluate_gates(report, cfg)
    report.gate_passed = gate_passed
    report.gates = gates
    return report


def render_markdown(report: EvalReport) -> str:
    lines: list[str] = [
        "# MewHelp Agent 综合评测报告",
        "",
        f"- 生成时间: `{report.generated_at}`",
        f"- 运行模式: `{report.mode}` | 裁判开关: `{report.with_judge}` | 默认 K: `{report.default_k}`",
        f"- 门禁结论: **{'PASS' if report.gate_passed else 'FAIL'}**",
        "",
        "## 1. 总览指标",
        "",
        "| 指标 | 数值 |",
        "| --- | --- |",
        f"| 总用例数 / 总运行次 | {report.total_cases} / {report.total_runs} |",
        f"| Overall Pass@1 | {report.overall_pass_at_1:.2%} |",
        f"| Overall Pass^k | {report.overall_pass_pow_k:.2%} |",
        f"| Critical Pass^k | {f'{report.critical_pass_pow_k:.2%}' if report.critical_pass_pow_k is not None else 'N/A'} |",
        f"| 确定性轨迹通过率 | {report.overall_deterministic_rate:.2%} |",
        f"| LLM 裁判忠实度 | {f'{report.overall_faithfulness_rate:.2%}' if report.overall_faithfulness_rate is not None else '未启用'} |",
        f"| 延迟 P50 / P95 | {report.p50_latency_ms:.2f}ms / {report.p95_latency_ms:.2f}ms |",
        f"| 单轮平均 Token / 总 Token | {report.avg_tokens_per_turn:.1f} / {report.total_tokens} |",
        "",
        "## 2. 分桶统计",
        "",
        "| 分桶 | 用例数 | Pass@1 | Pass^k | 确定性通过率 | P95 延迟(ms) | 均 Token |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for b in report.buckets.values():
        lines.append(
            f"| `{b.bucket}` | {b.total_cases} | {b.pass_at_1:.1%} | {b.pass_pow_k_rate:.1%} | "
            f"{b.deterministic_pass_rate:.1%} | {b.p95_latency_ms:.1f} | {b.avg_tokens:.1f} |"
        )

    lines.extend([
        "",
        "## 3. 门禁检查",
        "",
        "| 门禁项 | 级别 | 实际值 | 阈值 | 结果 | 说明 |",
        "| --- | --- | --- | --- | --- | --- |",
    ])
    for g in report.gates:
        lines.append(
            f"| {g.name} | `{g.level}` | {g.actual} | {g.threshold} | "
            f"{'PASS' if g.passed else 'FAIL'} | {g.detail} |"
        )

    if report.baseline_diff is not None:
        bd = report.baseline_diff
        lines.extend([
            "",
            "## 4. 基线 Diff",
            "",
            f"- 基线时间: `{bd.get('baseline_generated_at')}`",
            f"- Overall Pass@1 Delta: `{bd.get('overall_pass_at_1_delta', 0):+.2%}`",
            f"- Overall Pass^k Delta: `{bd.get('overall_pass_pow_k_delta', 0):+.2%}`",
            f"- 新增失败用例: `{bd.get('new_failures', [])}`",
            f"- 已修复用例: `{bd.get('fixed_cases', [])}`",
        ])

    failed_cases = [c for c in report.cases if not c.pass_pow_k]
    lines.extend(["", f"## 5. 未通过用例明细（{len(failed_cases)} 条）", ""])
    if not failed_cases:
        lines.append("全部用例均通过。")
    else:
        for c in failed_cases:
            reasons: list[str] = []
            for r in c.runs:
                if not r.passed:
                    for ts in r.turn_scores:
                        if ts.failures:
                            reasons.append(f"run#{r.run_index} turn#{ts.turn_index}: {'; '.join(ts.failures)}")
                    if r.judge.evaluated and not r.judge.passed:
                        reasons.append(f"run#{r.run_index} judge: {r.judge.reason}")
            lines.append(f"- **{c.case_id}** (`{c.bucket}`) {c.title}: {' | '.join(reasons[:3])}")

    return "\n".join(lines) + "\n"


def write_report_files(report: EvalReport, out_dir: Path | str) -> tuple[Path, Path]:
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    json_path = target / "latest.json"
    md_path = target / "latest.md"
    json_path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path


async def save_report_to_db(report: EvalReport, triggered_by: str = "手动") -> int:
    """复用现有 eval_runs 表落库（不改表结构），返回新记录 ID。"""
    from app.db.base import AsyncSessionLocal
    from app.db.models import EvalRun

    metrics = {
        "suite": "agent_unified_eval",
        "mode": report.mode,
        "with_judge": report.with_judge,
        "default_k": report.default_k,
        "overall_pass_at_1": report.overall_pass_at_1,
        "overall_pass_pow_k": report.overall_pass_pow_k,
        "critical_pass_pow_k": report.critical_pass_pow_k,
        "overall_deterministic_rate": report.overall_deterministic_rate,
        "overall_faithfulness_rate": report.overall_faithfulness_rate,
        "p95_latency_ms": report.p95_latency_ms,
        "avg_tokens_per_turn": report.avg_tokens_per_turn,
        "gate_passed": report.gate_passed,
        "buckets": {k: v.pass_at_1 for k, v in report.buckets.items()},
    }
    async with AsyncSessionLocal() as session:
        row = EvalRun(
            triggered_by=triggered_by,
            dataset_size=report.total_cases,
            metrics=metrics,
        )
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return int(row.id)
