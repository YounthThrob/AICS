"""分桶 JSONL 黄金评测集加载器（带 ID 唯一性与 Schema 校验）。"""
from __future__ import annotations

from pathlib import Path

from evals.schemas import EvalCase

DEFAULT_DATASET_DIR = Path(__file__).resolve().parent / "datasets"


def load_datasets(
    dataset_dir: Path | str = DEFAULT_DATASET_DIR,
    *,
    buckets: set[str] | None = None,
    tags: set[str] | None = None,
    case_ids: set[str] | None = None,
) -> list[EvalCase]:
    root = Path(dataset_dir)
    if not root.exists():
        raise FileNotFoundError(f"评测数据集目录不存在: {root}")

    cases: list[EvalCase] = []
    seen_ids: set[str] = set()

    for path in sorted(root.glob("*.jsonl")):
        with path.open("r", encoding="utf-8") as f:
            for line_no, raw in enumerate(f, start=1):
                line = raw.strip()
                if not line:
                    continue
                try:
                    case = EvalCase.model_validate_json(line)
                except Exception as exc:
                    raise ValueError(f"{path.name}:{line_no} Schema 校验失败: {exc}") from exc
                if case.id in seen_ids:
                    raise ValueError(f"发现重复用例 ID: {case.id} ({path.name}:{line_no})")
                seen_ids.add(case.id)

                if buckets and case.bucket not in buckets:
                    continue
                if tags and not (set(case.tags) & tags):
                    continue
                if case_ids and case.id not in case_ids:
                    continue
                cases.append(case)

    return cases
