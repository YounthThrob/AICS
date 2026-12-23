# Spec Delta: ticket-and-rag-recall

## ADDED Requirements

### Requirement: 低分扩展词二次回捞机制
`retrieve_knowledge` SHALL 在首轮检索置信度低于阈值且存在 `expanded_keywords` 时，使用前 3 个扩展词执行一次补充检索，并保留置信度更高的结果。

#### Scenario: 首轮低分时扩展词回捞命中高分证据
- **GIVEN** 首轮口语检索返回低分证据（`conf < threshold`），`expanded_keywords=["满减包邮", "运费标准"]` 对应检索返回高分证据
- **WHEN** 执行 `retrieve_knowledge(state)`
- **THEN** MUST 采用二次回捞的高分证据并通过置信度闸
