# 流程图元数据详解

> **关联文档**: [03-任务跳转核心流程](./03-task-skip-flow.md) | [02-网关路由与汇聚](./02-gateway-routing.md)
>
> **对应源码**: `ChartServiceImpl` (全文) | `ChartStatus` 枚举

## 1. 状态码定义

| ChartStatus | key | 含义 | 默认颜色 (RGB) |
|-------------|-----|------|---------------|
| NOT_DONE | 0 | 未办理 | (166, 178, 189) 灰色 |
| TO_DO | 1 | 待办理 | (255, 197, 90) 黄色 |
| DONE | 2 | 已办理 | (135, 206, 250) 蓝色 |

```python
class ChartStatus(IntEnum):
    NOT_DONE = 0   # 未办理
    TO_DO = 1      # 待办理
    DONE = 2       # 已办理

    @staticmethod
    def is_not_done(key: int) -> bool:
        return key == ChartStatus.NOT_DONE

    @staticmethod
    def is_to_do(key: int) -> bool:
        return key == ChartStatus.TO_DO

    @staticmethod
    def is_done(key: int) -> bool:
        return key == ChartStatus.DONE
```

## 2. DefJson 结构

`instance.def_json` 字段存储整个流程图的可视化状态数据：

```json
{
  "flowCode": "leave",
  "flowName": "请假流程",
  "nodeList": [
    {
      "nodeCode": "start",
      "nodeName": "开始",
      "nodeType": 0,
      "status": 2,
      "skipList": [
        {
          "nowNodeCode": "start",
          "nextNodeCode": "submit",
          "skipType": "PASS",
          "skipCondition": null,
          "status": 2
        }
      ]
    },
    {
      "nodeCode": "submit",
      "nodeName": "提交申请",
      "nodeType": 1,
      "status": 1,
      "skipList": [...]
    }
  ]
}
```

**关键**：每个 `NodeJson` 和 `SkipJson` 都有 `status` 字段，标记当前办理状态。

## 3. startMetadata() — 流程启动时初始化

> **对应源码**: `ChartServiceImpl.startMetadata()` (line 49-66)

在流程实例首次启动时调用，初始化所有节点和跳转线的状态。

```python
def start_metadata(path_way_data: PathWayData) -> str:
    """流程启动时设置初始元数据"""
    def_json = def_service.query_design(path_way_data.def_id)
    node_list = def_json.node_list

    # 1. 构建映射
    node_map = {n.node_code: n for n in node_list}
    skip_map = {}
    for node in node_list:
        for skip in node.skip_list:
            skip_map[_get_skip_key(skip)] = skip

    # 2. 所有节点和跳转线初始化为 NOT_DONE(0)
    for node in node_list:
        node.status = ChartStatus.NOT_DONE
    for skip in skip_map.values():
        skip.status = ChartStatus.NOT_DONE

    # 3. 途经节点 → DONE(2)
    for node in path_way_data.path_way_nodes:
        node_map[node.node_code].status = ChartStatus.DONE

    # 4. 途经跳转线 → DONE(2)
    for skip in path_way_data.path_way_skips:
        skip_map[_get_skip_key_from_skip(skip)].status = ChartStatus.DONE

    # 5. 目标节点 → TO_DO(1) 或 DONE(2)
    for node in path_way_data.target_nodes:
        if NodeType.is_end(node.node_type):
            node_map[node.node_code].status = ChartStatus.DONE
        else:
            node_map[node.node_code].status = ChartStatus.TO_DO

    return json.dumps(def_json)
```

## 4. skipMetadata() — 跳转时更新

> **对应源码**: `ChartServiceImpl.skipMetadata()` (line 69-121)

每次任务跳转时调用，增量更新节点和跳转线的状态。

### 4.1 完整算法

```
skipMetadata(pathWayData) -> str
│
├── 1. 从 instance.defJson 反序列化已有状态
│
├── 2. 构建 nodeMap 和 skipMap
│
├── 3. 更新途经节点状态
│   ├── PASS → DONE(2)
│   └── REJECT → NOT_DONE(0)    ← 退回时重置途经节点
│
├── 4. 更新途经跳转线状态
│   ├── PASS → DONE(2)
│   └── REJECT → NOT_DONE(0)
│
├── 5. 更新目标节点状态
│   ├── END 节点 → DONE(2)
│   └── 其他 → TO_DO(1)
│
├── 6. 退回时级联重置
│   └── if REJECT → rejectReset(targetNodes, skipNextMap, nodeMap)
│
├── 7. 流程结束时清理
│   └── if 目标含 END 节点 → 所有 TO_DO 节点改为 NOT_DONE
│
└── 8. 序列化返回
```

