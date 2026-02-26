# 历史任务与变量系统详解

> **关联文档**: [03-任务跳转核心流程](./03-task-skip-flow.md) | [01-协作审批算法](./01-cooperation-algorithm.md) | [04-委派与转办](./04-delegation-transfer.md)
>
> **对应源码**: `HisTaskServiceImpl` (全文) | `ExpressionUtil` (全文) | `ListenerUtil` (全文)

## 1. 历史任务创建场景总览

| 场景 | 方法 | cooperate_type | skip_type | flow_status |
|------|------|---------------|-----------|-------------|
| 正常跳转 | `setSkipInsHis()` | APPROVAL(1) | PASS/REJECT | 根据skipType |
| 批量跳转（撤回） | `setSkipHisList()` | APPROVAL(1) | PASS/REJECT | 根据skipType |
| 协作操作（转办/委派/加签/减签） | `setCooperateHis()` | 对应type | NONE | APPROVAL |
| 委派办理 | `setDeputeHisTask()` | DEPUTE(3) | PASS/REJECT | PASS/REJECT |
| 会签/票签投票 | `setSignHisTask()` | COUNTERSIGN(4)/VOTE(5) | PASS/REJECT | PASS/REJECT |

## 2. setSkipInsHis() — 正常跳转历史

> **对应源码**: `HisTaskServiceImpl.setSkipInsHis()` (line 72-75) → `setSkipHis()` (line 190-216)

```python
def set_skip_ins_his(
    task: Task,
    next_nodes: list[Node],
    flow_params: FlowParams
) -> HisTask:
    """创建任务跳转的历史记录"""
    flow_status = _get_flow_status(flow_params)
    return _set_skip_his(task, next_nodes, flow_params, flow_status)


def _set_skip_his(
    task: Task,
    next_nodes: list[Node],
    flow_params: FlowParams,
    flow_status: str
) -> HisTask:
    his_task = HisTask(
        id=generate_id(),
        task_id=task.id,
        instance_id=task.instance_id,
        definition_id=task.definition_id,

        # 当前节点信息
        node_code=task.node_code,
        node_name=task.node_name,
        node_type=task.node_type,

        # 目标节点信息（多个节点用逗号拼接）
        target_node_code=",".join(n.node_code for n in next_nodes),
        target_node_name=",".join(n.node_name for n in next_nodes),

        # 操作信息
        approver=flow_params.handler,
        skip_type=flow_params.skip_type,
        cooperate_type=flow_params.cooperate_type or CooperateType.APPROVAL,
        message=flow_params.message,
        variable=flow_params.variable_str,
        ext=flow_params.his_task_ext,

        # 流程状态
        flow_status=(
            flow_status if flow_status
            else FlowStatus.REJECT if SkipType.is_reject(flow_params.skip_type)
            else FlowStatus.PASS
        ),

        # 表单信息
        form_custom=task.form_custom,
        form_path=task.form_path,
        create_time=task.create_time,
    )
    return his_task


def _get_flow_status(flow_params: FlowParams) -> str:
    """优先使用 hisStatus，其次 flowStatus"""
    return flow_params.his_status or flow_params.flow_status
```

**关键点**：
- `target_node_code` 和 `target_node_name` 可能是逗号分隔的多值字符串（并行网关产生多个目标）
- `flow_status` 优先级：`hisStatus > flowStatus > 根据skipType自动判断`

## 3. setCooperateHis() — 协作操作历史

> **对应源码**: `HisTaskServiceImpl.setCooperateHis()` (line 96-124)

转办、委派、加签、减签操作创建的历史记录。

