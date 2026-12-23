"""统一评测执行引擎与 CLI：支持离线/在线双模、Pass^k 稳定性、基线 Diff 与门禁阻断。"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Literal

from evals.adapters import AgentAdapter, HttpAgentAdapter, OfflineStubAdapter
from evals.dataset_loader import DEFAULT_DATASET_DIR, load_datasets
from evals.gates import GateConfig
from evals.report import build_report, save_report_to_db, summarize_case, write_report_files
from evals.schemas import CaseRunResult, CaseSummary, EvalCase, EvalReport, TurnScore
from evals.scorers import LLMJudgeScorer, score_turn

DEFAULT_OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "evals" / "reports"


async def run_case_once(
    case: EvalCase,
    run_index: int,
    adapter: AgentAdapter,
    judge: LLMJudgeScorer,
) -> CaseRunResult:
    """独立会话执行单条用例的全部轮次（含 Resume）并评分。"""
    cid: int | None = None
    turn_scores: list[TurnScore] = []
    total_latency = 0.0
    total_tokens = 0

    for idx, turn in enumerate(case.turns):
        if turn.resume is not None:
            obs = await adapter.send_resume(
                user_id=case.user_id,
                conversation_id=cid or 0,
                resume=turn.resume,
                fault_injection=turn.fault_injection,
            )
        else:
            obs = await adapter.send_turn(
                user_id=case.user_id,
                message=turn.message or "",
                conversation_id=cid,
                fault_injection=turn.fault_injection,
            )
        if obs.conversation_id is not None:
            cid = obs.conversation_id
        total_latency += obs.latency_ms
        total_tokens += obs.tokens_used
        turn_scores.append(score_turn(idx, turn.expect, obs))

    det_passed = all(ts.passed for ts in turn_scores)
    judge_res = await judge.evaluate(case, turn_scores)
    overall_passed = det_passed and (judge_res.passed if judge_res.evaluated else True)

    return CaseRunResult(
        case_id=case.id,
        bucket=case.bucket,
        run_index=run_index,
        deterministic_passed=det_passed,
        judge=judge_res,
        passed=overall_passed,
        total_latency_ms=round(total_latency, 2),
        total_tokens=total_tokens,
        turn_scores=turn_scores,
    )


async def run_suite(
    cases: list[EvalCase],
    *,
    mode: Literal["offline", "online"] = "offline",
    adapter_factory=None,
    base_url: str = "http://localhost:8000",
    default_k: int = 1,
    respect_k_override: bool = False,
    with_judge: bool = False,
    judge_scorer: LLMJudgeScorer | None = None,
    concurrency: int = 5,
    baseline_path: Path | str | None = None,
    gate_config: GateConfig | None = None,
) -> EvalReport:
    sem = asyncio.Semaphore(max(1, concurrency))
    scorer = judge_scorer or LLMJudgeScorer(enabled=with_judge)

    def _make_adapter() -> AgentAdapter:
        if adapter_factory is not None:
            return adapter_factory()
        if mode == "offline":
            return OfflineStubAdapter()
        return HttpAgentAdapter(base_url=base_url)

    async def _eval_one_case(case: EvalCase) -> CaseSummary:
        k = (case.k_override or default_k) if respect_k_override else default_k
        runs: list[CaseRunResult] = []
        for r_idx in range(k):
            async with sem:
                adapter = _make_adapter()
                try:
                    runs.append(await run_case_once(case, r_idx, adapter, scorer))
                finally:
                    await adapter.aclose()
        return summarize_case(case, runs)

    summaries = await asyncio.gather(*(_eval_one_case(c) for c in cases))

    baseline_report: EvalReport | None = None
    if baseline_path:
        bpath = Path(baseline_path)
        if bpath.exists():
            baseline_report = EvalReport.model_validate_json(bpath.read_text(encoding="utf-8"))

    return build_report(
        list(summaries),
        mode=mode,
        with_judge=with_judge,
        default_k=default_k,
        baseline_report=baseline_report,
        gate_config=gate_config,
    )


def _split_csv(raw: str | None) -> set[str] | None:
    if not raw:
        return None
    items = {x.strip() for x in raw.split(",") if x.strip()}
    return items or None


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="MewHelp 统一 Agent 评测 Runner")
    p.add_argument("--mode", choices=("offline", "online"), default="offline", help="执行模式")
    p.add_argument("--base-url", default="http://localhost:8000", help="在线模式 FastAPI 地址")
    p.add_argument("--dataset-dir", default=str(DEFAULT_DATASET_DIR), help="评测集目录")
    p.add_argument("--bucket", default=None, help="按分桶过滤（逗号分隔）")
    p.add_argument("--tag", default=None, help="按标签过滤（逗号分隔）")
    p.add_argument("--case-id", default=None, help="按用例 ID 过滤（逗号分隔）")
    p.add_argument("--k", type=int, default=1, help="每条用例重复运行次数（用于计算 Pass^k）")
    p.add_argument("--respect-k-override", action="store_true", help="优先使用用例自身的 k_override")
    p.add_argument("--with-judge", action="store_true", help="启用 LLM-as-a-Judge 忠实度与质量评分")
    p.add_argument("--concurrency", type=int, default=5, help="并发数")
    p.add_argument("--baseline", default=None, help="历史基线 JSON 路径（计算回归 Diff）")
    p.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="报告输出目录")
    p.add_argument("--save-db", action="store_true", help="将汇总指标写入 MySQL eval_runs 表")
    p.add_argument("--include-offline-only", action="store_true", help="在线模式下也包含 offline_only 故障注入用例")
    p.add_argument("--gate", action="store_true", help="启用门禁，硬门禁失败时返回退出码 1")
    p.add_argument("--strict-slo", action="store_true", help="将延迟/Token 软告警升级为硬阻断")
    return p


async def async_main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    cases = load_datasets(
        args.dataset_dir,
        buckets=_split_csv(args.bucket),
        tags=_split_csv(args.tag),
        case_ids=_split_csv(args.case_id),
    )
    if not cases:
        print("未匹配到任何评测用例，请检查过滤条件。")
        return 1

    skipped_offline = 0
    if args.mode == "online" and not args.include_offline_only:
        filtered = [c for c in cases if "offline_only" not in c.tags]
        skipped_offline = len(cases) - len(filtered)
        cases = filtered
        if skipped_offline:
            print(f"[online] 已跳过 {skipped_offline} 条 offline_only 故障注入用例，实际执行 {len(cases)} 条")
        if not cases:
            print("过滤 offline_only 后无可运行用例。")
            return 1

    gate_cfg = GateConfig(strict_slo=args.strict_slo)
    report = await run_suite(
        cases,
        mode=args.mode,
        base_url=args.base_url,
        default_k=max(1, args.k),
        respect_k_override=args.respect_k_override,
        with_judge=args.with_judge,
        concurrency=args.concurrency,
        baseline_path=args.baseline,
        gate_config=gate_cfg,
    )

    json_path, md_path = write_report_files(report, args.out_dir)

    if args.save_db:
        run_id = await save_report_to_db(report)
        print(f"已落库 eval_runs id={run_id}")

    print(
        f"[{report.mode}] cases={report.total_cases} runs={report.total_runs} "
        f"pass@1={report.overall_pass_at_1:.2%} pass^k={report.overall_pass_pow_k:.2%} "
        f"p95={report.p95_latency_ms:.1f}ms gate={'PASS' if report.gate_passed else 'FAIL'}"
    )
    print(f"报告输出: {json_path} | {md_path}")

    if args.gate and not report.gate_passed:
        return 1
    return 0


def main() -> None:
    sys.exit(asyncio.run(async_main()))


if __name__ == "__main__":
    main()
