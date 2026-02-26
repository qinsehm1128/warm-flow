"""
warm-flow 核心业务逻辑实现参考
============================

本文件包含从 Java 源码精确翻译的 Python 业务逻辑实现。
配合技术文档 01-07 使用，可独立完成 FastAPI 版本的开发。

关联文档:
- 01-cooperation-algorithm.md  协作审批算法
- 02-gateway-routing.md        网关路由与汇聚
- 03-task-skip-flow.md         任务跳转核心流程
- 04-delegation-transfer.md    委派与转办
- 05-definition-management.md  流程定义管理
- 06-chart-metadata.md         流程图元数据
- 07-history-variables.md      历史任务与变量
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import IntEnum
from typing import Any, Callable, Optional

# ============================================================================
# 第一部分: 枚举与常量
# ============================================================================


class NodeType(IntEnum):
    """节点类型"""
    START = 0       # 开始节点
    BETWEEN = 1     # 中间节点
    END = 2         # 结束节点
    SERIAL = 3      # 互斥网关（排他网关）
    PARALLEL = 4    # 并行网关

    @staticmethod
    def is_start(t: int) -> bool:
        return t == NodeType.START

    @staticmethod
    def is_between(t: int) -> bool:
        return t == NodeType.BETWEEN

    @staticmethod
    def is_end(t: int) -> bool:
        return t == NodeType.END

    @staticmethod
    def is_gateway(t: int) -> bool:
        return t in (NodeType.SERIAL, NodeType.PARALLEL)

    @staticmethod
    def is_gateway_serial(t: int) -> bool:
        return t == NodeType.SERIAL

    @staticmethod
    def is_gateway_parallel(t: int) -> bool:
        return t == NodeType.PARALLEL


class SkipType:
    """跳转类型"""
    PASS = "PASS"
    REJECT = "REJECT"
    NONE = "NONE"

    @staticmethod
    def is_pass(s: str) -> bool:
        return s == SkipType.PASS

    @staticmethod
    def is_reject(s: str) -> bool:
        return s == SkipType.REJECT


class FlowStatus:
    """流程状态"""
    TOBESUBMIT = "0"    # 待提交
    APPROVAL = "1"      # 审批中
    PASS = "2"          # 审批通过
    REJECT = "8"        # 已退回
    FINISHED = "9"      # 已完成
    CANCEL = "3"        # 已撤回
    TERMINATE = "4"     # 已终止
    TASK_BACK = "5"     # 已回退


class CooperateType(IntEnum):
    """协作类型"""
    APPROVAL = 1            # 无(正常审批)
    TRANSFER = 2            # 转办
    DEPUTE = 3              # 委派
    COUNTERSIGN = 4         # 会签
    VOTE = 5                # 票签
    ADD_SIGNATURE = 6       # 加签
    REDUCTION_SIGNATURE = 7 # 减签

    @staticmethod
    def is_or_sign(ratio: Optional[Decimal]) -> bool:
        """或签: ratio为空或<=0"""
        return ratio is None or ratio <= Decimal("0")

    @staticmethod
    def is_countersign(ratio: Optional[Decimal]) -> bool:
        """会签: ratio>=100"""
        return ratio is not None and ratio >= Decimal("100")

    @staticmethod
    def is_vote_sign(ratio: Optional[Decimal]) -> bool:
        """票签: 0 < ratio < 100"""
        return ratio is not None and Decimal("0") < ratio < Decimal("100")


class UserType:
    """用户类型"""
    APPROVAL = "1"    # 审批
    TRANSFER = "2"    # 转办
    DEPUTE = "3"      # 委派


class ChartStatus(IntEnum):
    """流程图节点状态"""
    NOT_DONE = 0    # 未办理
    TO_DO = 1       # 待办理
    DONE = 2        # 已办理

    @staticmethod
    def is_not_done(k: int) -> bool:
        return k == ChartStatus.NOT_DONE

    @staticmethod
    def is_to_do(k: int) -> bool:
        return k == ChartStatus.TO_DO


class ActivityStatus(IntEnum):
    """激活状态"""
    SUSPENDED = 0   # 挂起
    ACTIVITY = 1    # 激活

    @staticmethod
    def is_activity(s: int) -> bool:
        return s == ActivityStatus.ACTIVITY

    @staticmethod
    def is_suspended(s: int) -> bool:
        return s == ActivityStatus.SUSPENDED


class PublishStatus(IntEnum):
    """发布状态"""
    UNPUBLISHED = 0  # 未发布
    PUBLISHED = 1    # 已发布
    EXPIRED = 9      # 已失效


# ============================================================================
# 第二部分: 数据传输对象 (DTO)
# ============================================================================


@dataclass
class FlowParams:
    """流程操作参数"""
    flow_code: Optional[str] = None         # 流程编码
    handler: Optional[str] = None           # 当前办理人
    node_code: Optional[str] = None         # 指定跳转节点编码
    permission_flag: list[str] = field(default_factory=list)  # 权限标识
    skip_type: Optional[str] = None         # 跳转类型 PASS/REJECT/NONE
    message: Optional[str] = None           # 审批意见
    variable: dict[str, Any] = field(default_factory=dict)  # 流程变量
    flow_status: Optional[str] = None       # 自定义流程状态
    his_status: Optional[str] = None        # 自定义历史任务状态
    cooperate_type: Optional[int] = None    # 协作类型
    ext: Optional[str] = None               # 扩展字段
    his_task_ext: Optional[str] = None      # 历史任务扩展字段
    add_handlers: list[str] = field(default_factory=list)       # 增加办理人
    reduction_handlers: list[str] = field(default_factory=list) # 减少办理人
    ignore: bool = False                    # 忽略权限校验
    ignore_depute: bool = False             # 忽略委派处理
    ignore_cooperate: bool = False          # 忽略协作处理
    next_handler: Optional[list[str]] = None  # 自定义下个任务处理人
    next_handler_append: bool = False       # 处理人追加(True)/覆盖(False)

    @property
    def variable_str(self) -> Optional[str]:
        return json.dumps(self.variable) if self.variable else None


@dataclass
class PathWayData:
    """办理过程途径数据（用于流程图渲染）"""
    def_id: Optional[int] = None
    ins_id: Optional[int] = None
    skip_type: Optional[str] = None
    target_nodes: list = field(default_factory=list)
    path_way_nodes: list = field(default_factory=list)
    path_way_skips: list = field(default_factory=list)


@dataclass
class FlowCombine:
    """流程组合数据"""
    definition: Any = None
    all_nodes: list = field(default_factory=list)
    all_skips: list = field(default_factory=list)


@dataclass
class _R:
    """内部数据容器"""
    instance: Any
    definition: Any
    now_node: Any
    task: Any


# ============================================================================
# 第三部分: 工具函数
# ============================================================================


def group_by(items: list, key: Callable) -> dict:
    """按键分组"""
    result = {}
    for item in items:
        k = key(item)
        result.setdefault(k, []).append(item)
    return result


def group_by_filter(predicate: Callable, items: list, key: Callable) -> dict:
    """过滤后按键分组"""
    return group_by([i for i in items if predicate(i)], key)


def merge_all(*dicts) -> dict:
    """合并多个字典，后面的覆盖前面的"""
    result = {}
    for d in dicts:
        if d:
            result.update(d)
    return result


# ============================================================================
# 第四部分: TaskService — 核心跳转逻辑
# 参见: 03-task-skip-flow.md
# ============================================================================


class TaskService:
    """待办任务核心服务"""

    def __init__(self, ins_service, def_service, node_service,
                 his_task_service, user_service, chart_service, skip_service):
        self.ins_service = ins_service
        self.def_service = def_service
        self.node_service = node_service
        self.his_task_service = his_task_service
        self.user_service = user_service
        self.chart_service = chart_service
        self.skip_service = skip_service

    # ------ 快捷方法 ------

    def pass_task(self, task_id: int, message: str = None,
                  variable: dict = None) -> Any:
        return self.skip(task_id, FlowParams(
            skip_type=SkipType.PASS, message=message, variable=variable or {}
        ))

    def reject_task(self, task_id: int, message: str = None,
                    variable: dict = None) -> Any:
        return self.skip(task_id, FlowParams(
            skip_type=SkipType.REJECT, message=message, variable=variable or {}
        ))

    # ------ 主方法 ------

    def skip(self, task_id_or_params, task_or_params=None) -> Any:
        """统一跳转入口"""
        if isinstance(task_id_or_params, int):
            task = self._get_by_id(task_id_or_params)
            flow_params = task_or_params
        else:
            flow_params = task_id_or_params
            task = task_or_params
        return self._skip_impl(flow_params, task)

    def _skip_impl(self, flow_params: FlowParams, task) -> Any:
        """
        skip() 核心实现
        参见: 03-task-skip-flow.md §1
        """
        # 1. 前置校验
        r = self._get_and_check(task)

        # 2. 合并变量
        flow_params.variable = merge_all(
            r.instance.variable_map, flow_params.variable
        )

        # 3. 非起始节点必须有跳转类型
        if not NodeType.is_start(task.node_type):
            assert flow_params.skip_type, "跳转类型不能为空"

        # 4. 加载任务用户
        task.user_list = self.user_service.list_by_associated_and_types(task.id)

        # 5. 获取流程组合数据
        flow_combine = self.def_service.get_flow_combine_no_def(r.definition.id)

        # 6. 执行开始监听器（略）

        # 7. 委派处理
        # 参见: 04-delegation-transfer.md §3.2
        if not flow_params.ignore_depute and self._handle_depute(task, flow_params):
            return r.instance

        # 8. 权限校验
        self._check_auth(task, flow_params)

        # 9. 协作处理（或签/会签/票签）
        # 参见: 01-cooperation-algorithm.md
        if not flow_params.ignore_cooperate and self._cooperate(
            r.now_node, task, flow_params
        ):
            return r.instance

        # 10. 路由计算
        # 参见: 02-gateway-routing.md
        path_way_data = PathWayData(
            ins_id=task.instance_id, skip_type=flow_params.skip_type
        )
        next_node = self.node_service.get_next_node(
            r.now_node, flow_params.node_code,
            flow_params.skip_type, path_way_data, flow_combine
        )
        next_nodes = self.node_service.get_next_by_check_gateway(
            flow_params.variable, next_node, path_way_data, flow_combine
        )

        # 11. 并行汇聚检查
        # 参见: 02-gateway-routing.md §4
        self._filter_can_new_task(path_way_data, r.instance, next_nodes)
        path_way_data.target_nodes.extend(next_nodes)

        # 12. 更新流程图元数据
        # 参见: 06-chart-metadata.md
        r.instance.def_json = self.chart_service.skip_metadata(path_way_data)

        # 13. 构建新待办任务
        add_tasks = [
            self._add_task(node, r.instance, r.definition, flow_params)
            for node in next_nodes
        ]

        # 14. 办理人变量替换
        # 参见: 07-history-variables.md §6
        self._eval_variable(add_tasks, flow_params)

        # 15. 执行分派监听器（略）

        # 16. 更新流程信息
        self._update_flow_info(task, r.instance, add_tasks, flow_params, next_nodes)

        # 17. 一票否决
        if next_nodes and SkipType.is_reject(flow_params.skip_type):
            self._one_vote_veto(task, next_nodes[0].node_code, flow_combine)

        # 18. 处理未完成任务
        self._hand_undone_task(r.instance)

        # 19. 执行完成和创建监听器（略）

        return r.instance

    # ------ 前置校验 ------

    def _get_and_check(self, task) -> _R:
        """
        前置校验：校验任务、实例、定义的有效性
        参见: 03-task-skip-flow.md §2
        """
        assert task is not None, "待办任务不存在"
        instance = self.ins_service.get_by_id(task.instance_id)
        assert instance is not None, "流程实例不存在"
        definition = self.def_service.get_by_id(instance.definition_id)
        assert self._judge_activity_status(definition, instance), "流程未激活"
        assert not NodeType.is_end(instance.node_type), "流程已结束"
        now_node = self.node_service.get_by_def_id_and_node_code(
            task.definition_id, task.node_code
        )
        assert now_node is not None, "当前节点丢失"
        return _R(instance, definition, now_node, task)

    def _judge_activity_status(self, definition, instance) -> bool:
        return (
            ActivityStatus.is_activity(definition.activity_status)
            and ActivityStatus.is_activity(instance.activity_status)
        )

    # ------ 权限校验 ------

    def _check_auth(self, task, flow_params: FlowParams) -> None:
        """
        权限校验
        参见: 03-task-skip-flow.md §3
        """
        if flow_params.ignore:
            return
        permissions = [u.processed_by for u in task.user_list]
        if permissions and (
            not flow_params.permission_flag
            or not set(flow_params.permission_flag) & set(permissions)
        ):
            raise Exception("当前用户无权限办理")

    # ------ 委派处理 ------

    def _handle_depute(self, task, flow_params: FlowParams) -> bool:
        """
        委派处理：受托人办理后回到委托人
        参见: 04-delegation-transfer.md §3.2
        """
        entrusted_users = [
            u for u in task.user_list
            if u.type == UserType.DEPUTE
            and u.processed_by == flow_params.handler
        ]
        if not entrusted_users:
            return False

        entrusted_user = entrusted_users[0]

        # 创建委派处理历史
        his_task = self.his_task_service.set_depute_his_task(
            task, flow_params, entrusted_user
        )
        self.his_task_service.save(his_task)
        self.user_service.remove_by_id(entrusted_user.id)

        # 检查委托人是否还在待办列表
        depute_user = self.user_service.get_one_by(
            associated=task.id,
            processed_by=entrusted_user.create_by,
            type=UserType.APPROVAL
        )
        if depute_user is None:
            # 委托人不在列表，重新添加
            new_user = self.user_service.structure_user(
                associated=entrusted_user.associated,
                permission=entrusted_user.create_by,
                user_type=UserType.APPROVAL,
                handler=entrusted_user.processed_by
            )
            self.user_service.save(new_user)

        return True

    # ------ 协作审批 ------

    def _cooperate(self, now_node, task, flow_params: FlowParams) -> bool:
        """
        会签/票签/或签 协作逻辑
        参见: 01-cooperation-algorithm.md §2

        返回:
            True  - 协作未结束，当前用户已投票但不跳转
            False - 协作结束或不需要协作，继续正常跳转
        """
        node_ratio: Optional[Decimal] = now_node.node_ratio

        # 1. 或签直接返回
        if CooperateType.is_or_sign(node_ratio):
            return False

        # 2. 获取办理人列表 (APPROVAL + TRANSFER + DEPUTE)
        todo_list = self.user_service.list_by_associated_and_types(
            task.id, UserType.APPROVAL, UserType.TRANSFER, UserType.DEPUTE
        )

        # 3. 校验当前处理人权限
        assert flow_params.handler, "会签票签处理人不能为空"
        todo_user = next(
            (u for u in todo_list if u.processed_by == flow_params.handler),
            None
        )
        assert todo_user is not None, "当前处理人无权限"

        # 4. 最后一人直接决定走向
        if len(todo_list) == 1:
            return False

        # 5. 除当前人外的其余办理人
        rest_list = [
            u for u in todo_list if u.processed_by != flow_params.handler
        ]

        # 6. 会签 + 退回 → 直接终结
        if (CooperateType.is_countersign(node_ratio)
                and SkipType.is_reject(flow_params.skip_type)):
            self.user_service.remove_by_ids([u.id for u in rest_list])
            return False

        # 7. 查询已办历史
        coop_type = (
            CooperateType.COUNTERSIGN
            if CooperateType.is_countersign(node_ratio)
            else CooperateType.VOTE
        )
        done_list = self.his_task_service.list_by_task_id_and_cooperate_types(
            task.id, coop_type
        ) or []

        # 8. 计算通过率和驳回率
        all_count = Decimal(len(todo_list)) + Decimal(len(done_list))
        done_pass_list = [h for h in done_list if h.skip_type == SkipType.PASS]
        done_reject_list = [h for h in done_list if h.skip_type == SkipType.REJECT]
        is_pass = SkipType.is_pass(flow_params.skip_type)

        ONE_HUNDRED = Decimal("100")

        # 通过率 = (当前是否通过?1:0 + 已通过数) / 总人数 * 100
        pass_ratio = (
            (Decimal("1") if is_pass else Decimal("0"))
            + Decimal(len(done_pass_list))
        ).quantize(Decimal("1")) / all_count
        pass_ratio = (pass_ratio * ONE_HUNDRED).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )

        # 驳回率 = (当前是否退回?1:0 + 已退回数) / 总人数 * 100
        reject_ratio = (
            (Decimal("0") if is_pass else Decimal("1"))
            + Decimal(len(done_reject_list))
        ).quantize(Decimal("1")) / all_count
        reject_ratio = (reject_ratio * ONE_HUNDRED).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )

        # 9. 驳回阈值判定: reject_ratio > (100 - nodeRatio)
        if not is_pass and reject_ratio > (ONE_HUNDRED - node_ratio):
            self.user_service.remove_by_ids([u.id for u in rest_list])
            return False

        # 10. 通过阈值判定: pass_ratio >= nodeRatio
        if pass_ratio >= node_ratio:
            self.user_service.remove_by_ids([u.id for u in rest_list])
            return False

        # 11. 未达阈值，记录投票历史
        his_task = self.his_task_service.set_sign_his_task(
            task, flow_params, node_ratio, is_pass
        )
        self.his_task_service.save(his_task)
        self.user_service.remove_by_id(todo_user.id)
        return True

    # ------ 并行网关汇聚 ------

    def _filter_can_new_task(self, path_way_data: PathWayData,
                             instance, next_nodes: list) -> None:
        """
        并行网关汇聚检查
        参见: 02-gateway-routing.md §4
        """
        if SkipType.is_reject(path_way_data.skip_type):
            return

        skip_last_map = group_by(
            path_way_data.path_way_skips,
            key=lambda s: s.next_node_code
        )
        def_json = json.loads(instance.def_json)
        node_json_map = {n["nodeCode"]: n for n in def_json["nodeList"]}

        all_skip_jsons = [
            s for n in def_json["nodeList"]
            for s in n.get("skipList", [])
        ]
        skip_json_last_map = group_by(
            all_skip_jsons, key=lambda s: s["nextNodeCode"]
        )

        to_remove = []
        for target_node in next_nodes:
            skips = skip_last_map.get(target_node.node_code, [])
            if not skips:
                continue
            if not NodeType.is_gateway_parallel(skips[0].now_node_type):
                continue

            last_gw = node_json_map.get(skips[0].now_node_code)
            if last_gw is None:
                continue

            non_gw_nodes = self._no_gateway_parallel(
                last_gw["nodeCode"], node_json_map, skip_json_last_map
            )
            done_count = sum(1 for n in non_gw_nodes if n.get("status") == 2)
            if done_count != len(non_gw_nodes) - 1:
                to_remove.append(target_node)

        for node in to_remove:
            next_nodes.remove(node)

    def _no_gateway_parallel(self, node_code: str, node_map: dict,
                              skip_last_map: dict) -> list:
        """递归获取并行网关下所有非网关前置节点"""
        result = []
        skip_jsons = skip_last_map.get(node_code, [])
        for sj in skip_jsons:
            prev_node = node_map.get(sj["nowNodeCode"])
            if not NodeType.is_gateway_parallel(prev_node.get("nodeType", 0)):
                result.append(prev_node)
            else:
                result.extend(self._no_gateway_parallel(
                    prev_node["nodeCode"], node_map, skip_last_map
                ))
        return result

    # ------ 构建新待办任务 ------

    def _add_task(self, node, instance, definition, flow_params: FlowParams):
        """
        构建新待办任务
        参见: 03-task-skip-flow.md §4
        """
        task = type('Task', (), {})()
        task.id = self._generate_id()
        task.definition_id = instance.definition_id
        task.instance_id = instance.id
        task.node_code = node.node_code
        task.node_name = node.node_name
        task.node_type = node.node_type
        task.create_time = datetime.now()

        task.flow_status = flow_params.flow_status or self._set_flow_status(
            node.node_type, flow_params.skip_type
        )

        # 权限列表（按 @@ 分割）
        task.permission_list = (
            node.permission_flag.split("@@") if node.permission_flag else []
        )

        # 表单：节点级优先，否则用定义级
        if getattr(node, 'form_custom', None) and getattr(node, 'form_path', None):
            task.form_custom = node.form_custom
            task.form_path = node.form_path
        else:
            task.form_custom = definition.form_custom
            task.form_path = definition.form_path

        return task

    def _set_flow_status(self, node_type: int, skip_type: str) -> str:
        """根据节点类型和跳转类型确定流程状态"""
        if NodeType.is_start(node_type):
            return FlowStatus.TOBESUBMIT
        elif NodeType.is_end(node_type):
            return FlowStatus.FINISHED
        elif SkipType.is_reject(skip_type):
            return FlowStatus.REJECT
        else:
            return FlowStatus.APPROVAL

    # ------ 一票否决 ------

    def _one_vote_veto(self, task, next_node_code: str, flow_combine) -> None:
        """
        一票否决：退回时清除目标节点后续的未完成任务
        参见: 03-task-skip-flow.md §5
        """
        tasks = self._list_by_instance_id(task.instance_id)
        suffix_nodes = self.node_service.suffix_node_list(
            next_node_code, flow_combine
        )
        suffix_codes = {n.node_code for n in suffix_nodes}
        undone_tasks = [t for t in tasks if t.node_code in suffix_codes]
        if undone_tasks:
            self._remove_and_user(undone_tasks)

    # ------ 实例完成信息 ------

    def set_ins_finish_info(self, instance, add_tasks: list,
                            flow_params: FlowParams) -> None:
        """
        更新流程实例的节点信息和状态
        参见: 03-task-skip-flow.md §6
        """
        instance.update_time = datetime.now()
        self._merge_variable(instance, flow_params.variable)

        if add_tasks:
            finally_task = None
            remaining = []
            for t in add_tasks:
                if NodeType.is_end(t.node_type):
                    finally_task = t
                else:
                    remaining.append(t)

            if finally_task:
                add_tasks.clear()
                add_tasks.extend(remaining)
            else:
                finally_task = self._get_next_task(add_tasks)

            instance.node_type = finally_task.node_type
            instance.node_code = finally_task.node_code
            instance.node_name = finally_task.node_name
            instance.flow_status = finally_task.flow_status

    def _get_next_task(self, tasks: list):
        """选择代表任务: END > 唯一 > ID最大"""
        if len(tasks) == 1:
            return tasks[0]
        for t in tasks:
            if NodeType.is_end(t.node_type):
                return t
        return max(tasks, key=lambda t: t.id)

    def _merge_variable(self, instance, variable: dict) -> None:
        """合并流程变量到实例"""
        if variable:
            existing = json.loads(instance.variable) if instance.variable else {}
            existing.update(variable)
            instance.variable = json.dumps(existing)

    # ------ 处理未完成任务 ------

    def _hand_undone_task(self, instance) -> None:
        """
        流程到达END后清除残留待办
        参见: 03-task-skip-flow.md §7
        """
        if NodeType.is_end(instance.node_type):
            task_list = self._list_by_instance_id(instance.id)
            if task_list:
                self._remove_and_user(task_list)

    # ------ 更新流程信息（持久化） ------

    def _update_flow_info(self, task, instance, add_tasks: list,
                          flow_params: FlowParams, next_nodes: list) -> None:
        """
        持久化所有变更
        参见: 03-task-skip-flow.md §8
        """
        # 保存历史
        his_task = self.his_task_service.set_skip_ins_his(
            task, next_nodes, flow_params
        )
        self.his_task_service.save(his_task)

        # 删除当前待办
        self._remove_and_user([task])

        # 为新任务设置处理人
        users = self.user_service.task_add_users(add_tasks)

        # 设置实例完成信息
        self.set_ins_finish_info(instance, add_tasks, flow_params)

        # 保存新待办
        if add_tasks:
            self._save_batch(add_tasks)

        self.ins_service.update_by_id(instance)
        self.user_service.save_batch(users)

    def _remove_and_user(self, task_list: list) -> None:
        """删除任务及关联用户"""
        task_ids = [t.id for t in task_list]
        self._remove_by_ids(task_ids)
        self.user_service.delete_by_task_ids(task_ids)

    # === 占位方法（需要由具体ORM实现） ===

    def _get_by_id(self, task_id: int): ...
    def _list_by_instance_id(self, instance_id: int) -> list: ...
    def _save_batch(self, tasks: list): ...
    def _remove_by_ids(self, ids: list): ...
    def _generate_id(self) -> int: ...
    def _eval_variable(self, add_tasks: list, flow_params: FlowParams): ...


# ============================================================================
# 第五部分: NodeService — 网关路由
# 参见: 02-gateway-routing.md
# ============================================================================


class NodeService:
    """流程节点服务"""

    def get_next_node(self, now_node, any_node_code: Optional[str],
                      skip_type: str, path_way_data: Optional[PathWayData],
                      flow_combine: FlowCombine):
        """
        获取下一个节点（未展开网关）
        参见: 02-gateway-routing.md §2
        """
        assert now_node is not None, "当前节点不能为空"
        assert skip_type, "跳转类型不能为空"

        if path_way_data:
            path_way_data.path_way_nodes.append(now_node)

        next_node = None

        # 指定跳转
        if any_node_code:
            next_node = next(
                (n for n in flow_combine.all_nodes
                 if n.node_code == any_node_code), None
            )
        elif (getattr(now_node, 'any_node_skip', None)
              and SkipType.is_reject(skip_type)):
            next_node = next(
                (n for n in flow_combine.all_nodes
                 if n.node_code == now_node.any_node_skip), None
            )

        if next_node:
            assert not NodeType.is_gateway(next_node.node_type), \
                "指定跳转目标不能是网关节点"
            return next_node

        # 通过跳转线查找
        skips = [
            s for s in flow_combine.all_skips
            if s.now_node_code == now_node.node_code
        ]
        assert skips, "未找到目标节点"
        next_skip = self._get_skip_by_check(skips, skip_type)

        next_node = next(
            (n for n in flow_combine.all_nodes
             if n.node_code == next_skip.next_node_code), None
        )
        assert next_node is not None, "目标节点不存在"
        assert not NodeType.is_start(next_node.node_type), "不允许退回到开始节点"

        if path_way_data:
            path_way_data.path_way_nodes.append(next_node)
            path_way_data.path_way_skips.append(next_skip)

        return next_node

    def get_next_by_check_gateway(self, variable: dict, next_node,
                                   path_way_data: Optional[PathWayData],
                                   flow_combine: FlowCombine) -> list:
        """
        网关递归展开
        参见: 02-gateway-routing.md §3
        """
        if NodeType.is_gateway(next_node.node_type):
            skips_gw = [
                s for s in flow_combine.all_skips
                if s.now_node_code == next_node.node_code
            ]
            if not skips_gw:
                return []

            # 互斥网关: 条件判断选一条
            if (not NodeType.is_start(next_node.node_type)
                    and NodeType.is_gateway_serial(next_node.node_type)):
                skip_one = None
                for skip in skips_gw:
                    if skip.skip_condition:
                        if self._eval_condition(skip.skip_condition, variable):
                            skip_one = skip
                            break
                    else:
                        skip_one = skip  # 默认出线
                skips_gw = [skip_one] if skip_one else None

            assert skips_gw, "未找到满足条件的跳转节点"

            next_codes = [s.next_node_code for s in skips_gw]
            next_nodes = [
                n for n in flow_combine.all_nodes if n.node_code in next_codes
            ]
            assert next_nodes, "目标节点数据不存在"

            if path_way_data:
                path_way_data.path_way_nodes.extend(next_nodes)
                path_way_data.path_way_skips.extend(skips_gw)

            # 递归展开嵌套网关
            result = []
            for node in next_nodes:
                expanded = self.get_next_by_check_gateway(
                    variable, node, path_way_data, flow_combine
                )
                result.extend(expanded)
            return result
        else:
            # 非网关节点: 最终目标
            if path_way_data and next_node in path_way_data.path_way_nodes:
                path_way_data.path_way_nodes.remove(next_node)
            assert not NodeType.is_start(next_node.node_type), "不允许跳转到开始节点"
            return [next_node]

    def suffix_node_list(self, now_node_code: str,
                         flow_combine: FlowCombine) -> list:
        """
        获取后置节点列表（排除网关，防环）
        参见: 02-gateway-routing.md §5
        """
        return self._prefix_or_suffix_nodes(now_node_code, "suffix", flow_combine)

    def _prefix_or_suffix_nodes(self, now_node_code: str, direction: str,
                                 flow_combine: FlowCombine) -> list:
        node_map = {n.node_code: n for n in flow_combine.all_nodes}
        pass_skips = [
            s for s in flow_combine.all_skips if SkipType.is_pass(s.skip_type)
        ]

        if direction == "previous":
            skip_map = group_by(pass_skips, key=lambda s: s.next_node_code)
            get_target = lambda s: s.now_node_code
        else:
            skip_map = group_by(pass_skips, key=lambda s: s.now_node_code)
            get_target = lambda s: s.next_node_code

        visited = set()
        codes = []
        self._recursive_find(skip_map, now_node_code, get_target, visited, codes)

        result = [
            node_map[c] for c in codes
            if not NodeType.is_gateway(node_map[c].node_type)
        ]

        # 去重（保留最后出现的）
        result.reverse()
        seen = set()
        deduped = []
        for n in result:
            if n.node_code not in seen:
                seen.add(n.node_code)
                deduped.append(n)
        deduped.reverse()
        return deduped

    def _recursive_find(self, skip_map, node_code, get_target, visited, result):
        if node_code in visited:
            return
        visited.add(node_code)
        for skip in skip_map.get(node_code, []):
            target = get_target(skip)
            if target not in result:
                result.append(target)
            self._recursive_find(skip_map, target, get_target, visited, result)

    def _get_skip_by_check(self, skips: list, skip_type: str):
        filtered = [
            s for s in skips
            if not s.skip_type or s.skip_type == skip_type
        ]
        assert filtered, "未找到匹配的跳转类型"
        return filtered[0]

    def _eval_condition(self, expression: str, variable: dict) -> bool:
        """条件表达式求值（需实现具体策略）"""
        ...


# ============================================================================
# 第六部分: ChartService — 流程图元数据
# 参见: 06-chart-metadata.md
# ============================================================================


class ChartService:
    """流程图渲染服务"""

    def skip_metadata(self, path_way_data: PathWayData) -> str:
        """
        跳转时更新流程图元数据
        参见: 06-chart-metadata.md §4
        """
        instance = self.ins_service.get_by_id(path_way_data.ins_id)
        def_json = json.loads(instance.def_json)

        node_list = def_json["nodeList"]
        all_skips = [s for n in node_list for s in n.get("skipList", [])]
        node_map = {n["nodeCode"]: n for n in node_list}
        skip_map = {self._get_skip_key(s): s for s in all_skips}

        # 更新途经节点
        for node in path_way_data.path_way_nodes:
            nj = node_map.get(node.node_code)
            if nj:
                if SkipType.is_pass(path_way_data.skip_type):
                    nj["status"] = ChartStatus.DONE
                elif SkipType.is_reject(path_way_data.skip_type):
                    nj["status"] = ChartStatus.NOT_DONE

        # 更新途经跳转线
        for skip in path_way_data.path_way_skips:
            sj = skip_map.get(self._get_skip_key_from_entity(skip))
            if sj:
                if SkipType.is_pass(path_way_data.skip_type):
                    sj["status"] = ChartStatus.DONE
                elif SkipType.is_reject(path_way_data.skip_type):
                    sj["status"] = ChartStatus.NOT_DONE

        # 更新目标节点
        for node in path_way_data.target_nodes:
            nj = node_map.get(node.node_code)
            if nj:
                if NodeType.is_end(node.node_type):
                    nj["status"] = ChartStatus.DONE
                else:
                    nj["status"] = ChartStatus.TO_DO

        # 退回级联重置
        if SkipType.is_reject(path_way_data.skip_type):
            skip_next_map = group_by_filter(
                lambda s: not SkipType.is_reject(s.get("skipType", "")),
                all_skips,
                key=lambda s: s["nowNodeCode"]
            )
            for node in path_way_data.target_nodes:
                self._reject_reset(node.node_code, skip_next_map, node_map)

        # 流程结束: TO_DO → NOT_DONE
        for node in path_way_data.target_nodes:
            if NodeType.is_end(node.node_type):
                for nj in node_list:
                    if ChartStatus.is_to_do(nj.get("status", 0)):
                        nj["status"] = ChartStatus.NOT_DONE

        return json.dumps(def_json)

    def _reject_reset(self, node_code: str, skip_next_map: dict,
                       node_map: dict) -> None:
        """
        退回级联重置
        参见: 06-chart-metadata.md §5
        """
        for skip in skip_next_map.get(node_code, []):
            if skip and not ChartStatus.is_not_done(skip.get("status", 0)):
                skip["status"] = ChartStatus.NOT_DONE
                next_node = node_map.get(skip.get("nextNodeCode"))
                if next_node and not ChartStatus.is_not_done(
                    next_node.get("status", 0)
                ):
                    next_node["status"] = ChartStatus.NOT_DONE
                    self._reject_reset(
                        next_node["nodeCode"], skip_next_map, node_map
                    )

    def _get_skip_key(self, skip: dict) -> str:
        return ":".join([
            skip.get("nowNodeCode", ""),
            skip.get("skipType", ""),
            skip.get("skipCondition", ""),
            skip.get("nextNodeCode", "")
        ])

    def _get_skip_key_from_entity(self, skip) -> str:
        return ":".join([
            getattr(skip, "now_node_code", "") or "",
            getattr(skip, "skip_type", "") or "",
            getattr(skip, "skip_condition", "") or "",
            getattr(skip, "next_node_code", "") or ""
        ])


# ============================================================================
# 第七部分: InsService — 流程实例
# 参见: 03-task-skip-flow.md §9
# ============================================================================


class InsService:
    """流程实例服务"""

    def start(self, business_id: str, flow_params: FlowParams):
        """
        启动流程实例
        参见: 03-task-skip-flow.md §9
        """
        assert flow_params.flow_code, "流程编码不能为空"
        assert business_id, "业务ID不能为空"

        # 1. 获取已发布的定义
        definition = self.def_service.get_publish_by_flow_code(flow_params.flow_code)
        assert definition is not None, "未找到已发布的流程定义"
        flow_combine = self.def_service.get_flow_combine(definition)

        # 2. 获取开始节点
        start_node = next(
            (n for n in flow_combine.all_nodes
             if NodeType.is_start(n.node_type)), None
        )
        assert start_node is not None, "缺少开始节点"
        assert definition.activity_status != ActivityStatus.SUSPENDED, \
            "流程定义未激活"

        flow_params.skip_type = SkipType.PASS

        # 3. 路由计算
        path_way_data = PathWayData(
            def_id=start_node.definition_id,
            skip_type=flow_params.skip_type
        )
        next_nodes = self.node_service.get_next_node_list(
            start_node, None, flow_params.skip_type,
            flow_params.variable, path_way_data, flow_combine
        )

        # 4. 创建实例（略，参见源码）
        # 5. 创建历史任务
        # 6. 创建待办任务
        # 7. 办理人变量替换
        # 8. 设置流程图元数据
        # 9. 保存
        # ... (完整实现见 03-task-skip-flow.md §9)


# ============================================================================
# 第八部分: DefService — 流程定义管理
# 参见: 05-definition-management.md
# ============================================================================


class DefService:
    """流程定义服务"""

    def save_def(self, def_json, only_node_skip: bool = False) -> None:
        """
        保存流程定义
        参见: 05-definition-management.md §2
        """
        if def_json is None:
            return

        flow_combine = self._copy_combine(def_json)
        definition = flow_combine.definition
        definition_id = definition.id

        if definition_id is None:
            definition.version = self._get_new_version(definition)
            definition.id = self._generate_id()

        self._check_flow_legal(flow_combine)

        if definition_id is None:
            self._save(definition)
        else:
            if not only_node_skip:
                self._update_by_id(definition)
            self.node_service.remove_by_definition_id(definition_id)
            self.skip_service.remove_by_definition_id(definition_id)

        self.node_service.save_batch(flow_combine.all_nodes)
        self.skip_service.save_batch(flow_combine.all_skips)

    def _check_flow_legal(self, flow_combine: FlowCombine) -> None:
        """
        流程合法性校验
        参见: 05-definition-management.md §3
        """
        definition = flow_combine.definition
        flow_name = definition.flow_name

        assert definition.flow_code, f"【{flow_name}】流程flowCode为空!"

        all_nodes = flow_combine.all_nodes
        all_skips = flow_combine.all_skips

        skip_map = group_by(all_skips, key=lambda s: s.now_node_code)
        for node in all_nodes:
            node.skip_list = skip_map.pop(node.node_code, [])
        assert not skip_map, f"[{flow_name}]存在无用的跳转线"

        node_code_set = set()
        start_num = 0
        for node in all_nodes:
            self._init_node_and_condition(node, definition.id, definition.version)
            if NodeType.is_start(node.node_type):
                start_num += 1
                assert start_num <= 1, f"[{flow_name}]存在多个开始节点"
            assert node.node_code not in node_code_set, \
                f"【{flow_name}】存在重复的节点编码"
            node_code_set.add(node.node_code)

        assert start_num > 0, f"[{flow_name}]缺少开始节点"
        self._check_skip_node(all_skips)
        self._validate_dest_node_exists(all_skips, node_code_set)

    def _get_new_version(self, definition) -> str:
        """
        版本号生成
        参见: 05-definition-management.md §6
        """
        definitions = self._query_by_code_list([definition.flow_code])
        highest = 0
        latest_non_pos = None
        latest_ts = float('-inf')

        for d in definitions:
            if d.flow_code == definition.flow_code:
                try:
                    v = int(d.version)
                    highest = max(highest, v)
                except ValueError:
                    ts = d.create_time.timestamp()
                    if ts > latest_ts:
                        latest_ts = ts
                        latest_non_pos = d.version

        if highest > 0:
            return str(highest + 1)
        elif latest_non_pos:
            return f"{latest_non_pos}_1"
        return "1"

    # 占位方法
    def _init_node_and_condition(self, node, def_id, version): ...
    def _check_skip_node(self, all_skips): ...
    def _validate_dest_node_exists(self, all_skips, node_code_set): ...
    def _save(self, definition): ...
    def _update_by_id(self, definition): ...
    def _generate_id(self) -> int: ...
    def _query_by_code_list(self, codes) -> list: ...
    def _copy_combine(self, def_json) -> FlowCombine: ...


# ============================================================================
# 第九部分: UserService — 用户权限管理
# 参见: 04-delegation-transfer.md §7
# ============================================================================


class UserService:
    """流程用户服务"""

    def task_add_users(self, add_tasks: list) -> list:
        """
        为新待办任务批量创建用户记录
        """
        all_users = []
        for task in add_tasks:
            users = self.task_add_user(task)
            all_users.extend(users)
        return all_users

    def task_add_user(self, task) -> list:
        """
        为单个任务创建用户记录。
        将 task.permission_list 中的每个权限标识转为一条 User 记录。
        """
        users = [
            self.structure_user(
                associated=task.id,
                permission=perm,
                user_type=UserType.APPROVAL
            )
            for perm in task.permission_list
        ]
        task.user_list = users
        return users

    def structure_user(self, associated: int, permission: str,
                       user_type: str, handler: str = None):
        """构建 User 对象"""
        user = type('User', (), {})()
        user.id = self._generate_id()
        user.type = user_type
        user.processed_by = permission
        user.associated = associated
        user.create_by = handler
        return user

    def _generate_id(self) -> int: ...


# ============================================================================
# 第十部分: HisTaskService — 历史任务
# 参见: 07-history-variables.md
# ============================================================================


class HisTaskService:
    """历史任务服务"""

    def set_skip_ins_his(self, task, next_nodes: list,
                         flow_params: FlowParams):
        """
        创建跳转历史记录
        参见: 07-history-variables.md §2
        """
        flow_status = self._get_flow_status(flow_params)
        his_task = type('HisTask', (), {})()
        his_task.id = self._generate_id()
        his_task.task_id = task.id
        his_task.instance_id = task.instance_id
        his_task.definition_id = task.definition_id
        his_task.node_code = task.node_code
        his_task.node_name = task.node_name
        his_task.node_type = task.node_type
        his_task.target_node_code = ",".join(n.node_code for n in next_nodes)
        his_task.target_node_name = ",".join(n.node_name for n in next_nodes)
        his_task.approver = flow_params.handler
        his_task.skip_type = flow_params.skip_type
        his_task.cooperate_type = flow_params.cooperate_type or CooperateType.APPROVAL
        his_task.message = flow_params.message
        his_task.variable = flow_params.variable_str
        his_task.ext = flow_params.his_task_ext
        his_task.flow_status = (
            flow_status if flow_status
            else FlowStatus.REJECT if SkipType.is_reject(flow_params.skip_type)
            else FlowStatus.PASS
        )
        his_task.form_custom = task.form_custom
        his_task.form_path = task.form_path
        his_task.create_time = task.create_time
        return his_task

    def set_cooperate_his(self, task, node, flow_params: FlowParams,
                          collaborators: list[str]):
        """
        创建协作操作历史记录
        参见: 07-history-variables.md §3
        """
        flow_status = self._get_flow_status(flow_params)
        his_task = type('HisTask', (), {})()
        his_task.id = self._generate_id()
        his_task.task_id = task.id
        his_task.instance_id = task.instance_id
        his_task.definition_id = task.definition_id
        his_task.node_code = task.node_code
        his_task.node_name = task.node_name
        his_task.node_type = task.node_type
        his_task.cooperate_type = flow_params.cooperate_type or CooperateType.APPROVAL
        his_task.collaborator = ",".join(collaborators)
        his_task.target_node_code = node.node_code
        his_task.target_node_name = node.node_name
        his_task.approver = flow_params.handler
        his_task.skip_type = flow_params.skip_type
        his_task.flow_status = flow_status if flow_status else FlowStatus.APPROVAL
        his_task.form_custom = task.form_custom
        his_task.form_path = task.form_path
        his_task.message = flow_params.message
        his_task.variable = flow_params.variable_str
        his_task.ext = flow_params.his_task_ext
        his_task.create_time = task.create_time
        return his_task

    def set_depute_his_task(self, task, flow_params: FlowParams, entrusted_user):
        """
        创建委派办理历史记录
        参见: 07-history-variables.md §4
        """
        flow_status = self._get_flow_status(flow_params)
        his_task = type('HisTask', (), {})()
        his_task.id = self._generate_id()
        his_task.task_id = task.id
        his_task.instance_id = task.instance_id
        his_task.definition_id = task.definition_id
        his_task.node_code = task.node_code
        his_task.node_name = task.node_name
        his_task.node_type = task.node_type
        his_task.cooperate_type = CooperateType.DEPUTE
        his_task.collaborator = entrusted_user.create_by
        his_task.target_node_code = task.node_code  # 不跳转
        his_task.target_node_name = task.node_name
        his_task.approver = flow_params.handler
        his_task.skip_type = flow_params.skip_type
        his_task.flow_status = (
            flow_status if flow_status
            else FlowStatus.REJECT if SkipType.is_reject(flow_params.skip_type)
            else FlowStatus.PASS
        )
        his_task.form_custom = task.form_custom
        his_task.form_path = task.form_path
        his_task.message = flow_params.message
        his_task.variable = flow_params.variable_str
        his_task.ext = flow_params.his_task_ext
        his_task.create_time = task.create_time
        return his_task

    def set_sign_his_task(self, task, flow_params: FlowParams,
                          node_ratio: Decimal, is_pass: bool):
        """
        创建会签/票签投票历史记录
        参见: 07-history-variables.md §5
        """
        flow_status = self._get_flow_status(flow_params)
        his_task = type('HisTask', (), {})()
        his_task.id = self._generate_id()
        his_task.task_id = task.id
        his_task.instance_id = task.instance_id
        his_task.definition_id = task.definition_id
        his_task.node_code = task.node_code
        his_task.node_name = task.node_name
        his_task.node_type = task.node_type
        his_task.cooperate_type = (
            CooperateType.COUNTERSIGN
            if CooperateType.is_countersign(node_ratio)
            else CooperateType.VOTE
        )
        his_task.approver = flow_params.handler
        his_task.message = flow_params.message
        his_task.skip_type = SkipType.PASS if is_pass else SkipType.REJECT
        his_task.flow_status = (
            flow_status if flow_status
            else FlowStatus.PASS if is_pass
            else FlowStatus.REJECT
        )
        his_task.form_custom = task.form_custom
        his_task.form_path = task.form_path
        his_task.variable = flow_params.variable_str
        his_task.ext = flow_params.his_task_ext
        his_task.create_time = task.create_time
        # 注意: 投票历史没有 target_node_code
        return his_task

    def _get_flow_status(self, flow_params: FlowParams) -> Optional[str]:
        """优先 hisStatus，其次 flowStatus"""
        return flow_params.his_status or flow_params.flow_status

    def _generate_id(self) -> int: ...