```python
def set_cooperate_his(
    task: Task,
    node: Node,
    flow_params: FlowParams,
    collaborators: list[str]
) -> HisTask:
    """创建协作操作的历史记录"""
    flow_status = _get_flow_status(flow_params)
    his_task = HisTask(
        id=generate_id(),
        task_id=task.id,
        instance_id=task.instance_id,
        definition_id=task.definition_id,

        node_code=task.node_code,
        node_name=task.node_name,
        node_type=task.node_type,

        # 协作特有字段
        cooperate_type=flow_params.cooperate_type or CooperateType.APPROVAL,
        collaborator=",".join(collaborators),  # 协作人列表

        # 目标节点（协作操作指向当前节点本身）
        target_node_code=node.node_code,
        target_node_name=node.node_name,

        approver=flow_params.handler,
        skip_type=flow_params.skip_type,  # 通常是 NONE
        flow_status=flow_status if flow_status else FlowStatus.APPROVAL,
        form_custom=task.form_custom,
        form_path=task.form_path,
        message=flow_params.message,
        variable=flow_params.variable_str,
        ext=flow_params.his_task_ext,
        create_time=task.create_time,
    )
    return his_task
```

**关键点**：
- `collaborator` 存储参与协作的人员列表（逗号分隔）
- `skip_type` 通常为 `NONE`（协作操作不产生跳转）
- `target_node_code` 指向当前节点（不跳转）

## 4. setDeputeHisTask() — 委派办理历史

> **对应源码**: `HisTaskServiceImpl.setDeputeHisTask()` (line 127-154)

受托人完成委派任务时创建的历史记录。

```python
def set_depute_his_task(
    task: Task,
    flow_params: FlowParams,
    entrusted_user: User
) -> HisTask:
    """创建委派办理的历史记录"""
    flow_status = _get_flow_status(flow_params)
    his_task = HisTask(
        id=generate_id(),
        task_id=task.id,
        instance_id=task.instance_id,
        definition_id=task.definition_id,

        node_code=task.node_code,
        node_name=task.node_name,
        node_type=task.node_type,

        cooperate_type=CooperateType.DEPUTE,
        collaborator=entrusted_user.create_by,  # 委托人（发起委派的人）

        # 目标节点 = 当前节点（委派不跳转）
        target_node_code=task.node_code,
        target_node_name=task.node_name,

        approver=flow_params.handler,  # 受托人（实际办理的人）
        skip_type=flow_params.skip_type,
        flow_status=(
            flow_status if flow_status
            else FlowStatus.REJECT if SkipType.is_reject(flow_params.skip_type)
            else FlowStatus.PASS
        ),
        form_custom=task.form_custom,
        form_path=task.form_path,
        message=flow_params.message,
        variable=flow_params.variable_str,
        ext=flow_params.his_task_ext,
        create_time=task.create_time,
    )
    return his_task
```

## 5. setSignHisTask() — 会签/票签投票历史

> **对应源码**: `HisTaskServiceImpl.setSignHisTask()` (line 157-183)

会签/票签中间投票（尚未达到阈值）时创建的历史记录。

```python
def set_sign_his_task(
    task: Task,
    flow_params: FlowParams,
    node_ratio: Decimal,
    is_pass: bool
) -> HisTask:
    """创建会签/票签投票的历史记录"""
    flow_status = _get_flow_status(flow_params)
    his_task = HisTask(
        id=generate_id(),
        task_id=task.id,
        instance_id=task.instance_id,
        definition_id=task.definition_id,

        node_code=task.node_code,
        node_name=task.node_name,
        node_type=task.node_type,

        # 根据 nodeRatio 判断是会签还是票签
        cooperate_type=(
            CooperateType.COUNTERSIGN if is_countersign(node_ratio)
            else CooperateType.VOTE
        ),

        approver=flow_params.handler,
        message=flow_params.message,
        skip_type=SkipType.PASS if is_pass else SkipType.REJECT,
        flow_status=(
            flow_status if flow_status
            else FlowStatus.PASS if is_pass
            else FlowStatus.REJECT
        ),
        form_custom=task.form_custom,
        form_path=task.form_path,
        variable=flow_params.variable_str,
        ext=flow_params.his_task_ext,
        create_time=task.create_time,

        # 注意：投票历史没有 target_node_code（因为不跳转）
    )
    return his_task
```

**关键点**：
- 没有 `target_node_code` 和 `target_node_name`（投票不跳转）
- `cooperate_type` 根据 `node_ratio` 自动判断：`>=100` 为会签，否则为票签
- `skip_type` 记录该用户的投票选择（PASS 或 REJECT）

