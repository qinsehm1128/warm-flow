# 委派与转办详解

> **关联文档**: [03-任务跳转核心流程](./03-task-skip-flow.md) | [01-协作审批算法](./01-cooperation-algorithm.md) | [07-历史任务与变量](./07-history-variables.md)
>
> **对应源码**: `TaskServiceImpl` (line 386-491, 663-689)

## 1. 协作类型概览

| 类型 | CooperateType | key | 含义 |
|------|--------------|-----|------|
| 无 | APPROVAL | 1 | 正常审批 |
| 转办 | TRANSFER | 2 | 将任务转给他人，自己不再参与 |
| 委派 | DEPUTE | 3 | 委托他人审批，但最终自己仍需确认 |
| 会签 | COUNTERSIGN | 4 | 所有人一起审批 |
| 票签 | VOTE | 5 | 按比例投票 |
| 加签 | ADD_SIGNATURE | 6 | 增加审批人 |
| 减签 | REDUCTION_SIGNATURE | 7 | 减少审批人 |

> 会签/票签的算法逻辑见 [01-协作审批算法](./01-cooperation-algorithm.md)

## 2. 转办 (Transfer)

### 2.1 流程

```
transfer(taskId, flowParams) -> bool
│
├── 1. 校验参数
│   ├── taskId 非空
│   ├── handler（当前操作人）非空
│   └── addHandlers（受转人列表）非空
│
├── 2. 去重校验
│   ├── 查询受转人是否已被转办过（UserType=TRANSFER）
│   └── 如果已存在 → 抛异常 "已经转办过"
│
├── 3. 设置参数
│   ├── cooperateType = TRANSFER
│   └── reductionHandlers = [handler]（将自己从待办中移除）
│
└── 4. 调用 updateHandler(taskId, flowParams)
```

### 2.2 数据变化

- **User 表**：删除原办理人，新增受转人（type=TRANSFER）
- **HisTask 表**：新增一条协作记录（cooperate_type=TRANSFER）

## 3. 委派 (Depute)

### 3.1 流程

```
depute(taskId, flowParams) -> bool
│
├── 1. 校验参数（同转办）
│
├── 2. 去重校验
│   ├── 查询受托人是否已被委派过（UserType=DEPUTE）
│   └── 如果已存在 → 抛异常 "已经委派过"
│
├── 3. 设置参数
│   ├── cooperateType = DEPUTE
│   └── reductionHandlers = [handler]（将自己从待办中移除）
│
└── 4. 调用 updateHandler(taskId, flowParams)
```

### 3.2 委派后受托人办理 — handleDepute()

> **对应源码**: `TaskServiceImpl.handleDepute()` (line 663-689)

当受托人处理任务时（在 `skip()` 的早期阶段执行），需要特殊处理：

```
handleDepute(task, flowParams) -> bool
│
├── 1. 从 task.userList 中筛选受托人
│   └── type == DEPUTE 且 processedBy == flowParams.handler
│
├── 2. 未找到受托人? → return false（不是委派场景，继续正常流程）
│
├── 3. 记录受托人处理历史
│   ├── 创建 HisTask（cooperateType=DEPUTE）
│   │   ├── targetNodeCode = task.nodeCode（不跳转，留在当前节点）
│   │   ├── collaborator = entrustedUser.createBy（委托人）
│   │   └── flowStatus = PASS 或 REJECT（根据skipType决定）
│   └── 保存历史任务
│
├── 4. 删除受托人的 User 记录
│
├── 5. 检查委托人是否仍在 User 表中
│   └── 查询 associated=taskId, processedBy=委托人, type=APPROVAL
│
├── 6. 委托人不存在?
│   └── 新建 User 记录（type=APPROVAL, processedBy=委托人）
│       ← 委托人回到待办列表，参考受托人意见决定是否审批
│
└── 7. return true（已处理委派，skip() 直接返回 instance）
```

**关键点**：受托人办理后，流程**不跳转**。委托人需要再次审批才能推进流程。

```python
def handle_depute(task: Task, flow_params: FlowParams) -> bool:
    """处理委派场景。返回 True 表示已处理委派，skip() 应直接返回。"""
    # 1. 查找受托人
    entrusted_users = [
        u for u in task.user_list
        if u.type == UserType.DEPUTE and u.processed_by == flow_params.handler
    ]
    if not entrusted_users:
        return False  # 不是委派场景

    entrusted_user = entrusted_users[0]

    # 2. 创建委派处理历史
    his_task = his_task_service.set_depute_his_task(task, flow_params, entrusted_user)
    his_task_service.save(his_task)

    # 3. 移除受托人
    user_service.remove_by_id(entrusted_user.id)

    # 4. 检查委托人是否仍在待办列表
    depute_user = user_service.get_one(User(
        associated=task.id,
        processed_by=entrusted_user.create_by,
        type=UserType.APPROVAL
    ))

    if depute_user is None:
        # 5. 委托人不在列表中，重新添加
        new_user = user_service.structure_user(
            associated=entrusted_user.associated,
            permission=entrusted_user.create_by,
            user_type=UserType.APPROVAL,
            handler=entrusted_user.processed_by
        )
        user_service.save(new_user)

    return True
```

