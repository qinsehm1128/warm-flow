# 网关路由与汇聚详解

> **关联文档**: [03-任务跳转核心流程](./03-task-skip-flow.md) | [06-流程图元数据](./06-chart-metadata.md)
>
> **对应源码**: `NodeServiceImpl` (全文) | `TaskServiceImpl.filterCanNewTask()` (line 786-837)

## 1. 网关类型

| 类型 | NodeType 值 | 含义 | 行为 |
|------|------------|------|------|
| 互斥网关 (XOR) | `SERIAL(3)` | 排他网关 | 按条件选择**一条**出线 |
| 并行网关 (AND) | `PARALLEL(4)` | 并行网关 | **所有**出线同时执行 |

```python
class NodeType(IntEnum):
    START = 0
    BETWEEN = 1
    END = 2
    SERIAL = 3     # 互斥网关
    PARALLEL = 4   # 并行网关

    @staticmethod
    def is_gateway(node_type: int) -> bool:
        return node_type in (NodeType.SERIAL, NodeType.PARALLEL)

    @staticmethod
    def is_gateway_serial(node_type: int) -> bool:
        return node_type == NodeType.SERIAL

    @staticmethod
    def is_gateway_parallel(node_type: int) -> bool:
        return node_type == NodeType.PARALLEL
```

## 2. getNextNode() - 获取下一个节点

此方法获取当前节点的直接下一个节点（未处理网关展开）。

### 算法流程

```
getNextNode(nowNode, anyNodeCode, skipType, pathWayData, flowCombine) -> Node
│
├── 1. 将当前节点加入 pathWayData.pathWayNodes
│
├── 2. 指定跳转节点?
│   ├── anyNodeCode 不为空 → 直接查找该节点
│   └── nowNode.anyNodeSkip 不为空 且 skipType==REJECT → 使用配置的退回目标
│
├── 3. 找到指定节点?
│   ├── 是 → 校验目标不能是网关节点 → 返回
│   └── 否 → 继续下一步
│
├── 4. 通过跳转线(Skip)查找
│   ├── 过滤出 nowNodeCode == currentNode.nodeCode 的所有 Skip
│   ├── 按 skipType 匹配（有skipType的精确匹配，无skipType的作为默认）
│   └── 取第一条匹配的 Skip
│
├── 5. 校验目标节点
│   ├── 不能为空
│   └── 不能是开始节点（禁止退回到开始节点）
│
└── 6. 将目标节点和跳转线加入 pathWayData → 返回目标节点
```

```python
def get_next_node(
    now_node: Node,
    any_node_code: str | None,
    skip_type: str,
    path_way_data: PathWayData | None,
    flow_combine: FlowCombine
) -> Node:
    assert now_node is not None, "当前节点不能为空"
    assert now_node.definition_id is not None, "流程定义ID不能为空"
    assert skip_type, "跳转类型不能为空"

    if path_way_data:
        path_way_data.path_way_nodes.append(now_node)

    next_node = None

    # 1. 指定跳转节点
    if any_node_code:
        next_node = next(
            (n for n in flow_combine.all_nodes if n.node_code == any_node_code), None
        )
    elif now_node.any_node_skip and SkipType.is_reject(skip_type):
        next_node = next(
            (n for n in flow_combine.all_nodes if n.node_code == now_node.any_node_skip), None
        )

    if next_node:
        assert not NodeType.is_gateway(next_node.node_type), "指定跳转目标不能是网关节点"
        return next_node

    # 2. 通过跳转线查找
    skips = [s for s in flow_combine.all_skips if s.now_node_code == now_node.node_code]
    assert skips, "未找到目标节点"
    next_skip = _get_skip_by_check(skips, skip_type)

    # 3. 查找目标节点
    next_node = next(
        (n for n in flow_combine.all_nodes if n.node_code == next_skip.next_node_code), None
    )
    assert next_node is not None, "目标节点不存在"
    assert not NodeType.is_start(next_node.node_type), "不允许退回到开始节点"

    if path_way_data:
        path_way_data.path_way_nodes.append(next_node)
        path_way_data.path_way_skips.append(next_skip)

    return next_node


def _get_skip_by_check(skips: list[Skip], skip_type: str) -> Skip:
    """按跳转类型过滤，有skipType的精确匹配，无skipType的作为默认"""
    filtered = [
        s for s in skips
        if not s.skip_type or s.skip_type == skip_type
    ]
    assert filtered, "未找到匹配的跳转类型"
    return filtered[0]
```

## 3. getNextByCheckGateway() - 网关递归展开

这是核心算法，将网关节点递归展开为最终的业务节点列表。

### 算法流程

