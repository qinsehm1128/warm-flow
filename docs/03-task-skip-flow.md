# 任务跳转核心流程详解

> **关联文档**: [01-协作审批算法](./01-cooperation-algorithm.md) | [02-网关路由与汇聚](./02-gateway-routing.md) | [04-委派与转办](./04-delegation-transfer.md) | [07-历史任务与变量](./07-history-variables.md)
>
> **对应源码**: `TaskServiceImpl.skip()` (line 164-232) | `InsServiceImpl.start()` (line 56-112)

## 1. skip() 主流程 — 完整时序

```
skip(flowParams, task) -> Instance
│
├── 1. getAndCheck(task)
│   ├── 校验 task 非空
│   ├── 获取 instance = insService.getById(task.instanceId)
│   ├── 获取 definition = defService.getById(instance.definitionId)
│   ├── 校验 definition 和 instance 都处于激活状态
│   ├── 校验 instance 不是已结束状态（nodeType != END）
│   ├── 获取 nowNode = nodeService.getByDefIdAndNodeCode(task.definitionId, task.nodeCode)
│   └── 返回 R(instance, definition, nowNode, task)
│
├── 2. 合并变量
│   └── flowParams.variable = merge(instance.variableMap, flowParams.variable)
│
├── 3. 校验跳转类型
│   └── 非起始节点 → skipType 不能为空
│
├── 4. 加载任务用户列表
│   └── task.userList = userService.listByAssociatedAndTypes(task.id)
│
├── 5. 获取流程组合数据
│   └── flowCombine = defService.getFlowCombineNoDef(definition.id)
│       (包含 allNodes + allSkips)
│
├── 6. 执行开始监听器 → 参见 [07-历史任务与变量 §监听器]
│
├── 7. 委派处理 → 参见 [04-委派与转办 §handleDepute]
│   └── if handleDepute(task, flowParams) → return instance
│
├── 8. 权限校验 → checkAuth()
│
├── 9. 协作处理 → 参见 [01-协作审批算法]
│   └── if cooperate(nowNode, task, flowParams) → return instance
│
├── 10. 路由计算 → 参见 [02-网关路由与汇聚]
│   ├── pathWayData = PathWayData(insId=task.instanceId, skipType=flowParams.skipType)
│   ├── nextNode = nodeService.getNextNode(nowNode, flowParams.nodeCode, flowParams.skipType, pathWayData, flowCombine)
│   └── nextNodes = nodeService.getNextByCheckGateway(flowParams.variable, nextNode, pathWayData, flowCombine)
│
├── 11. 并行汇聚检查 → 参见 [02-网关路由与汇聚 §并行网关汇聚]
│   └── filterCanNewTask(pathWayData, instance, nextNodes)
│
├── 12. 更新流程图元数据 → 参见 [06-流程图元数据]
│   ├── pathWayData.targetNodes.addAll(nextNodes)
│   └── instance.defJson = chartService.skipMetadata(pathWayData)
│
├── 13. 构建新待办任务
│   └── addTasks = [addTask(node, instance, definition, flowParams) for node in nextNodes]
│
├── 14. 办理人变量替换 → 参见 [07-历史任务与变量 §表达式系统]
│   └── ExpressionUtil.evalVariable(addTasks, flowParams)
│
├── 15. 执行分派监听器
│
├── 16. 更新流程信息 → updateFlowInfo()
│   ├── 保存历史任务
│   ├── 删除当前待办 + 用户
│   ├── 设置实例完成信息
│   ├── 批量保存新待办
│   ├── 更新实例
│   └── 保存新待办的用户
│
├── 17. 一票否决 → 参见 §5
│   └── if REJECT → oneVoteVeto(task, nextNodes[0].nodeCode, flowCombine)
│
├── 18. 处理未完成任务 → 参见 §6
│   └── handUndoneTask(instance)
│
├── 19. 执行完成和创建监听器
│
└── 20. 返回 instance
```

## 2. getAndCheck() — 前置校验

```python
@dataclass
class R:
    """内部数据容器，封装一次操作所需的所有关联实体"""
    instance: Instance
    definition: Definition
    now_node: Node
    task: Task

def get_and_check(task: Task) -> R:
    assert task is not None, "待办任务不存在"

    instance = ins_service.get_by_id(task.instance_id)
    assert instance is not None, "流程实例不存在"

    definition = def_service.get_by_id(instance.definition_id)
    assert _judge_activity_status(definition, instance), "流程未激活"
    assert not NodeType.is_end(instance.node_type), "流程已结束"

    now_node = node_service.get_by_def_id_and_node_code(
        task.definition_id, task.node_code
    )
    assert now_node is not None, "当前节点丢失"

    return R(instance, definition, now_node, task)

def _judge_activity_status(definition: Definition, instance: Instance) -> bool:
    return (
        ActivityStatus.is_activity(definition.activity_status)
        and ActivityStatus.is_activity(instance.activity_status)
    )
```

## 3. checkAuth() — 权限校验

