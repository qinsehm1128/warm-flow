# 协作审批算法详解

> **关联文档**: [03-任务跳转核心流程](./03-task-skip-flow.md) | [07-历史任务与变量](./07-history-variables.md) | [04-委派与转办](./04-delegation-transfer.md)
>
> **对应源码**: `TaskServiceImpl.cooperate()` (line 699-777)

## 1. 协作模式判定

协作模式由节点的 `node_ratio` (BigDecimal) 字段决定：

| node_ratio 值 | 模式 | 名称 | 含义 |
|---------------|------|------|------|
| `null` 或 `<= 0` | 或签 | OR_SIGN | 任意一人通过即可 |
| `>= 100` | 会签 | COUNTERSIGN | 所有人必须通过 |
| `0 < ratio < 100` | 票签 | VOTE | 通过率达到阈值即可 |

```python
# Python 实现 - 模式判定
from decimal import Decimal

def is_or_sign(ratio: Decimal | None) -> bool:
    """或签: ratio为空或<=0"""
    return ratio is None or ratio <= Decimal("0")

def is_countersign(ratio: Decimal | None) -> bool:
    """会签: ratio>=100"""
    return ratio is not None and ratio >= Decimal("100")

def is_vote_sign(ratio: Decimal | None) -> bool:
    """票签: 0 < ratio < 100"""
    return ratio is not None and Decimal("0") < ratio < Decimal("100")
```

## 2. cooperate() 完整算法

### 2.1 整体流程

```
cooperate(nowNode, task, flowParams) -> bool
│
├── 1. 判断 nodeRatio <= 0 ? → 或签，直接返回 false（继续正常跳转）
│
├── 2. 获取办理人列表 (APPROVAL + TRANSFER + DEPUTE 类型的 User)
│
├── 3. 校验当前处理人 handler 是否在待办列表中
│
├── 4. 剩余待办人数 == 1 ? → 返回 false（最后一人决定走向）
│
├── 5. 会签 + 退回 ? → 删除其余所有人，返回 false（会签中一人退回=全部退回）
│
├── 6. 查询已完成的会签/票签历史记录
│
├── 7. 计算通过率和驳回率
│   ├── all = 待办人数 + 已办人数
│   ├── passRatio = (当前是否通过?1:0 + 已通过数) / all * 100
│   └── rejectRatio = (当前是否退回?1:0 + 已退回数) / all * 100
│
├── 8. 驳回率 > (100 - nodeRatio) ? → 删除其余人，返回 false（驳回）
│
├── 9. 通过率 >= nodeRatio ? → 删除其余人，返回 false（通过）
│
└── 10. 未达阈值 → 记录历史，删除当前用户，返回 true（等待其他人）
```

### 2.2 关键细节

**返回值含义**：
- `return true` → 协作尚未结束，当前用户已处理但流程不流转，直接返回实例
- `return false` → 协作结束（或不需要协作），继续执行正常的跳转流程

### 2.3 核心算法 - 投票比例计算