```
getNextByCheckGateway(variable, nextNode, pathWayData, flowCombine) -> List[Node]
│
├── nextNode 是网关节点?
│   │
│   ├── 是 → 获取该网关所有出线 skipsGateway
│   │   │
│   │   ├── 互斥网关(SERIAL)?
│   │   │   ├── 遍历每条出线的 skipCondition
│   │   │   ├── 有条件 → evalCondition(condition, variable)
│   │   │   │   ├── 满足 → 选中此出线，停止遍历
│   │   │   │   └── 不满足 → 继续
│   │   │   ├── 无条件 → 作为默认出线
│   │   │   └── 最终只保留一条出线
│   │   │
│   │   ├── 并行网关(PARALLEL)?
│   │   │   └── 保留所有出线（同时执行）
│   │   │
│   │   ├── 收集所有出线指向的节点
│   │   ├── 将节点和出线加入 pathWayData
│   │   └── 对每个节点 **递归调用** getNextByCheckGateway()
│   │       └── 展开嵌套网关
│   │
│   └── 否 → 非网关节点
│       ├── 从 pathWayData.pathWayNodes 中移除（因为它是目标节点不是途经节点）
│       ├── 校验不是开始节点
│       └── 直接返回 [nextNode]
```

```python
def get_next_by_check_gateway(
    variable: dict,
    next_node: Node,
    path_way_data: PathWayData | None,
    flow_combine: FlowCombine
) -> list[Node]:

    if NodeType.is_gateway(next_node.node_type):
        # 获取网关所有出线
        skips_gateway = [
            s for s in flow_combine.all_skips
            if s.now_node_code == next_node.node_code
        ]
        if not skips_gateway:
            return []

        # ---- 互斥网关: 条件判断，选一条 ----
        if (not NodeType.is_start(next_node.node_type)
                and NodeType.is_gateway_serial(next_node.node_type)):
            skip_one = None
            for skip in skips_gateway:
                if skip.skip_condition:
                    # 有条件的出线：评估条件表达式
                    if eval_condition(skip.skip_condition, variable):
                        skip_one = skip
                        break
                else:
                    # 无条件的出线：作为默认（如果后面没有匹配的条件出线，就用它）
                    skip_one = skip
            skips_gateway = [skip_one] if skip_one else None

        assert skips_gateway, "未找到满足条件的跳转节点"

        # 获取出线指向的所有节点
        next_node_codes = [s.next_node_code for s in skips_gateway]
        next_nodes = [
            n for n in flow_combine.all_nodes
            if n.node_code in next_node_codes
        ]
        assert next_nodes, "目标节点数据不存在"

        if path_way_data:
            path_way_data.path_way_nodes.extend(next_nodes)
            path_way_data.path_way_skips.extend(skips_gateway)

        # ---- 递归展开嵌套网关 ----
        result = []
        for node in next_nodes:
            expanded = get_next_by_check_gateway(variable, node, path_way_data, flow_combine)
            result.extend(expanded)
        return result

    else:
        # ---- 非网关节点：最终目标 ----
        if path_way_data:
            # 从途经节点中移除（它是目标节点，不是途经节点）
            if next_node in path_way_data.path_way_nodes:
                path_way_data.path_way_nodes.remove(next_node)
        assert not NodeType.is_start(next_node.node_type), "不允许跳转到开始节点"
        return [next_node]
```

## 4. 并行网关汇聚算法

> **对应源码**: `TaskServiceImpl.filterCanNewTask()` (line 786-837)

当并行网关的多条分支汇聚到同一个节点时，需要判断是否所有分支都已完成，才能创建新的待办任务。

### 4.1 核心思路

利用 `instance.def_json` 中存储的流程图状态数据（每个节点的 `status` 字段）来判断：
- `status == 2 (DONE)` → 已办理
- 检查汇聚节点前最近并行网关的所有非网关前置节点是否都完成

### 4.2 算法流程

```
filterCanNewTask(pathWayData, instance, nextNodes) -> void (修改 nextNodes)
│
├── 1. skipType == REJECT ? → 直接返回（退回不检查汇聚）
│
├── 2. 构建辅助映射
│   ├── skipLastMap: Skip 按 nextNodeCode 分组（途经跳转线）
│   ├── defJson: 从 instance.def_json 反序列化
│   ├── nodeJsonMap: NodeJson 按 nodeCode 映射
│   └── skipJsonLastMap: SkipJson 按 nextNodeCode 分组
│
├── 3. 遍历 nextNodes，逐个判断是否应该创建任务
│   │
│   ├── 获取指向目标节点的途经 Skip 列表
│   │
│   ├── 无 Skip ? → 保留（无并行网关，直接创建）
│   │
│   ├── Skip 的 nowNodeType 不是并行网关 ? → 保留
│   │
│   ├── 获取最近并行网关的 NodeJson
│   │   └── 为空 ? → 保留
│   │
│   ├── **递归获取** 并行网关下所有非网关前置节点
│   │   └── noGateWayParallel(gatewayCode, nodeJsonMap, skipJsonLastMap)
│   │
│   ├── 统计这些节点中 status==2 (DONE) 的数量
│   │
│   └── statusTwoCount == totalNodes - 1 ?
│       ├── 是 → 保留（所有分支已完成，允许创建新任务）
│       └── 否 → **移除**（还有分支未完成，暂不创建）
```