```python
def check_auth(task: Task, flow_params: FlowParams) -> None:
    """检查当前处理人是否有权限办理此任务"""
    if flow_params.ignore:
        return  # ignore 模式跳过权限校验

    # 获取任务的所有权限人
    permissions = [user.processed_by for user in task.user_list]

    # 当前办理人的权限标识和任务权限人必须有交集
    if permissions and (
        not flow_params.permission_flag
        or not set(flow_params.permission_flag) & set(permissions)
    ):
        raise FlowException("当前用户无权限办理")
```

## 4. addTask() — 构建新待办任务

```python
def add_task(
    node: Node,
    instance: Instance,
    definition: Definition,
    flow_params: FlowParams
) -> Task:
    task = Task()
    task.id = generate_id()
    task.definition_id = instance.definition_id
    task.instance_id = instance.id
    task.node_code = node.node_code
    task.node_name = node.node_name
    task.node_type = node.node_type
    task.create_time = datetime.now()

    # 流程状态
    task.flow_status = flow_params.flow_status or _set_flow_status(
        node.node_type, flow_params.skip_type
    )

    # 权限列表（从节点配置中获取，按 @@ 分割）
    task.permission_list = node.permission_flag.split("@@") if node.permission_flag else []

    # 表单路径（节点级优先，否则用定义级）
    if node.form_custom and node.form_path:
        task.form_custom = node.form_custom
        task.form_path = node.form_path
    else:
        task.form_custom = definition.form_custom
        task.form_path = definition.form_path

    return task

def _set_flow_status(node_type: int, skip_type: str) -> str:
    """根据节点类型和跳转类型确定流程状态"""
    if NodeType.is_start(node_type):
        return FlowStatus.TOBESUBMIT      # 待提交
    elif NodeType.is_end(node_type):
        return FlowStatus.FINISHED         # 已完成
    elif SkipType.is_reject(skip_type):
        return FlowStatus.REJECT           # 已退回
    else:
        return FlowStatus.APPROVAL         # 审批中
```

## 5. oneVoteVeto() — 一票否决

当退回操作发生时，退回目标节点之后的所有正在执行的待办任务会被强制终止。

```python
def one_vote_veto(task: Task, next_node_code: str, flow_combine: FlowCombine) -> None:
    """
    一票否决：退回时，目标节点之后所有未完成的待办任务转为失效。

    例：流程 A→B→C→D，从 C 退回到 A：
    如果 D 节点有正在执行的任务（并行场景），这些任务会被清除。
    """
    # 获取当前实例的所有待办任务
    tasks = task_service.list(Task(instance_id=task.instance_id))

    # 获取退回目标节点的所有后置节点
    suffix_nodes = node_service.suffix_node_list(next_node_code, flow_combine)
    suffix_codes = {n.node_code for n in suffix_nodes}

    # 找出属于后置节点的未完成任务
    undone_tasks = [t for t in tasks if t.node_code in suffix_codes]

    if undone_tasks:
        _remove_and_user(undone_tasks)  # 删除任务 + 关联用户
```

## 6. setInsFinishInfo() — 实例完成信息更新

```python
def set_ins_finish_info(
    instance: Instance,
    add_tasks: list[Task],
    flow_params: FlowParams
) -> None:
    """更新流程实例的节点信息和状态"""
    instance.update_time = datetime.now()

    # 合并流程变量到实例
    merge_variable(instance, flow_params.variable)

    if add_tasks:
        # 优先找到 END 节点任务
        finally_task = None
        remaining_tasks = []
        for task in add_tasks:
            if NodeType.is_end(task.node_type):
                finally_task = task
            else:
                remaining_tasks.append(task)

        # 如果有 END 节点，从 add_tasks 中移除它（不创建待办）
        if finally_task:
            add_tasks.clear()
            add_tasks.extend(remaining_tasks)
        else:
            # 否则取最合适的任务
            finally_task = _get_next_task(add_tasks)

        # 更新实例的当前节点信息
        instance.node_type = finally_task.node_type
        instance.node_code = finally_task.node_code
        instance.node_name = finally_task.node_name
        instance.flow_status = finally_task.flow_status

def _get_next_task(tasks: list[Task]) -> Task:
    """选择代表任务：END > 唯一任务 > ID最大的"""
    if len(tasks) == 1:
        return tasks[0]
    for task in tasks:
        if NodeType.is_end(task.node_type):
            return task
    return max(tasks, key=lambda t: t.id)
```

## 7. handUndoneTask() — 处理未完成任务

```python
def hand_undone_task(instance: Instance) -> None:
    """
    流程到达 END 节点后，如果还有未完成的待办任务（并行场景），
    将这些任务清除。
    """
    if NodeType.is_end(instance.node_type):
        task_list = task_service.list(Task(instance_id=instance.id))
        if task_list:
            _remove_and_user(task_list)
```

## 8. updateFlowInfo() — 更新流程信息

这是 skip() 的核心数据持久化步骤：