## 4. 加签 (Add Signature)

### 4.1 流程

```
addSignature(taskId, flowParams) -> bool
│
├── 1. 校验参数
│   ├── taskId 非空
│   ├── handler 非空
│   └── addHandlers 非空
│
├── 2. 去重校验
│   ├── 查询被加签人是否已有 APPROVAL 类型的 User 记录
│   └── 如果已存在 → 抛异常 "已经加签过"
│
├── 3. cooperateType = ADD_SIGNATURE
│
└── 4. 调用 updateHandler(taskId, flowParams)
```

## 5. 减签 (Reduction Signature)

### 5.1 流程

```
reductionSignature(taskId, flowParams) -> bool
│
├── 1. 校验参数
│   ├── taskId 非空
│   ├── handler 非空
│   └── reductionHandlers 非空
│
├── 2. 人数校验
│   ├── 获取当前 APPROVAL + TRANSFER 类型的用户
│   └── 只剩 1 人或无人 → 抛异常 "减签后至少保留一人"
│
├── 3. cooperateType = REDUCTION_SIGNATURE
│
└── 4. 调用 updateHandler(taskId, flowParams)
```

## 6. updateHandler() — 统一处理入口

> **对应源码**: `TaskServiceImpl.updateHandler()` (line 437-491)

所有协作操作（转办/委派/加签/减签）最终都调用此方法：

```python
def update_handler(task_id: int, flow_params: FlowParams) -> bool:
    # 1. 前置校验
    r = get_and_check(task_id)
    flow_params.variable = merge(r.instance.variable_map, flow_params.variable)

    # 2. 执行开始监听器

    # 3. 权限校验（非 ignore 模式）
    if not flow_params.ignore:
        permissions = flow_params.permission_flag
        task_permissions = user_service.get_permission(
            task_id, UserType.APPROVAL, UserType.TRANSFER, UserType.DEPUTE
        )
        if task_permissions and (
            not permissions or not set(permissions) & set(task_permissions)
        ):
            raise FlowException("当前用户无权限")

    # 4. skipType 设为 NONE（协作操作不产生跳转）
    flow_params.skip_type = SkipType.NONE

    his_task = None

    # 5. 删除减少的办理人
    if flow_params.reduction_handlers:
        for handler in flow_params.reduction_handlers:
            user_service.remove(User(associated=task_id, processed_by=handler))
        his_task = his_task_service.set_cooperate_his(
            r.task, r.now_node, flow_params, flow_params.reduction_handlers
        )

    # 6. 新增办理人
    if flow_params.add_handlers:
        # 确定 User 类型
        if flow_params.cooperate_type == CooperateType.TRANSFER:
            user_type = UserType.TRANSFER
        elif flow_params.cooperate_type == CooperateType.DEPUTE:
            user_type = UserType.DEPUTE
        else:
            user_type = UserType.APPROVAL

        users = [
            user_service.structure_user(task_id, perm, user_type, flow_params.handler)
            for perm in flow_params.add_handlers
        ]
        user_service.save_batch(users)

        his_task = his_task_service.set_cooperate_his(
            r.task, r.now_node, flow_params, flow_params.add_handlers
        )

    # 7. 保存历史记录
    if his_task:
        his_task_service.save(his_task)

    # 8. 执行完成监听器
    return True
```

## 7. User 表类型说明

| UserType | key | 说明 | 来源 |
|----------|-----|------|------|
| APPROVAL | 审批 | 正常审批人 | 节点 permission_flag 配置 |
| TRANSFER | 转办 | 被转办的处理人 | transfer() 操作新增 |
| DEPUTE | 委派 | 被委派的受托人 | depute() 操作新增 |

**User 表关键字段**:

| 字段 | 说明 |
|------|------|
| `associated` | 关联的任务 ID (task.id) |
| `processed_by` | 处理人标识 |
| `type` | 用户类型 (APPROVAL/TRANSFER/DEPUTE) |
| `create_by` | 谁创建的此记录（转办/委派时记录操作人） |

## 8. 完整场景示例

### 委派场景

```
1. 任务到达节点 A，办理人为 UserX
   User 表: {associated=taskId, processed_by=UserX, type=APPROVAL}

2. UserX 委派给 UserY
   User 表: - {associated=taskId, processed_by=UserX, type=APPROVAL} ← 被删除
            + {associated=taskId, processed_by=UserY, type=DEPUTE, create_by=UserX}
   HisTask: {cooperate_type=DEPUTE, collaborator=UserY}

3. UserY 办理（触发 handleDepute）
   → 创建历史: {cooperate_type=DEPUTE, approver=UserY, collaborator=UserX}
   → 删除 UserY 的 User 记录
   → 重新创建 UserX 的 APPROVAL 记录
   → skip() 直接返回 instance（不跳转）

4. UserX 再次审批（正常 skip 流程）
   → 流程继续流转到下一节点
```
