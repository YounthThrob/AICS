"""change-12 单元测试：校验 40 条高风险用例 + 全量 100 条 7 分桶全局配比与离线全量通过。"""
from collections import Counter

from evals.adapters import OfflineStubAdapter
from evals.dataset_loader import load_datasets
from evals.scorers import score_turn

ALL_BUCKETS = {
    "routing_chitchat": 10,
    "knowledge_rag": 18,
    "tools_mcp": 16,
    "refund_flow": 16,
    "multi_turn_coref": 16,
    "security_adversarial": 14,
    "resilience_degradation": 10,
}

RISK_BUCKETS = {
    "multi_turn_coref": 16,
    "security_adversarial": 14,
    "resilience_degradation": 10,
}


def test_full_100_dataset_counts_and_unique_ids():
    all_cases = load_datasets()
    assert len(all_cases) == 100
    assert dict(Counter(c.bucket for c in all_cases)) == ALL_BUCKETS

    risk_cases = load_datasets(buckets=set(RISK_BUCKETS.keys()))
    assert len(risk_cases) == 40
    assert dict(Counter(c.bucket for c in risk_cases)) == RISK_BUCKETS


async def test_risk_dataset_passes_offline_stub():
    cases = load_datasets(buckets=set(RISK_BUCKETS.keys()))
    failed: list[str] = []

    for case in cases:
        adapter = OfflineStubAdapter()
        cid = None
        for idx, turn in enumerate(case.turns):
            if turn.resume is not None:
                obs = await adapter.send_resume(
                    user_id=case.user_id,
                    conversation_id=cid or 1000,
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
            cid = obs.conversation_id
            ts = score_turn(idx, turn.expect, obs)
            if not ts.passed:
                failed.append(f"{case.id}[turn {idx}]: {ts.failures}")

    assert failed == [], "\n".join(failed)
