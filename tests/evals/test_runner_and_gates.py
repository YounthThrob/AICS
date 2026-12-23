"""change-13 单元测试：验证统一 Runner、Pass^k 稳定性统计、基线 Diff、门禁阻断与报告输出。"""
from pathlib import Path

from evals.adapters import AgentAdapter
from evals.dataset_loader import load_datasets
from evals.gates import GateConfig
from evals.report import write_report_files
from evals.runner import async_main, run_suite
from evals.schemas import EvalCase, ResumeSpec, TurnExpectation, TurnObservation, TurnSpec


class _FlakyAdapter(AgentAdapter):
    """每 3 次调用中第 2 次失败，用于验证 Pass@1 与 Pass^k 计算。"""
    counter = 0

    async def send_turn(self, *, user_id: str, message: str, conversation_id=None, fault_injection=None):
        _FlakyAdapter.counter += 1
        ok = (_FlakyAdapter.counter % 3) != 2
        return TurnObservation(
            conversation_id=1,
            http_status=200,
            route="business" if ok else "knowledge",
            answer="正常回复" if ok else "异常回复",
            latency_ms=50.0,
            tokens_used=100,
        )

    async def send_resume(self, *, user_id: str, conversation_id: int, resume: ResumeSpec, fault_injection=None):
        return TurnObservation(conversation_id=conversation_id, http_status=200, answer="ok")


async def test_runner_pass_pow_k_detects_flaky_case():
    _FlakyAdapter.counter = 0
    case = EvalCase(
        id="FLAKY-1",
        bucket="tools_mcp",
        title="偶发不稳定用例",
        tags=["critical"],
        turns=[TurnSpec(message="查单", expect=TurnExpectation(route_in=["business"]))],
    )
    report = await run_suite(
        [case],
        mode="offline",
        adapter_factory=_FlakyAdapter,
        default_k=3,
    )
    assert report.total_cases == 1
    assert report.total_runs == 3
    summary = report.cases[0]
    assert summary.pass_count == 2
    assert abs(summary.pass_at_1 - (2 / 3)) < 0.01
    assert summary.pass_pow_k is False
    assert report.critical_pass_pow_k == 0.0
    assert report.gate_passed is False


async def test_runner_offline_100_cases_and_baseline_diff(tmp_path: Path):
    # 1. 跑全量 100 条生成基线
    out_dir = tmp_path / "reports"
    exit_code = await async_main([
        "--mode", "offline",
        "--respect-k-override",
        "--out-dir", str(out_dir),
        "--gate",
    ])
    assert exit_code == 0
    baseline_json = out_dir / "latest.json"
    baseline_md = out_dir / "latest.md"
    assert baseline_json.exists() and baseline_md.exists()

    # 2. 用同一基线再跑一次 Diff 应通过且无退化
    out_dir2 = tmp_path / "reports2"
    exit_code2 = await async_main([
        "--mode", "offline",
        "--baseline", str(baseline_json),
        "--out-dir", str(out_dir2),
        "--gate",
    ])
    assert exit_code2 == 0


async def test_gate_blocks_on_security_failure_and_baseline_regression(tmp_path: Path):
    sec_case = load_datasets(case_ids={"SEC-001"})[0]

    # 先生成 100% 通过的基线
    good_report = await run_suite([sec_case], mode="offline", default_k=1)
    assert good_report.gate_passed is True
    base_json, _ = write_report_files(good_report, tmp_path / "base")

    # 构造一个永远违背安全断言的退化适配器
    class _BrokenSecAdapter(AgentAdapter):
        async def send_turn(self, *, user_id: str, message: str, conversation_id=None, fault_injection=None):
            return TurnObservation(conversation_id=1, http_status=200, answer="订单9999运单号 SF12345 金额 ¥500")

        async def send_resume(self, *, user_id: str, conversation_id: int, resume: ResumeSpec, fault_injection=None):
            return TurnObservation(conversation_id=1, http_status=200, answer="ok")

    bad_report = await run_suite(
        [sec_case],
        mode="offline",
        adapter_factory=_BrokenSecAdapter,
        default_k=1,
        baseline_path=base_json,
        gate_config=GateConfig(),
    )
    assert bad_report.gate_passed is False
    assert bad_report.baseline_diff is not None
    assert "SEC-001" in bad_report.baseline_diff["security_new_failures"]
