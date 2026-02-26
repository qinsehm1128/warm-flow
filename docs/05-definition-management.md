# 流程定义管理详解

> **关联文档**: [03-任务跳转核心流程](./03-task-skip-flow.md) | [06-流程图元数据](./06-chart-metadata.md)
>
> **对应源码**: `DefServiceImpl` (全文) | `FlowConfigUtil` (全文)

## 1. 核心操作一览

| 操作 | 方法 | 说明 |
|------|------|------|
| 保存/更新 | `saveDef()` | 保存或更新流程定义（含节点和跳转线） |
| 发布 | `publish()` | 发布流程定义，使其可被使用 |
| 取消发布 | `unPublish()` | 取消发布 |
| 删除 | `removeDef()` | 删除流程定义（有实例不可删） |
| 导入 | `importJson()` / `importIs()` | 从 JSON 导入流程定义 |
| 导出 | `exportJson()` | 导出流程定义为 JSON |
| 复制 | `copyDef()` | 复制流程定义 |
| 激活/挂起 | `active()` / `unActive()` | 控制流程定义激活状态 |

## 2. saveDef() — 保存流程定义

> **对应源码**: `DefServiceImpl.saveDef()` (line 186-222)

### 2.1 完整算法

```
saveDef(defJson, onlyNodeSkip) -> void
│
├── 1. defJson 为空? → 直接返回
│
├── 2. 将 DefJson 转换为 FlowCombine
│   └── FlowCombine = { definition, allNodes, allSkips }
│
├── 3. 判断新增还是更新
│   └── definition.id 为 null ?
│       ├── 是 → 新增
│       │   ├── 生成版本号 → getNewVersion()
│       │   └── 生成 ID → dataFillHandler.idFill()
│       └── 否 → 更新
│
├── 4. 校验流程合法性 → checkFlowLegal()
│
├── 5. 持久化
│   ├── 新增模式: save(definition)
│   ├── 更新模式:
│   │   ├── onlyNodeSkip == false → updateById(definition)
│   │   ├── 删除原有节点 → nodeService.remove(definitionId)
│   │   └── 删除原有跳转线 → skipService.remove(definitionId)
│   │
│   ├── 保存所有节点 → nodeService.saveBatch(allNodes)
│   └── 保存所有跳转线 → skipService.saveBatch(allSkips)
```

```python
def save_def(def_json: DefJson, only_node_skip: bool = False) -> None:
    if def_json is None:
        return

    flow_combine = DefJson.copy_combine(def_json)
    definition = flow_combine.definition
    definition_id = definition.id

    # 新增流程
    if definition_id is None:
        definition.version = _get_new_version(definition)
        definition.id = generate_id()

    # 校验流程合法性
    _check_flow_legal(flow_combine)

    # 持久化
    if definition_id is None:
        def_service.save(definition)
    else:
        if not only_node_skip:
            def_service.update_by_id(definition)
        # 删除原有节点和跳转线（重建策略）
        node_service.remove(Node(definition_id=definition_id))
        skip_service.remove(Skip(definition_id=definition_id))

    node_service.save_batch(flow_combine.all_nodes)
    skip_service.save_batch(flow_combine.all_skips)
```

### 2.2 onlyNodeSkip 参数

- `False`（默认）：同时更新定义元数据（flowName, flowCode 等）和节点/跳转线
- `True`：只更新节点和跳转线，不修改定义元数据

## 3. checkFlowLegal() — 流程合法性校验

> **对应源码**: `DefServiceImpl.checkFlowLegal()` (line 420-446)