## 6. 表达式系统

> **对应源码**: `ExpressionUtil` (全文)

### 6.1 条件表达式（网关条件判断）

格式: `策略标识@@变量名|值`

| 策略标识 | 含义 | 示例 |
|---------|------|------|
| `eq` | 等于 | `eq@@flag\|4` |
| `ne` | 不等于 | `ne@@status\|rejected` |
| `gt` | 大于 | `gt@@amount\|1000` |
| `ge` | 大于等于 | `ge@@score\|60` |
| `lt` | 小于 | `lt@@age\|18` |
| `le` | 小于等于 | `le@@count\|5` |
| `like` | 包含 | `like@@name\|张` |
| `notLike` | 不包含 | `notLike@@name\|test` |

```python
def eval_condition(expression: str, variable: dict) -> bool:
    """
    评估条件表达式。
    expression: "eq@@flag|4"
    variable: {"flag": "4", "amount": 1000}

    策略匹配优先级：后注册的策略优先匹配（倒序遍历）。
    """
    for strategy in reversed(CONDITION_STRATEGIES):
        if expression.startswith(strategy.type):
            # 移除策略前缀
            expr = expression.replace(strategy.type + strategy.intercept_str, "")
            return strategy.eval(expr, variable)
    return False
```

### 6.2 办理人变量表达式

格式: `${变量名}`

用于节点的 `permission_flag` 字段，在运行时替换为实际的处理人。

```python
def eval_variable(add_tasks: list[Task], flow_params: FlowParams) -> None:
    """
    办理人变量替换。
    将节点配置中的 ${handler} 类型的表达式替换为实际值。
    """
    if not add_tasks:
        return

    variable = flow_params.variable
    for task in add_tasks:
        permissions = []
        for perm in task.permission_list:
            # 尝试变量替换
            result = _eval_variable_expression(perm, variable)
            if result:
                permissions.extend(result)
            else:
                permissions.append(perm)  # 无匹配策略，保留原值

        # 去重
        permissions = list(dict.fromkeys(permissions))

        # PermissionHandler 转换（角色/部门 → 用户ID）
        if permission_handler:
            permissions = permission_handler.convert_permissions(permissions)

        # 自定义下个任务处理人
        permissions = _next_handle(
            flow_params.next_handler_append,
            flow_params.next_handler,
            permissions
        )

        task.permission_list = permissions


def _next_handle(
    append: bool,
    next_handler: list[str] | None,
    permissions: list[str]
) -> list[str]:
    """处理 nextHandler 配置"""
    if not next_handler:
        return permissions
    if append:
        permissions.extend(next_handler)
    else:
        permissions = list(next_handler)
    return permissions
```

### 6.3 DefaultVariableStrategy

默认的变量替换策略，匹配 `${varName}` 格式：

```python
class DefaultVariableStrategy:
    type = "${"
    intercept_str = "}"

    def eval(self, expression: str, variable: dict) -> list[str]:
        """
        expression: 去掉前缀后的变量名，如 "handler"
        variable: {"handler": "user001"} 或 {"handler": ["user001", "user002"]}
        """
        value = variable.get(expression)
        if value is None:
            return []
        if isinstance(value, list):
            return [str(v) for v in value]
        return [str(value)]
```

## 7. 变量合并机制

> **对应源码**: `TaskServiceImpl.mergeVariable()` (line 553-560)

```python
def merge_variable(instance: Instance, variable: dict) -> None:
    """将流程变量合并到实例中（新值覆盖旧值）"""
    if variable:
        existing = json.loads(instance.variable) if instance.variable else {}
        existing.update(variable)
        instance.variable = json.dumps(existing)
```

变量合并发生在多个地方：
1. `skip()` 开始时：`merge(instance.variableMap, flowParams.variable)`
2. `setInsFinishInfo()` 中：`mergeVariable(instance, flowParams.variable)`
3. `evalVariable()` 前：再次 `merge(instance.variableMap, flowParams.variable)`

**优先级**：`flowParams.variable` > `instance.variableMap`（新值覆盖旧值）