```python
from decimal import Decimal, ROUND_HALF_UP

def cooperate(now_node: Node, task: Task, flow_params: FlowParams) -> bool:
    node_ratio: Decimal = now_node.node_ratio

    # 1. 或签直接返回
    if is_or_sign(node_ratio):
        return False

    # 2. 获取办理人和转办人列表
    todo_list: list[User] = user_service.list_by_associated_and_types(
        task.id, UserType.APPROVAL, UserType.TRANSFER, UserType.DEPUTE
    )

    # 3. 校验当前处理人权限
    handler = flow_params.handler
    assert handler, "会签票签处理人不能为空"
    todo_user = next((u for u in todo_list if u.processed_by == handler), None)
    assert todo_user is not None, "当前处理人无权限"

    # 4. 最后一人直接决定走向
    if len(todo_list) == 1:
        return False

    # 5. 除当前人外的其余办理人
    rest_list = [u for u in todo_list if u.processed_by != handler]

    # 6. 会签 + 退回 → 直接终结
    if is_countersign(node_ratio) and SkipType.is_reject(flow_params.skip_type):
        user_service.remove_by_ids([u.id for u in rest_list])
        return False

    # 7. 查询已办历史
    cooperate_type = (
        CooperateType.COUNTERSIGN if is_countersign(node_ratio)
        else CooperateType.VOTE
    )
    done_list: list[HisTask] = his_task_service.list_by_task_id_and_cooperate_types(
        task.id, cooperate_type
    )
    done_list = done_list or []

    # 8. 计算通过率和驳回率
    all_count = Decimal(len(todo_list)) + Decimal(len(done_list))

    done_pass_list = [h for h in done_list if h.skip_type == SkipType.PASS]
    done_reject_list = [h for h in done_list if h.skip_type == SkipType.REJECT]

    is_pass = SkipType.is_pass(flow_params.skip_type)

    # 通过率 = (当前是否通过 + 已通过数) / 总人数 * 100
    pass_ratio = (
        (Decimal("1") if is_pass else Decimal("0"))
        + Decimal(len(done_pass_list))
    ) / all_count * Decimal("100")
    pass_ratio = pass_ratio.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

    # 驳回率 = (当前是否退回 + 已退回数) / 总人数 * 100
    reject_ratio = (
        (Decimal("0") if is_pass else Decimal("1"))
        + Decimal(len(done_reject_list))
    ) / all_count * Decimal("100")
    reject_ratio = reject_ratio.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

    # 9. 判断驳回阈值：驳回率 > (100 - nodeRatio)
    if not is_pass and reject_ratio > (Decimal("100") - node_ratio):
        user_service.remove_by_ids([u.id for u in rest_list])
        return False  # 驳回流程

    # 10. 判断通过阈值：通过率 >= nodeRatio
    if pass_ratio >= node_ratio:
        user_service.remove_by_ids([u.id for u in rest_list])
        return False  # 通过流程

    # 11. 未达阈值，记录当前用户的投票历史，等待其他人
    his_task = his_task_service.set_sign_his_task(task, flow_params, node_ratio, is_pass)
    his_task_service.save(his_task)
    user_service.remove_by_id(todo_user.id)
    return True  # 留在当前节点
```

## 3. 场景示例

### 3.1 票签场景 (node_ratio = 60)

假设有 5 个审批人 A/B/C/D/E，通过阈值为 60%：

| 步骤 | 操作者 | 动作 | 已通过 | 已驳回 | 待办 | passRatio | rejectRatio | 结果 |
|------|--------|------|--------|--------|------|-----------|-------------|------|
| 1 | A | 通过 | 1 | 0 | 4 | 20% | 0% | 等待 (return true) |
| 2 | B | 通过 | 2 | 0 | 3 | 60% | 0% | **通过** (>=60%, return false) |

### 3.2 会签场景 (node_ratio = 100)

假设有 3 个审批人 A/B/C：

| 步骤 | 操作者 | 动作 | 结果 |
|------|--------|------|------|
| 1 | A | 通过 | 等待 (passRatio=33.33%) |
| 2 | B | **退回** | **会签+退回=直接退回**，删除剩余人 C |

### 3.3 驳回阈值触发

假设 node_ratio=60，有 5 人：
- 驳回阈值 = 100 - 60 = 40%
- 如果 3 人驳回：rejectRatio = 60% > 40% → 触发驳回

## 4. 注意事项

1. **精度问题**：使用 `Decimal` 而非 `float`，除法保留 4 位小数，四舍五入
2. **all 的计算**：`all = 当前待办人数(含当前人) + 历史已办人数`，不是节点配置的总人数
3. **会签退回短路**：会签模式下任意一人退回，立即终止协作，不等其他人
4. **或签不进入协作**：`cooperate()` 对或签直接返回 false，走正常跳转逻辑
5. **最后一人不进入投票**：剩余 1 人时直接返回 false，由最后一人的操作决定走向

> **参见**: 历史任务中票签/会签记录的创建方式 → [07-历史任务与变量](./07-history-variables.md#签历史记录)