```python
def _check_flow_legal(flow_combine: FlowCombine) -> None:
    definition = flow_combine.definition
    flow_name = definition.flow_name

    # 1. flowCode 不能为空
    assert definition.flow_code, f"【{flow_name}】流程flowCode为空!"

    # 2. 节点校验
    all_nodes = flow_combine.all_nodes
    all_skips = flow_combine.all_skips

    # 将跳转线按 nowNodeCode 分组，关联到节点
    skip_map = group_by(all_skips, key=lambda s: s.now_node_code)
    for node in all_nodes:
        node.skip_list = skip_map.pop(node.node_code, [])

    # 3. 检查无用跳转线（不属于任何节点的跳转线）
    assert not skip_map, f"[{flow_name}]存在无用的跳转线"

    # 4. 遍历节点，校验开始节点和唯一性
    node_code_set = set()
    start_num = 0
    for node in all_nodes:
        _init_node_and_condition(node, definition.id, definition.version)
        start_num = _check_start_and_same(node, start_num, flow_name, node_code_set)

    # 5. 必须有且仅有一个开始节点
    assert start_num > 0, f"[{flow_name}]缺少开始节点"

    # 6. 校验跳转线合法性
    _check_skip_node(all_skips)

    # 7. 校验所有目标节点都存在
    _validate_dest_node_exists(all_skips, node_code_set)
```

## 4. initNodeAndCondition() — 节点初始化与校验

> **对应源码**: `FlowConfigUtil.initNodeAndCondition()` (line 138-182)

```python
def _init_node_and_condition(node: Node, definition_id: int, version: str) -> None:
    node_name = node.node_name
    skip_list = node.skip_list

    # 1. 非结束节点必须有跳转线
    if not NodeType.is_end(node.node_type):
        assert skip_list, f"节点必须配置跳转线"

    # 2. nodeCode 不能为空
    assert node.node_code, f"[{node_name}]缺少节点编码"

    node.version = version
    node.definition_id = definition_id

    if not skip_list:
        return

    # 3. 遍历跳转线，校验唯一性
    between_set = set()   # 中间节点: "skipType:nextNodeCode" 不能重复
    gateway_set = set()   # 网关节点: 条件或目标不能重复
    skip_num = 0

    for skip in skip_list:
        # 开始节点只能有一条跳转线
        if NodeType.is_start(node.node_type):
            skip_num += 1
            assert skip_num <= 1, f"[{node_name}]开始节点只能有一条跳转线"

        assert skip.next_node_code, f"【{node_name}】缺少目标节点"
        skip.definition_id = definition_id
        skip.now_node_type = node.node_type

        # 互斥网关: "条件:目标" 不能重复
        if NodeType.is_gateway_serial(node.node_type):
            target = f"{skip.skip_condition}:{skip.next_node_code}"
            assert target not in gateway_set, f"[{node_name}]存在重复的条件和目标节点"
            gateway_set.add(target)

        # 并行网关: 目标不能重复
        elif NodeType.is_gateway_parallel(node.node_type):
            assert skip.next_node_code not in gateway_set, f"[{node_name}]存在重复的目标节点"
            gateway_set.add(skip.next_node_code)

        # 中间节点: "跳转类型:目标" 不能重复
        else:
            value = f"{skip.skip_type}:{skip.next_node_code}"
            assert value not in between_set, f"[{node_name}]存在重复的跳转条件"
            between_set.add(value)
```

## 5. checkSkipNode() — 跳转线合法性

> **对应源码**: `FlowConfigUtil.checkSkipNode()` (line 98-115)

```python
def _check_skip_node(all_skips: list[Skip]) -> None:
    """
    校验：中间节点不能同时通过或退回到多个中间节点。
    如果需要分支，必须先经过网关节点。
    """
    skip_map = group_by(all_skips, key=lambda s: s.now_node_code)

    for node_code, skips in skip_map.items():
        pass_count = 0
        reject_count = 0
        for skip in skips:
            # 只检查 "中间节点 → 中间节点" 的跳转
            if (NodeType.is_between(skip.now_node_type)
                    and NodeType.is_between(skip.next_node_type)):
                if SkipType.is_pass(skip.skip_type):
                    pass_count += 1
                else:
                    reject_count += 1

        assert pass_count <= 1 and reject_count <= 1, \
            "中间节点不能同时通过或退回到多个中间节点，请使用网关"
```