## 8. 监听器系统

> **对应源码**: `ListenerUtil` (全文)

### 8.1 监听器类型

| 类型 | 常量 | 触发时机 |
|------|------|---------|
| 开始 | `LISTENER_START` | 任务开始处理前 |
| 完成 | `LISTENER_FINISH` | 任务处理完成后 |
| 创建 | `LISTENER_CREATE` | 新任务创建后 |
| 分派 | `LISTENER_ASSIGNMENT` | 任务分派（路由确定后） |
| 表单加载 | `LISTENER_FORM_LOAD` | 加载任务表单时 |

### 8.2 执行流程

```python
def execute_listener(listener_variable: ListenerVariable, listener_type: str) -> None:
    """
    执行监听器。优先级：
    1. 节点级监听器（node.listener_path + node.listener_type）
    2. 定义级监听器（definition.listener_path + definition.listener_type）
    3. 全局监听器（FlowEngine.global_listener）
    """
    # 节点级
    _execute(listener_variable, listener_type,
             listener_variable.node.listener_path,
             listener_variable.node.listener_type)

    # 定义级
    _execute(listener_variable, listener_type,
             listener_variable.definition.listener_path,
             listener_variable.definition.listener_type)

    # 全局
    if global_listener:
        global_listener.notify(listener_type, listener_variable)
```

### 8.3 监听器配置格式

- `listener_type`: 逗号分隔的类型列表，如 `"start,finish,create"`
- `listener_path`: `@@` 分隔的路径列表，与 `listener_type` 一一对应
  - 类路径: `com.example.MyListener`
  - 表达式: `#{@bean.method(#listenerVariable)}`
  - 带参数: `com.example.MyListener({"key":"value"})`

### 8.4 endCreateListener() — 完成+创建监听器

```python
def end_create_listener(listener_variable: ListenerVariable) -> None:
    """
    执行当前任务的完成监听器，然后执行下一任务的创建监听器。
    """
    # 1. 执行完成监听器
    execute_listener(listener_variable, Listener.LISTENER_FINISH)

    # 2. 对每个非结束的下一节点执行创建监听器
    for node in listener_variable.next_nodes:
        if not NodeType.is_end(node.node_type):
            next_task = next(
                (t for t in listener_variable.next_tasks if t.node_code == node.node_code),
                None
            )
            listener_variable.node = node
            listener_variable.next_nodes = None
            listener_variable.task = next_task
            listener_variable.next_tasks = None
            execute_listener(listener_variable, Listener.LISTENER_CREATE)
```

## 9. FlowParams 完整字段

> **对应源码**: `FlowParams` (全文)

| 字段 | 类型 | 说明 |
|------|------|------|
| `flow_code` | str | 流程编码（启动时使用） |
| `handler` | str | 当前办理人标识 |
| `node_code` | str | 指定跳转目标节点编码 |
| `permission_flag` | list[str] | 当前用户的权限标识列表 |
| `skip_type` | str | 跳转类型 (PASS/REJECT/NONE) |
| `message` | str | 审批意见 |
| `variable` | dict | 流程变量 |
| `flow_status` | str | 自定义流程实例状态 |
| `his_status` | str | 自定义历史任务状态 |
| `activity_status` | int | 激活状态 |
| `cooperate_type` | int | 协作类型 |
| `ext` | str | 扩展字段 |
| `his_task_ext` | str | 历史任务扩展字段 |
| `add_handlers` | list[str] | 增加的办理人 |
| `reduction_handlers` | list[str] | 减少的办理人 |
| `ignore` | bool | 忽略权限校验 |
| `ignore_depute` | bool | 忽略委派处理 |
| `ignore_cooperate` | bool | 忽略协作处理 |
| `next_handler` | list[str] | 自定义下个任务处理人 |
| `next_handler_append` | bool | 处理人追加(True)/覆盖(False) |

**handler 自动获取**：如果未设置，通过 `PermissionHandler.getHandler()` 自动获取。
**permission_flag 自动获取**：如果未设置，通过 `PermissionHandler.permissions()` 自动获取。