### 4.3 递归查找非网关前置节点

```python
def no_gateway_parallel(
    node_code: str,
    node_map: dict[str, NodeJson],
    skip_last_map: dict[str, list[SkipJson]]
) -> list[NodeJson]:
    """
    从指定并行网关出发，沿跳转线反向追溯，收集所有非网关节点。
    如果遇到嵌套的并行网关，继续递归。

    skip_last_map 是按 nextNodeCode 分组的，所以 skip_last_map[node_code]
    返回的是所有 "指向 node_code" 的 SkipJson。
    每条 SkipJson 的 nowNodeCode 就是前置节点。
    """
    result = []
    skip_json_list = skip_last_map.get(node_code, [])
    for skip_json in skip_json_list:
        prev_node = node_map.get(skip_json.now_node_code)
        if not NodeType.is_gateway_parallel(prev_node.node_type):
            result.append(prev_node)
        else:
            # 嵌套并行网关，继续递归
            result.extend(no_gateway_parallel(prev_node.node_code, node_map, skip_last_map))
    return result
```

### 4.4 完整实现

```python
def filter_can_new_task(
    path_way_data: PathWayData,
    instance: Instance,
    next_nodes: list[Node]
) -> None:
    """修改 next_nodes 列表，移除不满足并行汇聚条件的节点"""

    # 退回不检查汇聚
    if SkipType.is_reject(path_way_data.skip_type):
        return

    # 构建映射
    skip_last_map: dict[str, list[Skip]] = group_by(
        path_way_data.path_way_skips, key=lambda s: s.next_node_code
    )
    def_json: DefJson = json.loads(instance.def_json)
    node_json_map = {n.node_code: n for n in def_json.node_list}

    all_skip_jsons = [s for n in def_json.node_list for s in n.skip_list]
    skip_json_last_map = group_by(all_skip_jsons, key=lambda s: s.next_node_code)

    # 过滤
    to_remove = []
    for target_node in next_nodes:
        skips = skip_last_map.get(target_node.node_code, [])
        if not skips:
            continue  # 无跳转线，保留

        if not NodeType.is_gateway_parallel(skips[0].now_node_type):
            continue  # 不是并行网关入线，保留

        last_gateway = node_json_map.get(skips[0].now_node_code)
        if last_gateway is None:
            continue  # 无对应网关，保留

        # 获取并行网关下所有非网关前置节点
        non_gw_nodes = no_gateway_parallel(
            last_gateway.node_code, node_json_map, skip_json_last_map
        )

        # 统计已完成数量
        done_count = sum(1 for n in non_gw_nodes if n.status == 2)

        # 所有分支都完成（除当前分支外）才允许创建
        if done_count != len(non_gw_nodes) - 1:
            to_remove.append(target_node)

    for node in to_remove:
        next_nodes.remove(node)
```

## 5. 前置/后置节点查找

> **对应源码**: `NodeServiceImpl.prefixOrSuffixNodes()` (line 130-163)

### 5.1 算法

```python
def prefix_or_suffix_nodes(
    now_node_code: str,
    direction: str,  # "previous" 或 "suffix"
    flow_combine: FlowCombine
) -> list[Node]:
    """
    查找指定节点的所有前置或后置节点（排除网关节点）。
    使用递归遍历 + 防环检测。
    """
    node_map = {n.node_code: n for n in flow_combine.all_nodes}

    # 只使用 PASS 类型的跳转线
    pass_skips = [s for s in flow_combine.all_skips if SkipType.is_pass(s.skip_type)]

    # 按方向分组
    if direction == "previous":
        skip_map = group_by(pass_skips, key=lambda s: s.next_node_code)
        get_target = lambda s: s.now_node_code
    else:
        skip_map = group_by(pass_skips, key=lambda s: s.now_node_code)
        get_target = lambda s: s.next_node_code

    # 递归查找（防环）
    visited = set()
    codes = []
    _recursive_find(skip_map, now_node_code, get_target, visited, codes)

    # 过滤掉网关节点
    result = [node_map[code] for code in codes if not NodeType.is_gateway(node_map[code].node_type)]

    # 去重（保留最后出现的）
    result.reverse()
    seen = set()
    deduped = []
    for node in result:
        if node.node_code not in seen:
            seen.add(node.node_code)
            deduped.append(node)
    deduped.reverse()
    return deduped


def _recursive_find(skip_map, node_code, get_target, visited, result):
    if node_code in visited:
        return
    visited.add(node_code)

    skip_list = skip_map.get(node_code, [])
    for skip in skip_list:
        target_code = get_target(skip)
        if target_code not in result:
            result.append(target_code)
        _recursive_find(skip_map, target_code, get_target, visited, result)
```

## 6. 互斥网关条件表达式求值

互斥网关通过跳转线上的 `skip_condition` 字段决定走哪条线。

条件格式示例: `eq@@flag|4` 表示 "变量 flag 等于 4"

> **详见**: [07-历史任务与变量 §表达式系统](./07-history-variables.md#表达式系统)