```python
def update_flow_info(
    task: Task,
    instance: Instance,
    add_tasks: list[Task],
    flow_params: FlowParams,
    next_nodes: list[Node]
) -> None:
    # 1. 保存历史任务
    his_task = his_task_service.set_skip_ins_his(task, next_nodes, flow_params)
    his_task_service.save(his_task)

    # 2. 删除当前待办任务 + 关联用户
    _remove_and_user([task])

    # 3. 为新任务设置处理人
    users = user_service.task_add_users(add_tasks)

    # 4. 设置实例完成信息
    set_ins_finish_info(instance, add_tasks, flow_params)

    # 5. 批量保存新待办任务
    if add_tasks:
        task_service.save_batch(add_tasks)

    # 6. 更新实例
    ins_service.update_by_id(instance)

    # 7. 保存新待办的权限人
    user_service.save_batch(users)
```

## 9. start() — 流程实例启动

> **对应源码**: `InsServiceImpl.start()` (line 56-112)

```python
def start(business_id: str, flow_params: FlowParams) -> Instance:
    assert flow_params.flow_code, "流程编码不能为空"
    assert business_id, "业务ID不能为空"

    # 1. 获取已发布的流程定义
    definition = def_service.get_publish_by_flow_code(flow_params.flow_code)
    assert definition is not None, "未找到已发布的流程定义"
    flow_combine = def_service.get_flow_combine(definition)

    # 2. 获取开始节点
    start_node = next(
        (n for n in flow_combine.all_nodes if NodeType.is_start(n.node_type)), None
    )
    assert start_node is not None, "缺少开始节点"
    assert definition.activity_status != ActivityStatus.SUSPENDED, "流程定义未激活"

    flow_params.skip_type = SkipType.PASS

    # 3. 执行开始监听器

    # 4. 获取下一节点（处理网关展开）
    path_way_data = PathWayData(def_id=start_node.definition_id, skip_type=flow_params.skip_type)
    next_nodes = node_service.get_next_node_list(
        start_node, None, flow_params.skip_type,
        flow_params.variable, path_way_data, flow_combine
    )

    # 5. 创建流程实例
    instance = Instance(
        id=generate_id(),
        definition_id=start_node.definition_id,
        business_id=business_id,
        node_type=next_nodes[0].node_type,
        node_code=next_nodes[0].node_code,
        node_name=next_nodes[0].node_name,
        flow_status=flow_params.flow_status or FlowStatus.TOBESUBMIT,
        activity_status=ActivityStatus.ACTIVITY,
        variable=json.dumps(flow_params.variable),
        create_by=flow_params.handler,
        update_by=flow_params.handler,
        create_time=datetime.now(),
        update_time=datetime.now(),
        ext=flow_params.ext,
    )

    # 6. 创建开始节点的历史任务
    start_task = Task(
        id=generate_id(),
        instance_id=instance.id,
        definition_id=start_node.definition_id,
        node_code=start_node.node_code,
        node_name=start_node.node_name,
        node_type=start_node.node_type,
    )
    his_task = his_task_service.set_skip_ins_his(start_task, next_nodes, flow_params)

    # 7. 创建后续待办任务
    add_tasks = [add_task(node, instance, definition, flow_params) for node in next_nodes]

    # 8. 办理人变量替换
    if add_tasks:
        ExpressionUtil.eval_variable(add_tasks, flow_params)

    # 9. 设置流程图元数据
    path_way_data.target_nodes.extend(next_nodes)
    instance.def_json = chart_service.start_metadata(path_way_data)

    # 10. 执行分派监听器

    # 11. 保存流程信息
    set_ins_finish_info(instance, add_tasks, flow_params)
    if add_tasks:
        users = user_service.task_add_users(add_tasks)
        task_service.save_batch(add_tasks)
        user_service.save_batch(users)
    his_task_service.save(his_task)
    ins_service.save(instance)

    # 12. 执行完成和创建监听器

    return instance
```

## 10. 其他跳转操作

### 10.1 rejectLast() — 退回到上一步

```python
def reject_last(task: Task, flow_params: FlowParams) -> Instance:
    flow_params.skip_type = SkipType.REJECT
    assert task is not None, "待办任务不存在"

    # 查询历史任务，找到跳转到当前节点的最近一条 PASS 记录
    his_task_list = his_task_service.get_by_ins_id(task.instance_id)
    last_his_task = None
    max_id = -1

    for ht in his_task_list:
        if not ht.target_node_code or not SkipType.is_pass(ht.skip_type):
            continue
        target_codes = ht.target_node_code.split(",")
        if task.node_code in target_codes and ht.id > max_id:
            last_his_task = ht
            max_id = ht.id

    assert last_his_task is not None, "未找到上一步任务"
    flow_params.node_code = last_his_task.node_code
    return skip(flow_params, task)
```

### 10.2 revoke() — 撤回

撤回由**发起人**操作，将流程退回到开始节点后的第一个中间节点。

核心逻辑：
1. 校验操作人是发起人 (`instance.create_by == flowParams.handler`)
2. 获取开始节点后的下一个节点
3. 删除当前所有待办任务并转历史
4. 在退回目标节点创建新待办

### 10.3 termination() — 终止

将流程直接跳转到结束节点，标记为终止状态。

> **参见**: 各操作的历史任务记录方式 → [07-历史任务与变量](./07-history-variables.md)