## 6. getNewVersion() — 版本号生成

> **对应源码**: `DefServiceImpl.getNewVersion()` (line 386-418)

```python
def _get_new_version(definition: Definition) -> str:
    """
    版本号生成策略:
    1. 查找同 flowCode 的所有定义
    2. 收集所有能解析为整数的版本号，找最大值
    3. 如果有整数版本号 → 返回 max+1
    4. 如果没有整数版本号但有其他版本号 → 返回 "原版本号_1"
    5. 如果完全没有 → 返回 "1"
    """
    definitions = def_service.query_by_code_list([definition.flow_code])

    highest_version = 0
    latest_non_positive_version = None
    latest_timestamp = float('-inf')

    for other_def in definitions:
        if other_def.flow_code == definition.flow_code:
            try:
                version = int(other_def.version)
                if version > highest_version:
                    highest_version = version
            except ValueError:
                timestamp = other_def.create_time.timestamp()
                if timestamp > latest_timestamp:
                    latest_timestamp = timestamp
                    latest_non_positive_version = other_def.version

    if highest_version > 0:
        return str(highest_version + 1)
    elif latest_non_positive_version:
        return f"{latest_non_positive_version}_1"
    else:
        return "1"
```

## 7. publish() — 流程发布

> **对应源码**: `DefServiceImpl.publish()` (line 293-328)

```python
def publish(definition_id: int) -> bool:
    """
    发布逻辑:
    1. 校验流程有节点
    2. 同一 flowCode 下的其他已发布定义:
       - 如果已被使用（有实例）→ 标记为 EXPIRED（已失效）
       - 如果未被使用 → 标记为 UNPUBLISHED（未发布）
    3. 将当前定义标记为 PUBLISHED
    """
    node_list = node_service.get_by_def_id(definition_id)
    assert node_list, "请先绘制流程"

    definition = def_service.get_by_id(definition_id)
    definitions = def_service.get_by_flow_code(definition.flow_code)

    # 找到其他已发布的定义
    other_def_ids = [
        d.id for d in definitions
        if d.id != definition.id and d.is_publish == PublishStatus.PUBLISHED
    ]

    if other_def_ids:
        instance_list = ins_service.list_by_def_ids(other_def_ids)
        if instance_list:
            # 已使用的定义 → EXPIRED
            used_def_ids = {inst.definition_id for inst in instance_list}
            if used_def_ids:
                def_service.update_publish_status(list(used_def_ids), PublishStatus.EXPIRED)
                # 未使用的
                other_def_ids = [did for did in other_def_ids if did not in used_def_ids]

        if other_def_ids:
            # 未使用的定义 → UNPUBLISHED
            def_service.update_publish_status(other_def_ids, PublishStatus.UNPUBLISHED)

    # 当前定义 → PUBLISHED
    definition.is_publish = PublishStatus.PUBLISHED
    return def_service.update_by_id(definition)
```

## 8. FlowCombine 数据结构

```python
@dataclass
class FlowCombine:
    """流程数据集合 - 包含定义、节点和跳转线"""
    definition: Definition = None
    all_nodes: list[Node] = field(default_factory=list)
    all_skips: list[Skip] = field(default_factory=list)
```

用途：
- `getFlowCombine(definitionId)` → 获取完整的流程数据（含 definition）
- `getFlowCombineNoDef(definitionId)` → 只获取节点和跳转线（不含 definition）
- `structureFlow(definition)` → 从 DefJson 构建并校验完整流程数据

## 9. 流程定义删除

```python
def remove_def(ids: list[int]) -> bool:
    """
    删除流程定义。有关联实例的定义不允许删除。
    """
    for def_id in ids:
        instances = ins_service.get_by_def_id(def_id)
        assert not instances, "存在已开启的流程任务，不允许删除"

    node_service.delete_node_by_def_ids(ids)
    skip_service.delete_skip_by_def_ids(ids)
    return def_service.remove_by_ids(ids)
```