```python
def skip_metadata(path_way_data: PathWayData) -> str:
    """跳转时增量更新流程图元数据"""
    instance = ins_service.get_by_id(path_way_data.ins_id)
    def_json = json.loads(instance.def_json)

    node_list = def_json.node_list
    all_skips = [s for n in node_list for s in n.skip_list]
    node_map = {n.node_code: n for n in node_list}
    skip_map = {_get_skip_key(s): s for s in all_skips}

    # 更新途经节点
    for node in path_way_data.path_way_nodes:
        nj = node_map.get(node.node_code)
        if SkipType.is_pass(path_way_data.skip_type):
            nj.status = ChartStatus.DONE
        elif SkipType.is_reject(path_way_data.skip_type):
            nj.status = ChartStatus.NOT_DONE

    # 更新途经跳转线
    for skip in path_way_data.path_way_skips:
        sj = skip_map.get(_get_skip_key_from_skip(skip))
        if SkipType.is_pass(path_way_data.skip_type):
            sj.status = ChartStatus.DONE
        elif SkipType.is_reject(path_way_data.skip_type):
            sj.status = ChartStatus.NOT_DONE

    # 更新目标节点
    for node in path_way_data.target_nodes:
        nj = node_map.get(node.node_code)
        if NodeType.is_end(node.node_type):
            nj.status = ChartStatus.DONE
        else:
            nj.status = ChartStatus.TO_DO

    # === 退回时级联重置 ===
    if SkipType.is_reject(path_way_data.skip_type):
        # 构建按 nowNodeCode 分组的跳转线映射（排除退回线）
        skip_next_map = group_by_filter(
            lambda s: not SkipType.is_reject(s.skip_type),
            all_skips,
            key=lambda s: s.now_node_code
        )
        for node in path_way_data.target_nodes:
            _reject_reset(node.node_code, skip_next_map, node_map)

    # === 流程结束时：所有 TO_DO → NOT_DONE ===
    for node in path_way_data.target_nodes:
        if NodeType.is_end(node.node_type):
            for nj in node_list:
                if ChartStatus.is_to_do(nj.status):
                    nj.status = ChartStatus.NOT_DONE

    return json.dumps(def_json)
```

## 5. rejectReset() — 退回级联重置

> **对应源码**: `ChartServiceImpl.rejectReset()` (line 151-165)

当退回操作发生时，目标节点之后的所有已办理节点和跳转线需要重置为未办理状态。

### 5.1 算法

```
rejectReset(nodeCode, skipNextMap, nodeMap) -> void
│
├── 获取从 nodeCode 出发的所有非退回跳转线
│
├── 遍历每条跳转线
│   ├── 跳转线不为空 且 状态不是 NOT_DONE?
│   │   ├── 设为 NOT_DONE
│   │   ├── 获取目标节点
│   │   ├── 目标节点不为空 且 状态不是 NOT_DONE?
│   │   │   ├── 设为 NOT_DONE
│   │   │   └── **递归** rejectReset(目标节点code, ...)
│   │   └── 否 → 跳过（已重置或不存在）
│   └── 否 → 跳过
```

```python
def _reject_reset(
    node_code: str,
    skip_next_map: dict[str, list[SkipJson]],
    node_map: dict[str, NodeJson]
) -> None:
    """递归重置退回目标节点之后的所有状态"""
    one_next_skips = skip_next_map.get(node_code, [])

    for skip in one_next_skips:
        if skip is not None and not ChartStatus.is_not_done(skip.status):
            # 重置跳转线状态
            skip.status = ChartStatus.NOT_DONE

            # 重置目标节点状态
            next_node = node_map.get(skip.next_node_code)
            if next_node is not None and not ChartStatus.is_not_done(next_node.status):
                next_node.status = ChartStatus.NOT_DONE
                # 递归重置后续节点
                _reject_reset(next_node.node_code, skip_next_map, node_map)
```

### 5.2 可视化示例

```
退回前状态:   A(DONE) → B(DONE) → C(TO_DO) → D(NOT_DONE) → END
                               ↑
                         退回到 B

退回后状态:   A(DONE) → B(TO_DO) → C(NOT_DONE) → D(NOT_DONE) → END
                               ↑
                          从这里重新开始

级联重置范围: B 之后的 C、D 以及它们之间的跳转线全部重置为 NOT_DONE
```

## 6. SkipKey 生成

跳转线的唯一键由四个字段组合：

```python
def _get_skip_key(skip: SkipJson) -> str:
    """生成跳转线唯一键: nowNodeCode:skipType:skipCondition:nextNodeCode"""
    return ":".join([
        skip.now_node_code or "",
        skip.skip_type or "",
        skip.skip_condition or "",
        skip.next_node_code or ""
    ])

def _get_skip_key_from_skip(skip: Skip) -> str:
    """从 Skip 实体生成同格式唯一键"""
    return ":".join([
        skip.now_node_code or "",
        skip.skip_type or "",
        skip.skip_condition or "",
        skip.next_node_code or ""
    ])
```

## 7. PathWayData 数据结构

```python
@dataclass
class PathWayData:
    """办理过程中的途径数据，用于渲染流程图"""
    def_id: int = None          # 流程定义ID（启动时使用）
    ins_id: int = None          # 流程实例ID（跳转时使用）
    skip_type: str = None       # 跳转类型 (PASS/REJECT)
    target_nodes: list = field(default_factory=list)     # 目标节点集合
    path_way_nodes: list = field(default_factory=list)   # 途经节点集合
    path_way_skips: list = field(default_factory=list)   # 途经跳转线集合
```

**数据来源**：
- `path_way_nodes` 和 `path_way_skips`：在 `getNextNode()` 和 `getNextByCheckGateway()` 中填充
- `target_nodes`：在 `skip()` 方法中由 `nextNodes` 填充
- `ins_id`：在 `skip()` 方法中设置
- `def_id`：在 `start()` 方法中设置

## 8. 颜色自定义

系统支持三套风格的颜色方案：

| 风格 | 配置键 |
|------|-------|
| 默认 | `chartStatusColor` |
| 经典 | `chartStatusColorClassics` |
| 拟态 | `chartStatusColorMimic` |

每套方案是一个长度为 3 的列表，依次对应 NOT_DONE、TO_DO、DONE 的 RGB 颜色值（格式: `"R,G,B"`）。

```python
def get_chart_rgb(model_value: str) -> list[str]:
    """获取指定风格的 RGB 颜色列表"""
    done = ChartStatus.get_done(model_value)
    to_do = ChartStatus.get_to_do(model_value)
    not_done = ChartStatus.get_not_done(model_value)
    return [
        f"{done.r},{done.g},{done.b}",
        f"{to_do.r},{to_do.g},{to_do.b}",
        f"{not_done.r},{not_done.g},{not_done.b}",
    ]
```
