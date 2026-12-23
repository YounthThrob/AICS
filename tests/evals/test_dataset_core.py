"""change-11 单元测试：校验 60 条核心业务黄金评测集 Schema、唯一性、配比与离线全量通过。"""
from collections import Counter

from evals.adapters import OfflineStubAdapter
from evals.dataset_loader import load_datasets
from evals.scorers import score_turn

CORE_BUCKETS = {
    "routing_chitchat": 10,
    "knowledge_rag": 18,
    "tools_mcp": 16,
    "refund_flow": 16,
}


def test_core_dataset_counts_and_unique_ids():
    cases = load_datasets(buckets=set(CORE_BUCKETS.keys()))
    assert len(cases) == 60
    counts = Counter(c.bucket for c in cases)
    assert dict(counts) == CORE_BUCKETS


async def test_core_dataset_passes_offline_stub():
    cases = load_datasets(buckets=set(CORE_BUCKETS.keys()))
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
