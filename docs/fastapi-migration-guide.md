# Warm-Flow Python 迁移文档

## FastAPI + SQLAlchemy + PostgreSQL 完整复刻方案

---

## 一、项目概述

### 1.1 原始项目分析

Warm-Flow 是一个基于 Java 的轻量级工作流引擎，核心特性：

- **8张数据表**：flow_definition, flow_node, flow_skip, flow_instance, flow_task, flow_his_task, flow_user, flow_form
- **9个核心服务**：DefService, NodeService, SkipService, InsService, TaskService, HisTaskService, UserService, FormService, ChartService
- **两种设计器模型**：CLASSICS（经典模型）和 MIMIC（仿钉钉模型）
- **多种审批协作**：或签、会签、票签、转办、委派、加签、减签
- **条件网关**：互斥网关（XOR）和并行网关（AND）
- **事件监听器**：start、assignment、finish、create、formLoad
- **多租户支持**：通过 tenant_id 实现租户数据隔离

### 1.2 迁移目标技术栈

| 层次 | 原始技术 | 目标技术 |
|------|---------|---------|
| Web框架 | Spring Boot | **FastAPI** |
| ORM | MyBatis / MyBatis-Plus | **SQLAlchemy 2.0** (async) |
| 数据库 | MySQL/PostgreSQL/Oracle/SQLServer | **PostgreSQL** (仅保留) |
| ID生成 | 雪花算法 | **Python snowflake** |
| JSON序列化 | Jackson/FastJSON/Gson | **Pydantic v2** |
| 依赖注入 | Spring IoC | **FastAPI Depends** |
| 条件表达式 | SpEL / 内置 | **Python eval 安全沙箱** |
| 异步支持 | 无 | **asyncio + asyncpg** |

### 1.3 设计器模型：仅保留 MIMIC（仿钉钉/飞书风格）

原始项目包含两种设计器模型：

- **CLASSICS**：经典 BPMN 流程图风格 → **删除**
- **MIMIC**：仿钉钉模型，类飞书审批流程 → **保留并重命名为 FEISHU**

> 注意：原项目中并无独立的"飞书"类型，MIMIC 模型即是仿钉钉/飞书风格的审批流设计器。迁移时将其重命名为 FEISHU，移除 CLASSICS 相关代码。

---

## 二、项目结构设计

### 2.1 Python 项目目录结构

```
warm-flow-python/
├── alembic/                      # 数据库迁移
│   ├── versions/
│   └── env.py
├── alembic.ini
├── app/
│   ├── __init__.py
│   ├── main.py                   # FastAPI 应用入口
│   ├── config.py                 # 配置管理
│   ├── database.py               # 数据库连接 & Session
│   │
│   ├── models/                   # SQLAlchemy ORM 模型
│   │   ├── __init__.py
│   │   ├── base.py              # 基础模型 (RootEntity 对应)
│   │   ├── definition.py        # flow_definition
│   │   ├── node.py              # flow_node
│   │   ├── skip.py              # flow_skip
│   │   ├── instance.py          # flow_instance
│   │   ├── task.py              # flow_task
│   │   ├── his_task.py          # flow_his_task
│   │   ├── user.py              # flow_user
│   │   └── form.py              # flow_form
│   │
│   ├── schemas/                  # Pydantic 模型 (DTO/VO)
│   │   ├── __init__.py
│   │   ├── common.py            # ApiResult, FlowPage 等通用结构
│   │   ├── definition.py        # DefJson, FlowCombine
│   │   ├── node.py              # NodeJson
│   │   ├── skip.py              # SkipJson
│   │   ├── instance.py          # Instance 相关
│   │   ├── task.py              # Task 相关
│   │   ├── his_task.py          # HisTask 相关
│   │   ├── flow_params.py       # FlowParams
│   │   ├── form.py              # FlowDto, Form 相关
│   │   ├── handler.py           # HandlerQuery, HandlerSelectVo 等
│   │   └── chart.py             # DefChart, PathWayData
│   │
│   ├── enums/                    # 枚举定义
│   │   ├── __init__.py
│   │   ├── node_type.py         # NodeType
│   │   ├── flow_status.py       # FlowStatus
│   │   ├── skip_type.py         # SkipType
│   │   ├── user_type.py         # UserType
│   │   ├── cooperate_type.py    # CooperateType
│   │   ├── activity_status.py   # ActivityStatus
│   │   └── publish_status.py    # PublishStatus
│   │
│   ├── services/                 # 业务逻辑层
│   │   ├── __init__.py
│   │   ├── base.py              # IWarmService 基础服务
│   │   ├── def_service.py       # DefService
│   │   ├── node_service.py      # NodeService
│   │   ├── skip_service.py      # SkipService
│   │   ├── ins_service.py       # InsService
│   │   ├── task_service.py      # TaskService
│   │   ├── his_task_service.py  # HisTaskService
│   │   ├── user_service.py      # UserService
│   │   ├── form_service.py      # FormService
│   │   └── chart_service.py     # ChartService
│   │
│   ├── engine/                   # 流程引擎核心
│   │   ├── __init__.py
│   │   ├── flow_engine.py       # FlowEngine 核心引擎
│   │   ├── condition/           # 条件策略
│   │   │   ├── __init__.py
│   │   │   ├── strategy.py      # ConditionStrategy 基类
│   │   │   └── evaluator.py     # 条件评估器 (eq/ne/gt/ge/lt/le/like/not_like)
│   │   ├── listener/            # 监听器
│   │   │   ├── __init__.py
│   │   │   ├── listener.py      # Listener 接口
│   │   │   ├── variable.py      # ListenerVariable
│   │   │   └── utils.py         # ListenerUtil
│   │   └── variable/            # 变量策略
│   │       ├── __init__.py
│   │       └── strategy.py      # VariableStrategy
│   │
│   ├── handlers/                 # 扩展处理器
│   │   ├── __init__.py
│   │   ├── permission.py        # PermissionHandler
│   │   ├── data_fill.py         # DataFillHandler
│   │   └── tenant.py            # TenantHandler
│   │
│   ├── api/                      # API 路由层
│   │   ├── __init__.py
│   │   ├── deps.py              # 依赖注入
│   │   ├── v1/
│   │   │   ├── __init__.py
│   │   │   ├── router.py        # 路由汇总
│   │   │   ├── flow.py          # /warm-flow/* 流程设计器 API
│   │   │   ├── definition.py    # 流程定义 CRUD API
│   │   │   ├── instance.py      # 流程实例 API
│   │   │   ├── task.py          # 任务处理 API
│   │   │   └── form.py          # 表单 API
│   │   └── ui.py                # /warm-flow-ui/* UI 配置 API
│   │
│   ├── utils/                    # 工具类
│   │   ├── __init__.py
│   │   ├── id_generator.py      # 雪花ID生成器
│   │   ├── expression.py        # 表达式工具
│   │   └── tree.py              # 树形结构工具
│   │
│   └── exceptions/               # 异常定义
│       ├── __init__.py
│       └── flow_exception.py    # FlowException
│
├── tests/                        # 测试
│   ├── conftest.py
│   ├── test_definition.py
│   ├── test_instance.py
│   ├── test_task.py
│   └── test_engine.py
│
├── pyproject.toml                # 项目配置
├── requirements.txt
└── docker-compose.yml            # PostgreSQL + App
```

---

## 三、数据库模型设计 (SQLAlchemy ORM)

### 3.1 基础模型

```python
# app/models/base.py
from datetime import datetime
from sqlalchemy import BigInteger, String, DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class RootEntity:
    """所有实体的公共字段 - 对应 Java 的 RootEntity 接口"""

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    create_time: Mapped[datetime | None] = mapped_column(
        DateTime, default=func.now()
    )
    update_time: Mapped[datetime | None] = mapped_column(
        DateTime, default=func.now(), onupdate=func.now()
    )
    create_by: Mapped[str | None] = mapped_column(String(64), default="")
    update_by: Mapped[str | None] = mapped_column(String(64), default="")
    del_flag: Mapped[str | None] = mapped_column(String(1), default="0")
    tenant_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
```

### 3.2 核心表模型

#### flow_definition（流程定义表）

```python
# app/models/definition.py
from sqlalchemy import BigInteger, String, SmallInteger, DateTime, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .base import Base, RootEntity


class FlowDefinition(Base, RootEntity):
    __tablename__ = "flow_definition"

    flow_code: Mapped[str] = mapped_column(String(40), nullable=False)
    flow_name: Mapped[str] = mapped_column(String(100), nullable=False)
    # 仅保留 FEISHU 模型，默认值改为 FEISHU
    model_value: Mapped[str] = mapped_column(
        String(40), nullable=False, default="FEISHU"
    )
    category: Mapped[str | None] = mapped_column(String(100))
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    is_publish: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0,
        comment="0=未发布 1=已发布 9=失效"
    )
    form_custom: Mapped[str | None] = mapped_column(String(1), default="N")
    form_path: Mapped[str | None] = mapped_column(String(100))
    activity_status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=1,
        comment="0=挂起 1=激活"
    )
    listener_type: Mapped[str | None] = mapped_column(String(100))
    listener_path: Mapped[str | None] = mapped_column(String(400))
    ext: Mapped[str | None] = mapped_column(String(500))

    # 关联关系
    nodes: Mapped[list["FlowNode"]] = relationship(back_populates="definition")
```

#### flow_node（流程节点表）

```python
# app/models/node.py
from decimal import Decimal
from sqlalchemy import BigInteger, String, SmallInteger, Text, Numeric, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .base import Base, RootEntity


class FlowNode(Base, RootEntity):
    __tablename__ = "flow_node"

    node_type: Mapped[int] = mapped_column(
        SmallInteger, nullable=False,
        comment="0=开始 1=中间 2=结束 3=互斥网关 4=并行网关"
    )
    definition_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("flow_definition.id"), nullable=False
    )
    node_code: Mapped[str] = mapped_column(String(100), nullable=False)
    node_name: Mapped[str | None] = mapped_column(String(100))
    permission_flag: Mapped[str | None] = mapped_column(
        String(200), comment="权限标识，多个用@@隔开"
    )
    node_ratio: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 3), comment="签署比例：null/<=0=或签, 0-100=票签, >=100=会签"
    )
    coordinate: Mapped[str | None] = mapped_column(String(100))
    any_node_skip: Mapped[str | None] = mapped_column(String(100))
    listener_type: Mapped[str | None] = mapped_column(String(100))
    listener_path: Mapped[str | None] = mapped_column(String(400))
    handler_type: Mapped[str | None] = mapped_column(String(100))
    handler_path: Mapped[str | None] = mapped_column(String(400))
    form_custom: Mapped[str | None] = mapped_column(String(1), default="N")
    form_path: Mapped[str | None] = mapped_column(String(100))
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    ext: Mapped[str | None] = mapped_column(Text)

    # 关联关系
    definition: Mapped["FlowDefinition"] = relationship(back_populates="nodes")
    skips: Mapped[list["FlowSkip"]] = relationship(
        back_populates="node",
        foreign_keys="FlowSkip.now_node_code",
        primaryjoin="FlowNode.node_code == foreign(FlowSkip.now_node_code)"
    )
```

#### flow_skip（节点跳转关联表）

```python
# app/models/skip.py
from sqlalchemy import BigInteger, String, SmallInteger, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, RootEntity


class FlowSkip(Base, RootEntity):
    __tablename__ = "flow_skip"

    definition_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("flow_definition.id"), nullable=False
    )
    now_node_code: Mapped[str] = mapped_column(String(100), nullable=False)
    now_node_type: Mapped[int | None] = mapped_column(SmallInteger)
    next_node_code: Mapped[str] = mapped_column(String(100), nullable=False)
    next_node_type: Mapped[int | None] = mapped_column(SmallInteger)
    skip_name: Mapped[str | None] = mapped_column(String(100))
    skip_type: Mapped[str | None] = mapped_column(
        String(40), comment="PASS=审批通过 REJECT=退回"
    )
    skip_condition: Mapped[str | None] = mapped_column(String(200))
    coordinate: Mapped[str | None] = mapped_column(String(100))
```

#### flow_instance（流程实例表）

```python
# app/models/instance.py
from sqlalchemy import BigInteger, String, SmallInteger, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, RootEntity


class FlowInstance(Base, RootEntity):
    __tablename__ = "flow_instance"

    definition_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("flow_definition.id"), nullable=False
    )
    business_id: Mapped[str] = mapped_column(String(40), nullable=False)
    node_type: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    node_code: Mapped[str] = mapped_column(String(40), nullable=False)
    node_name: Mapped[str | None] = mapped_column(String(100))
    variable: Mapped[str | None] = mapped_column(
        Text, comment="流程变量 JSON"
    )
    flow_status: Mapped[str] = mapped_column(String(20), nullable=False)
    activity_status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=1
    )
    def_json: Mapped[str | None] = mapped_column(
        Text, comment="流程定义JSON快照，用于流程图渲染"
    )
    ext: Mapped[str | None] = mapped_column(String(500))
```

#### flow_task（待办任务表）

```python
# app/models/task.py
from sqlalchemy import BigInteger, String, SmallInteger, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, RootEntity


class FlowTask(Base, RootEntity):
    __tablename__ = "flow_task"

    definition_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("flow_definition.id"), nullable=False
    )
    instance_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("flow_instance.id"), nullable=False
    )
    node_code: Mapped[str] = mapped_column(String(100), nullable=False)
    node_name: Mapped[str | None] = mapped_column(String(100))
    node_type: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    flow_status: Mapped[str] = mapped_column(String(20), nullable=False)
    form_custom: Mapped[str | None] = mapped_column(String(1), default="N")
    form_path: Mapped[str | None] = mapped_column(String(100))
```

#### flow_his_task（历史任务记录表）

```python
# app/models/his_task.py
from sqlalchemy import BigInteger, String, SmallInteger, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, RootEntity


class FlowHisTask(Base, RootEntity):
    __tablename__ = "flow_his_task"

    definition_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("flow_definition.id"), nullable=False
    )
    instance_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("flow_instance.id"), nullable=False
    )
    task_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("flow_task.id"), nullable=False
    )
    node_code: Mapped[str | None] = mapped_column(String(100))
    node_name: Mapped[str | None] = mapped_column(String(100))
    node_type: Mapped[int | None] = mapped_column(SmallInteger)
    target_node_code: Mapped[str | None] = mapped_column(String(200))
    target_node_name: Mapped[str | None] = mapped_column(String(200))
    approver: Mapped[str | None] = mapped_column(String(40))
    cooperate_type: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0,
        comment="1=审批 2=转办 3=委派 4=会签 5=票签 6=加签 7=减签"
    )
    collaborator: Mapped[str | None] = mapped_column(String(500))
    skip_type: Mapped[str | None] = mapped_column(
        String(10), comment="PASS/REJECT/NONE"
    )
    flow_status: Mapped[str] = mapped_column(String(20), nullable=False)
    form_custom: Mapped[str | None] = mapped_column(String(1), default="N")
    form_path: Mapped[str | None] = mapped_column(String(100))
    message: Mapped[str | None] = mapped_column(String(500))
    variable: Mapped[str | None] = mapped_column(Text)
    ext: Mapped[str | None] = mapped_column(Text)
```

#### flow_user（流程用户表）

```python
# app/models/user.py
from sqlalchemy import BigInteger, String, Index
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, RootEntity


class FlowUser(Base, RootEntity):
    __tablename__ = "flow_user"
    __table_args__ = (
        Index("idx_user_processed_type", "processed_by", "type"),
        Index("idx_user_associated", "associated"),
    )

    type: Mapped[str] = mapped_column(
        String(1), nullable=False,
        comment="1=审批人 2=转办人 3=委托人"
    )
    processed_by: Mapped[str | None] = mapped_column(String(80))
    associated: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="关联的 task_id"
    )
```

#### flow_form（流程表单表）

```python
# app/models/form.py
from sqlalchemy import BigInteger, String, SmallInteger, Text
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, RootEntity


class FlowForm(Base, RootEntity):
    __tablename__ = "flow_form"

    form_code: Mapped[str] = mapped_column(String(40), nullable=False)
    form_name: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    is_publish: Mapped[int] = mapped_column(SmallInteger, default=0)
    form_type: Mapped[int | None] = mapped_column(
        SmallInteger, default=0,
        comment="0=内嵌表单(form_content) 1=外部表单(form_path)"
    )
    form_path: Mapped[str | None] = mapped_column(String(100))
    form_content: Mapped[str | None] = mapped_column(Text)
    ext: Mapped[str | None] = mapped_column(String(400))
```

### 3.3 表关系总览

```
flow_definition (1)
├── (1:N) flow_node
│   └── (逻辑关联) flow_skip (通过 now_node_code)
├── (1:N) flow_skip (通过 definition_id)
├── (1:N) flow_instance
│   ├── (1:N) flow_task
│   │   ├── (1:N) flow_his_task
│   │   └── (1:N) flow_user (通过 associated=task_id)
│   └── (1:N) flow_his_task

flow_form (独立表，通过 form_path 逻辑关联)
```

---

## 四、枚举类型定义

### 4.1 NodeType（节点类型）

```python
# app/enums/node_type.py
from enum import IntEnum


class NodeType(IntEnum):
    START = 0       # 开始节点
    BETWEEN = 1     # 中间节点（审批节点）
    END = 2         # 结束节点
    SERIAL = 3      # 互斥网关 (Exclusive Gateway / XOR)
    PARALLEL = 4    # 并行网关 (Parallel Gateway / AND)

    @classmethod
    def is_start(cls, key: int | None) -> bool:
        return key is not None and key == cls.START

    @classmethod
    def is_between(cls, key: int | None) -> bool:
        return key is not None and key == cls.BETWEEN

    @classmethod
    def is_end(cls, key: int | None) -> bool:
        return key is not None and key == cls.END

    @classmethod
    def is_gateway(cls, key: int | None) -> bool:
        return key is not None and key in (cls.SERIAL, cls.PARALLEL)

    @classmethod
    def is_gateway_serial(cls, key: int | None) -> bool:
        return key is not None and key == cls.SERIAL

    @classmethod
    def is_gateway_parallel(cls, key: int | None) -> bool:
        return key is not None and key == cls.PARALLEL
```

### 4.2 FlowStatus（流程状态）

```python
# app/enums/flow_status.py
from enum import Enum


class FlowStatus(str, Enum):
    TOBESUBMIT = "0"    # 待提交
    APPROVAL = "1"      # 审批中
    PASS = "2"          # 审批通过
    AUTO_PASS = "3"     # 自动完成
    TERMINATE = "4"     # 终止
    NULLIFY = "5"       # 作废
    CANCEL = "6"        # 撤销
    RETRIEVE = "7"      # 取回
    FINISHED = "8"      # 已完成
    REJECT = "9"        # 已退回
    INVALID = "10"      # 失效
    TASK_BACK = "11"    # 拿回
    RE_START = "12"     # 重启

    @classmethod
    def is_finished(cls, key: str | None) -> bool:
        return key is not None and key == cls.FINISHED.value
```

### 4.3 SkipType（跳转类型）

```python
# app/enums/skip_type.py
from enum import Enum


class SkipType(str, Enum):
    PASS = "PASS"       # 审批通过
    REJECT = "REJECT"   # 退回
    NONE = "NONE"       # 无动作
```

### 4.4 CooperateType（协作类型）

```python
# app/enums/cooperate_type.py
from enum import IntEnum


class CooperateType(IntEnum):
    APPROVAL = 1             # 审批（无协作）
    TRANSFER = 2             # 转办
    DEPUTE = 3               # 委派
    COUNTERSIGN = 4          # 会签（所有人必须同意）
    VOTE = 5                 # 票签（按比例投票）
    ADD_SIGNATURE = 6        # 加签
    REDUCTION_SIGNATURE = 7  # 减签
```

### 4.5 其他枚举

```python
# app/enums/activity_status.py
from enum import IntEnum

class ActivityStatus(IntEnum):
    SUSPENDED = 0  # 挂起
    ACTIVITY = 1   # 激活

# app/enums/publish_status.py
from enum import IntEnum

class PublishStatus(IntEnum):
    UNPUBLISHED = 0  # 未发布
    PUBLISHED = 1    # 已发布
    EXPIRED = 9      # 已失效

# app/enums/user_type.py
from enum import Enum

class UserType(str, Enum):
    APPROVAL = "1"   # 审批人
    TRANSFER = "2"   # 转办人
    DEPUTE = "3"     # 委托人

# 设计器模型 - 仅保留飞书风格
class ModelType(str, Enum):
    FEISHU = "FEISHU"  # 仿飞书模型（原 MIMIC）
```

---

## 五、Pydantic Schema 设计 (DTO/VO)

### 5.1 通用响应结构

```python
# app/schemas/common.py
from typing import TypeVar, Generic, Any
from pydantic import BaseModel

T = TypeVar("T")


class ApiResult(BaseModel, Generic[T]):
    """统一 API 响应格式 - 对应 Java ApiResult"""
    code: int = 200
    msg: str = "操作成功"
    data: T | None = None

    @classmethod
    def ok(cls, data: Any = None, msg: str = "操作成功") -> "ApiResult":
        return cls(code=200, msg=msg, data=data)

    @classmethod
    def fail(cls, msg: str = "操作失败", code: int = 500) -> "ApiResult":
        return cls(code=code, msg=msg, data=None)


class FlowPage(BaseModel, Generic[T]):
    """分页结果 - 对应 Java FlowPage"""
    total: int = 0
    rows: list[T] = []
    code: int = 200
    msg: str = ""


class Tree(BaseModel):
    """树形结构 - 对应 Java Tree"""
    id: str
    name: str
    parent_id: str | None = None
    children: list["Tree"] = []
```

### 5.2 核心 DTO

```python
# app/schemas/definition.py
from pydantic import BaseModel, Field
from .node import NodeJson
from .common import Tree


class DefJson(BaseModel):
    """流程定义JSON - 对应 Java DefJson (设计器交互核心数据结构)"""
    id: int | None = None
    flow_code: str | None = None
    flow_name: str | None = None
    model_value: str = "FEISHU"  # 仅保留飞书模型
    category: str | None = None
    version: str | None = None
    is_publish: int | None = None
    form_custom: str | None = None
    form_path: str | None = None
    listener_type: str | None = None
    listener_path: str | None = None
    ext: str | None = None
    ext_map: dict | None = None
    node_list: list[NodeJson] = []
    chart_status_color: list[str] | None = None
    top_text: str | None = None
    top_text_show: bool = True
    create_by: str | None = None
    update_by: str | None = None
    category_list: list[Tree] | None = None


# app/schemas/node.py
from decimal import Decimal
from pydantic import BaseModel
from .skip import SkipJson


class PromptContent(BaseModel):
    """流程图节点提示内容"""
    dialog_style: dict | None = None
    info: list[dict] | None = None


class NodeJson(BaseModel):
    """节点JSON - 对应 Java NodeJson"""
    node_type: int
    node_code: str
    node_name: str | None = None
    permission_flag: str | None = None
    node_ratio: Decimal | None = None
    coordinate: str | None = None
    any_node_skip: str | None = None
    listener_type: str | None = None
    listener_path: str | None = None
    handler_type: str | None = None
    handler_path: str | None = None
    form_custom: str | None = None
    form_path: str | None = None
    ext: str | None = None
    status: int | None = None
    ext_map: dict | None = None
    prompt_content: PromptContent | None = None
    skip_list: list[SkipJson] = []


# app/schemas/skip.py
from pydantic import BaseModel


class SkipJson(BaseModel):
    """跳转JSON - 对应 Java SkipJson"""
    now_node_code: str | None = None
    next_node_code: str | None = None
    skip_name: str | None = None
    skip_type: str | None = None  # PASS / REJECT
    skip_condition: str | None = None
    coordinate: str | None = None
    status: int | None = None


# app/schemas/flow_params.py
from pydantic import BaseModel


class FlowParams(BaseModel):
    """流程参数 - 对应 Java FlowParams"""
    flow_code: str | None = None
    handler: str | None = None
    node_code: str | None = None
    permission_flag: list[str] | None = None
    skip_type: str | None = None       # PASS / REJECT
    message: str | None = None
    variable: dict | None = None
    flow_status: str | None = None
    his_status: str | None = None
    activity_status: int | None = None
    cooperate_type: int | None = None
    ext: str | None = None
    his_task_ext: str | None = None
    add_handlers: list[str] | None = None
    reduction_handlers: list[str] | None = None
    ignore: bool = False
    ignore_depute: bool = False
    ignore_cooperate: bool = False
    next_handler: list[str] | None = None
    next_handler_append: bool = False
    form_data: dict | None = None
```

---

## 六、API 路由设计

### 6.1 设计器 API（对应 WarmFlowController）

```python
# app/api/v1/flow.py
from fastapi import APIRouter, Depends, Header, Query, Path
from app.schemas.common import ApiResult
from app.schemas.definition import DefJson
from app.schemas.form import FlowDto
from app.schemas.handler import HandlerQuery, HandlerFeedBackDto, HandlerSelectVo, HandlerFeedBackVo, Dict, NodeExt

router = APIRouter(prefix="/warm-flow", tags=["流程设计器"])


@router.post("/save-json", response_model=ApiResult[None])
async def save_json(
    def_json: DefJson,
    only_node_skip: bool = Header(alias="onlyNodeSkip", default=False),
):
    """保存流程定义JSON（含节点和跳转）"""
    ...


@router.get("/query-def/{id}", response_model=ApiResult[DefJson])
@router.get("/query-def", response_model=ApiResult[DefJson])
async def query_def(id: int | None = None):
    """获取流程定义数据（含节点和跳转）"""
    ...


@router.get("/query-flow-chart/{id}", response_model=ApiResult[DefJson])
async def query_flow_chart(id: int = Path(...)):
    """获取流程图（运行时渲染）"""
    ...


@router.get("/handler-type", response_model=ApiResult[list[str]])
async def handler_type():
    """办理人权限设置tabs页签"""
    ...


@router.get("/handler-result", response_model=ApiResult[HandlerSelectVo])
async def handler_result(query: HandlerQuery = Depends()):
    """办理人权限设置列表结果"""
    ...


@router.get("/handler-feedback", response_model=ApiResult[list[HandlerFeedBackVo]])
async def handler_feedback(dto: HandlerFeedBackDto = Depends()):
    """办理人权限名称回显"""
    ...


@router.get("/handler-dict", response_model=ApiResult[list[Dict]])
async def handler_dict():
    """办理人选择项"""
    ...


@router.get("/published-form", response_model=ApiResult[list])
async def published_form():
    """已发布表单列表"""
    ...


@router.get("/form-content/{id}", response_model=ApiResult[str])
async def get_form_content(id: int = Path(...)):
    """读取表单内容"""
    ...


@router.post("/form-content", response_model=ApiResult[None])
async def save_form_content(flow_dto: FlowDto):
    """保存表单内容"""
    ...


@router.get("/execute/load/{task_id}", response_model=ApiResult[FlowDto])
async def load_task(task_id: int = Path(...)):
    """获取待办任务表单及数据"""
    ...


@router.get("/execute/hisLoad/{task_id}", response_model=ApiResult[FlowDto])
async def his_load_task(task_id: int = Path(...)):
    """获取已办任务表单及数据"""
    ...


@router.post("/execute/handle", response_model=ApiResult)
async def handle_task(
    form_data: dict,
    task_id: int = Query(...),
    skip_type: str = Query(...),
    message: str = Query(""),
    node_code: str | None = Query(None),
):
    """通用表单流程审批"""
    ...


@router.get("/node-ext", response_model=ApiResult[list[NodeExt]])
async def node_ext():
    """获取节点扩展属性"""
    ...
```

### 6.2 流程实例 API（新增，提供程序化调用接口）

```python
# app/api/v1/instance.py
from fastapi import APIRouter, Depends
from app.schemas.common import ApiResult
from app.schemas.flow_params import FlowParams

router = APIRouter(prefix="/api/v1/instance", tags=["流程实例"])


@router.post("/start", response_model=ApiResult)
async def start_flow(business_id: str, flow_params: FlowParams):
    """开启流程实例"""
    ...


@router.post("/{instance_id}/active", response_model=ApiResult)
async def active_instance(instance_id: int):
    """激活实例"""
    ...


@router.post("/{instance_id}/suspend", response_model=ApiResult)
async def suspend_instance(instance_id: int):
    """挂起实例"""
    ...


@router.delete("/{instance_id}", response_model=ApiResult)
async def remove_instance(instance_id: int):
    """删除流程实例"""
    ...
```

### 6.3 任务处理 API（新增）

```python
# app/api/v1/task.py
from fastapi import APIRouter
from app.schemas.common import ApiResult
from app.schemas.flow_params import FlowParams

router = APIRouter(prefix="/api/v1/task", tags=["任务处理"])


@router.post("/{task_id}/pass", response_model=ApiResult)
async def pass_task(task_id: int, flow_params: FlowParams):
    """审批通过"""
    ...


@router.post("/{task_id}/reject", response_model=ApiResult)
async def reject_task(task_id: int, flow_params: FlowParams):
    """退回"""
    ...


@router.post("/{task_id}/reject-last", response_model=ApiResult)
async def reject_last(task_id: int, flow_params: FlowParams):
    """退回上一步"""
    ...


@router.post("/{task_id}/transfer", response_model=ApiResult)
async def transfer_task(task_id: int, flow_params: FlowParams):
    """转办"""
    ...


@router.post("/{task_id}/depute", response_model=ApiResult)
async def depute_task(task_id: int, flow_params: FlowParams):
    """委派"""
    ...


@router.post("/{task_id}/add-signature", response_model=ApiResult)
async def add_signature(task_id: int, flow_params: FlowParams):
    """加签"""
    ...


@router.post("/{task_id}/reduce-signature", response_model=ApiResult)
async def reduce_signature(task_id: int, flow_params: FlowParams):
    """减签"""
    ...


@router.post("/{task_id}/task-back", response_model=ApiResult)
async def task_back(task_id: int, flow_params: FlowParams):
    """拿回"""
    ...


@router.post("/{instance_id}/revoke", response_model=ApiResult)
async def revoke_flow(instance_id: int, flow_params: FlowParams):
    """撤销"""
    ...


@router.post("/{instance_id}/terminate", response_model=ApiResult)
async def terminate_flow(instance_id: int, flow_params: FlowParams):
    """终止"""
    ...
```

---

## 七、核心服务层设计

### 7.1 服务基类

```python
# app/services/base.py
from typing import TypeVar, Generic, Type
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete, update
from app.models.base import Base

T = TypeVar("T", bound=Base)


class BaseService(Generic[T]):
    """基础服务类 - 对应 Java IWarmService + WarmServiceImpl"""

    def __init__(self, model: Type[T], session: AsyncSession):
        self.model = model
        self.session = session

    async def get_by_id(self, id: int) -> T | None:
        return await self.session.get(self.model, id)

    async def list_all(self, **filters) -> list[T]:
        stmt = select(self.model)
        for key, value in filters.items():
            if value is not None:
                stmt = stmt.where(getattr(self.model, key) == value)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def save(self, entity: T) -> T:
        self.session.add(entity)
        await self.session.flush()
        return entity

    async def save_batch(self, entities: list[T]) -> list[T]:
        self.session.add_all(entities)
        await self.session.flush()
        return entities

    async def update_by_id(self, entity: T) -> bool:
        await self.session.merge(entity)
        await self.session.flush()
        return True

    async def remove_by_ids(self, ids: list[int]) -> bool:
        stmt = delete(self.model).where(self.model.id.in_(ids))
        await self.session.execute(stmt)
        return True
```

### 7.2 流程实例服务（核心：start 方法）

```python
# app/services/ins_service.py
from app.services.base import BaseService
from app.models.instance import FlowInstance
from app.schemas.flow_params import FlowParams
from app.enums.node_type import NodeType
from app.enums.flow_status import FlowStatus
from app.enums.skip_type import SkipType
from app.enums.activity_status import ActivityStatus


class InsService(BaseService[FlowInstance]):
    """流程实例服务 - 对应 Java InsServiceImpl

    核心方法 start() 的执行流程：
    1. 校验 flow_code 和 business_id
    2. 获取已发布的流程定义
    3. 获取开始节点 (node_type=0)
    4. 校验流程定义是否激活
    5. 执行 START 监听器
    6. 计算下一节点列表（处理网关逻辑）
    7. 创建流程实例 Instance
    8. 创建历史任务 HisTask
    9. 为每个下一节点创建待办 Task
    10. 变量替换处理
    11. 生成流程图元数据 (def_json)
    12. 执行 ASSIGNMENT 监听器
    13. 持久化：Instance + Tasks + HisTask + Users
    14. 执行 FINISH + CREATE 监听器
    15. 返回 Instance
    """

    async def start(self, business_id: str, flow_params: FlowParams) -> FlowInstance:
        # 实现步骤同上述注释
        ...

    async def remove(self, instance_ids: list[int]) -> bool:
        """删除流程实例及其关联的 task、his_task、user"""
        ...

    async def active(self, id: int) -> bool:
        """激活实例"""
        ...

    async def un_active(self, id: int) -> bool:
        """挂起实例"""
        ...

    async def remove_variables(self, instance_id: int, *keys: str) -> None:
        """删除指定的流程变量"""
        ...
```

### 7.3 任务服务（核心：skip 方法）

```python
# app/services/task_service.py

class TaskService(BaseService[FlowTask]):
    """待办任务服务 - 对应 Java TaskServiceImpl

    核心方法 skip() 的执行流程：
    1. 获取任务和关联数据（定义、实例、当前节点）
    2. 校验流程状态和激活状态
    3. 合并流程变量
    4. 执行 START 监听器
    5. 处理委派逻辑（如果是受托人处理）
    6. 权限校验
    7. 会签/票签/或签 协作逻辑处理
    8. 获取后续节点（处理网关条件）
    9. 判断并行网关汇聚条件
    10. 创建历史任务
    11. 创建新的待办任务
    12. 更新流程实例状态
    13. 执行 ASSIGNMENT 监听器
    14. 持久化
    15. 执行 FINISH + CREATE 监听器
    """

    async def pass_task(self, task_id: int, message: str = None,
                        variable: dict = None) -> FlowInstance:
        """审批通过"""
        ...

    async def reject(self, task_id: int, message: str = None,
                     variable: dict = None) -> FlowInstance:
        """退回"""
        ...

    async def reject_last(self, task_id: int, flow_params: FlowParams) -> FlowInstance:
        """退回到上一步"""
        ...

    async def skip(self, task_id: int, flow_params: FlowParams) -> FlowInstance:
        """通用流程跳转"""
        ...

    async def transfer(self, task_id: int, flow_params: FlowParams) -> bool:
        """转办"""
        ...

    async def depute(self, task_id: int, flow_params: FlowParams) -> bool:
        """委派"""
        ...

    async def add_signature(self, task_id: int, flow_params: FlowParams) -> bool:
        """加签"""
        ...

    async def reduction_signature(self, task_id: int, flow_params: FlowParams) -> bool:
        """减签"""
        ...

    async def task_back(self, task_id: int, flow_params: FlowParams) -> FlowInstance:
        """拿回"""
        ...

    async def revoke(self, instance_id: int, flow_params: FlowParams) -> FlowInstance:
        """撤销"""
        ...

    async def termination(self, task_id: int, flow_params: FlowParams) -> FlowInstance:
        """终止"""
        ...
```

### 7.4 节点服务（网关路由核心）

```python
# app/services/node_service.py

class NodeService(BaseService[FlowNode]):
    """节点服务 - 对应 Java NodeServiceImpl

    核心路由逻辑：
    - get_next_node_list(): 获取后续节点，处理网关递归
    - get_next_by_check_gateway(): 评估网关条件

    互斥网关 (SERIAL/XOR) 逻辑：
      1. 获取网关所有出口跳转线
      2. 按顺序评估 skip_condition
      3. 返回第一个匹配的目标节点
      4. 如无匹配，走默认线（condition 为空）

    并行网关 (PARALLEL/AND) 逻辑：
      1. 获取网关所有出口跳转线
      2. 返回所有目标节点（同时执行）
      3. 汇聚时需所有前置任务完成

    条件表达式格式：
      "操作符@@变量名|期望值"
      例如："ge@@amount|1000" 表示 amount >= 1000
    """

    async def get_next_node_list(self, now_node, any_node_code, skip_type,
                                  variable, path_way_data, flow_combine):
        """获取下一个节点列表（递归处理网关）"""
        ...

    async def get_next_by_check_gateway(self, variable, next_node,
                                         path_way_data, flow_combine):
        """检查网关条件，返回实际目标节点"""
        ...
```

---

## 八、条件评估引擎

### 8.1 条件策略模式

```python
# app/engine/condition/evaluator.py
from abc import ABC, abstractmethod
from typing import Any


class ConditionStrategy(ABC):
    """条件策略基类 - 对应 Java ConditionStrategy"""

    @abstractmethod
    def evaluate(self, actual_value: Any, expected_value: str) -> bool:
        ...


class EqStrategy(ConditionStrategy):
    """等于"""
    def evaluate(self, actual_value, expected_value):
        return str(actual_value) == expected_value


class NeStrategy(ConditionStrategy):
    """不等于"""
    def evaluate(self, actual_value, expected_value):
        return str(actual_value) != expected_value


class GtStrategy(ConditionStrategy):
    """大于"""
    def evaluate(self, actual_value, expected_value):
        return float(actual_value) > float(expected_value)


class GeStrategy(ConditionStrategy):
    """大于等于"""
    def evaluate(self, actual_value, expected_value):
        return float(actual_value) >= float(expected_value)


class LtStrategy(ConditionStrategy):
    """小于"""
    def evaluate(self, actual_value, expected_value):
        return float(actual_value) < float(expected_value)


class LeStrategy(ConditionStrategy):
    """小于等于"""
    def evaluate(self, actual_value, expected_value):
        return float(actual_value) <= float(expected_value)


class LikeStrategy(ConditionStrategy):
    """包含"""
    def evaluate(self, actual_value, expected_value):
        return expected_value in str(actual_value)


class NotLikeStrategy(ConditionStrategy):
    """不包含"""
    def evaluate(self, actual_value, expected_value):
        return expected_value not in str(actual_value)


# 策略注册表
CONDITION_STRATEGIES: dict[str, ConditionStrategy] = {
    "eq": EqStrategy(),
    "ne": NeStrategy(),
    "gt": GtStrategy(),
    "ge": GeStrategy(),
    "lt": LtStrategy(),
    "le": LeStrategy(),
    "like": LikeStrategy(),
    "notLike": NotLikeStrategy(),
}

# 分隔符常量 - 对应 Java FlowCons
SPLIT_AT = "@@"       # 操作符分隔
SPLIT_VERTICAL = "|"  # 变量名和值分隔


def evaluate_condition(condition: str, variables: dict) -> bool:
    """评估条件表达式

    格式: "操作符@@变量名|期望值"
    示例: "ge@@amount|1000" -> variables["amount"] >= 1000

    支持 and/or 逻辑组合:
    "ge@@amount|1000 and eq@@status|approved"
    """
    if not condition:
        return True

    # 处理 and/or 组合
    if " and " in condition:
        parts = condition.split(" and ")
        return all(evaluate_single(p.strip(), variables) for p in parts)
    elif " or " in condition:
        parts = condition.split(" or ")
        return any(evaluate_single(p.strip(), variables) for p in parts)

    return evaluate_single(condition, variables)


def evaluate_single(condition: str, variables: dict) -> bool:
    """评估单个条件"""
    if SPLIT_AT not in condition:
        return False

    operator, expression = condition.split(SPLIT_AT, 1)
    if SPLIT_VERTICAL not in expression:
        return False

    var_name, expected_value = expression.split(SPLIT_VERTICAL, 1)
    actual_value = variables.get(var_name)

    if actual_value is None:
        return False

    strategy = CONDITION_STRATEGIES.get(operator)
    if strategy is None:
        return False

    return strategy.evaluate(actual_value, expected_value)
```

---

## 九、监听器系统

### 9.1 监听器接口

```python
# app/engine/listener/listener.py
from abc import ABC, abstractmethod
from enum import Enum


class ListenerType(str, Enum):
    START = "start"            # 开始（任务开始办理时）
    ASSIGNMENT = "assignment"  # 分派（动态修改待办任务）
    FINISH = "finish"          # 完成（任务完成后）
    CREATE = "create"          # 创建（任务创建时）
    FORM_LOAD = "formLoad"     # 表单加载


class Listener(ABC):
    """监听器接口 - 对应 Java Listener"""

    @abstractmethod
    def notify(self, variable: "ListenerVariable") -> None:
        """监听器通知回调"""
        ...


# app/engine/listener/variable.py
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ListenerVariable:
    """监听器变量 - 对应 Java ListenerVariable"""
    definition: Any = None      # FlowDefinition
    instance: Any = None        # FlowInstance
    node: Any = None            # FlowNode (当前节点)
    variable: dict = field(default_factory=dict)
    task: Any = None            # FlowTask (当前任务)
    next_nodes: list = field(default_factory=list)
    next_tasks: list = field(default_factory=list)
    flow_params: Any = None     # FlowParams
```

---

## 十、处理器（Handler）接口

### 10.1 权限处理器

```python
# app/handlers/permission.py
from abc import ABC, abstractmethod


class PermissionHandler(ABC):
    """办理人权限处理器 - 对应 Java PermissionHandler

    业务系统必须实现此接口，提供：
    1. permissions(): 当前用户的权限标识列表
    2. get_handler(): 当前用户唯一标识（如用户ID）
    3. convert_permissions(): 可选，将角色/部门ID转换为用户ID
    """

    @abstractmethod
    def permissions(self) -> list[str]:
        """返回当前用户权限标识列表（角色、部门等）"""
        ...

    @abstractmethod
    def get_handler(self) -> str:
        """返回当前办理人唯一标识（用户ID）"""
        ...

    def convert_permissions(self, permissions: list[str]) -> list[str]:
        """转换权限标识（默认不做转换）"""
        return permissions
```

### 10.2 数据填充处理器

```python
# app/handlers/data_fill.py
from abc import ABC
from datetime import datetime
from app.utils.id_generator import generate_id


class DataFillHandler(ABC):
    """数据填充处理器 - 对应 Java DataFillHandler"""

    def id_fill(self, entity) -> None:
        """填充ID（雪花算法）"""
        if not hasattr(entity, 'id') or entity.id is None:
            entity.id = generate_id()

    def insert_fill(self, entity) -> None:
        """插入时填充（创建时间、创建人等）"""
        now = datetime.now()
        if hasattr(entity, 'create_time'):
            entity.create_time = now
        if hasattr(entity, 'update_time'):
            entity.update_time = now

    def update_fill(self, entity) -> None:
        """更新时填充"""
        if hasattr(entity, 'update_time'):
            entity.update_time = datetime.now()
```

### 10.3 租户处理器

```python
# app/handlers/tenant.py
from abc import ABC, abstractmethod


class TenantHandler(ABC):
    """多租户处理器 - 对应 Java TenantHandler"""

    @abstractmethod
    def get_tenant_id(self) -> str | None:
        """获取当前租户ID"""
        ...
```

---

## 十一、设计器模型迁移方案

### 11.1 MIMIC → FEISHU 改造要点

| 改造项 | 原始实现 | 迁移方案 |
|--------|---------|---------|
| ModelEnum | CLASSICS, MIMIC | 仅保留 FEISHU（原 MIMIC 重命名） |
| model_value 默认值 | "CLASSICS" | "FEISHU" |
| 前端设计器 | classics/ + mimic/ | 仅保留 mimic/ 目录并重命名 |
| 流程图渲染 | LogicFlow (classics/mimic 双模式) | 仅保留 mimic 模式 |
| ChartService | 区分 CLASSICS/MIMIC 三原色 | 仅使用 FEISHU 配色 |
| 初始化数据 | initClassicsData.json + initMimicData.json | 仅保留 initMimicData.json |

### 11.2 需要删除的代码

**后端（Python 迁移时直接不实现）：**
- `ModelEnum.CLASSICS` 枚举值
- `ChartService` 中 CLASSICS 相关逻辑
- 配置中 `chartStatusColorClassics` 属性
- DefJson 中 `modelValue` 默认值改为 `"FEISHU"`

**前端（设计器 UI）：**
- `warm-flow-ui/src/components/design/classics/` 整个目录
- `initClassicsData.json`
- `flow-design/index.vue` 中模型选择逻辑（移除 CLASSICS 选项）
- `tool.js` 中经典模式相关的转换代码

### 11.3 MIMIC（飞书风格）设计器核心分析

MIMIC 模式使用 **LogicFlow** 图形库，节点类型通过自定义 Model/View 实现：

| 节点类型 | 文件 | 说明 |
|---------|------|------|
| 开始节点 | `mimic/js/start.js` | 圆形绿色，仅有出口 |
| 审批节点 | `mimic/js/between.js` + `baseNodeModel.js` + `baseNodeView.js` | 带头像的卡片式节点 |
| 互斥网关 | `mimic/js/serial.ts` + `gatewayModel.ts` + `gatewayView.ts` | 菱形条件分支 |
| 并行网关 | `mimic/js/parallel.ts` + `gatewayModel.ts` + `gatewayView.ts` | 菱形并行分支 |
| 结束节点 | `mimic/js/end.js` | 圆形红色，仅有入口 |
| 跳转线 | `mimic/js/skip.ts` | 连线，带箭头和条件标签 |

**核心数据格式**（前后端交互）：
```json
{
  "flowCode": "leave_flow",
  "flowName": "请假审批",
  "modelValue": "FEISHU",
  "nodeList": [
    {
      "nodeType": 0,
      "nodeCode": "start_001",
      "nodeName": "开始",
      "coordinate": "200,100|200,70",
      "skipList": [
        {
          "nowNodeCode": "start_001",
          "nextNodeCode": "approve_001",
          "skipType": "PASS"
        }
      ]
    },
    {
      "nodeType": 1,
      "nodeCode": "approve_001",
      "nodeName": "部门主管审批",
      "permissionFlag": "role:dept_manager",
      "nodeRatio": null,
      "coordinate": "200,250|200,220",
      "skipList": [...]
    }
  ]
}
```

---

## 十二、数据库迁移（Alembic）

### 12.1 PostgreSQL 建表 SQL

```sql
-- 直接使用原始项目的 PostgreSQL schema
-- 修改点：model_value 默认值改为 'FEISHU'

CREATE TABLE flow_definition (
    id              BIGINT       NOT NULL PRIMARY KEY,
    flow_code       VARCHAR(40)  NOT NULL,
    flow_name       VARCHAR(100) NOT NULL,
    model_value     VARCHAR(40)  NOT NULL DEFAULT 'FEISHU',
    category        VARCHAR(100) NULL,
    version         VARCHAR(20)  NOT NULL,
    is_publish      SMALLINT     NOT NULL DEFAULT 0,
    form_custom     CHAR(1)      NULL DEFAULT 'N',
    form_path       VARCHAR(100) NULL,
    activity_status SMALLINT     NOT NULL DEFAULT 1,
    listener_type   VARCHAR(100) NULL,
    listener_path   VARCHAR(400) NULL,
    ext             VARCHAR(500) NULL,
    create_time     TIMESTAMP    NULL,
    create_by       VARCHAR(64)  NULL DEFAULT '',
    update_time     TIMESTAMP    NULL,
    update_by       VARCHAR(64)  NULL DEFAULT '',
    del_flag        CHAR(1)      NULL DEFAULT '0',
    tenant_id       VARCHAR(40)  NULL
);

-- 其余表结构与原始 PostgreSQL schema 完全一致
-- 参考: sql/postgresql/postgresql-warm-flow-all.sql
```

### 12.2 Alembic 配置

```python
# alembic/env.py
from app.database import Base
from app.models import *  # noqa: 导入所有模型

target_metadata = Base.metadata
```

---

## 十三、依赖配置

### 13.1 pyproject.toml

```toml
[project]
name = "warm-flow-python"
version = "0.1.0"
requires-python = ">=3.11"

dependencies = [
    "fastapi>=0.115.0",
    "uvicorn[standard]>=0.30.0",
    "sqlalchemy[asyncio]>=2.0.30",
    "asyncpg>=0.30.0",
    "pydantic>=2.7.0",
    "pydantic-settings>=2.3.0",
    "alembic>=1.13.0",
    "python-multipart>=0.0.9",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.24.0",
    "httpx>=0.27.0",
    "ruff>=0.5.0",
]
```

### 13.2 数据库连接配置

```python
# app/database.py
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.config import settings

engine = create_async_engine(
    settings.database_url,  # postgresql+asyncpg://user:pass@host:5432/warm_flow
    echo=settings.debug,
    pool_size=20,
    max_overflow=10,
)

async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_session() -> AsyncSession:
    async with async_session() as session:
        async with session.begin():
            yield session


# app/config.py
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/warm_flow"
    debug: bool = False
    key_type: str = "SnowFlake19"
    logic_delete: bool = False
    token_name: str = "Authorization"
    top_text_show: bool = True

    class Config:
        env_prefix = "WARM_FLOW_"

settings = Settings()
```

---

## 十四、Java → Python 核心映射表

### 14.1 类映射

| Java 类 | Python 对应 | 说明 |
|---------|------------|------|
| FlowEngine | `app/engine/flow_engine.py` | 服务定位器 → DI容器 |
| Definition (interface) | `FlowDefinition` (SQLAlchemy model) | 接口 → ORM 模型 |
| Node (interface) | `FlowNode` | |
| Skip (interface) | `FlowSkip` | |
| Instance (interface) | `FlowInstance` | |
| Task (interface) | `FlowTask` | |
| HisTask (interface) | `FlowHisTask` | |
| User (interface) | `FlowUser` | |
| Form (interface) | `FlowForm` | |
| DefJson (DTO) | `DefJson` (Pydantic) | |
| NodeJson (VO) | `NodeJson` (Pydantic) | |
| SkipJson (VO) | `SkipJson` (Pydantic) | |
| FlowParams | `FlowParams` (Pydantic) | |
| ApiResult | `ApiResult` (Pydantic) | |
| IWarmService<T> | `BaseService[T]` | 泛型服务基类 |
| DefService | `DefService(BaseService)` | |
| TaskService | `TaskService(BaseService)` | |
| InsService | `InsService(BaseService)` | |
| ConditionStrategy | `ConditionStrategy` (ABC) | 策略模式 |
| Listener | `Listener` (ABC) | 监听器接口 |
| PermissionHandler | `PermissionHandler` (ABC) | 权限处理器 |
| DataFillHandler | `DataFillHandler` (ABC) | 数据填充 |

### 14.2 技术概念映射

| Java 概念 | Python 对应 | 说明 |
|----------|------------|------|
| `@RestController` | `APIRouter` | FastAPI 路由 |
| `@RequestMapping` | `router = APIRouter(prefix=...)` | 路由前缀 |
| `@GetMapping` | `@router.get()` | GET 路由 |
| `@PostMapping` | `@router.post()` | POST 路由 |
| `@PathVariable` | `Path(...)` | 路径参数 |
| `@RequestParam` | `Query(...)` | 查询参数 |
| `@RequestBody` | Pydantic model 参数 | 请求体 |
| `@RequestHeader` | `Header(...)` | 请求头 |
| `@Transactional` | `async with session.begin()` | 事务管理 |
| `@Autowired` | `Depends()` | 依赖注入 |
| Spring IoC | FastAPI Depends | DI 容器 |
| MyBatis Mapper | SQLAlchemy `select()` | ORM 查询 |
| Lombok `@Getter/@Setter` | Pydantic `BaseModel` | 自动属性 |
| `Supplier<T>` | 工厂函数 / `Callable[[], T]` | 实体工厂 |
| SPI (`ServiceLoader`) | Python `importlib` / `entry_points` | 插件加载 |
| SpEL 表达式 | Python 安全 eval / 自定义解析 | 表达式引擎 |

---

## 十五、实施计划（分阶段）

### Phase 1：基础框架搭建
1. 初始化 FastAPI 项目结构
2. 配置 SQLAlchemy + asyncpg
3. 定义所有 ORM 模型（8张表）
4. 定义所有枚举类型
5. 定义 Pydantic Schema
6. 配置 Alembic 数据库迁移
7. 实现 BaseService 基础 CRUD

### Phase 2：核心引擎实现
1. 实现 DefService（流程定义管理）
2. 实现 NodeService（节点路由，含网关逻辑）
3. 实现 SkipService（跳转管理）
4. 实现 InsService（流程启动 start）
5. 实现 TaskService（流程跳转 skip，含 pass/reject/transfer/depute 等）
6. 实现 HisTaskService（历史任务）
7. 实现 UserService（权限用户管理）
8. 实现条件评估引擎

### Phase 3：设计器 API
1. 实现 `/warm-flow/save-json` 保存流程定义
2. 实现 `/warm-flow/query-def` 查询流程定义
3. 实现 `/warm-flow/query-flow-chart` 流程图渲染
4. 实现办理人选择相关 API
5. 实现表单相关 API
6. 实现 ChartService（仅 FEISHU 模式）

### Phase 4：监听器和扩展
1. 实现监听器系统 (start/assignment/finish/create)
2. 实现 PermissionHandler 接口
3. 实现 DataFillHandler
4. 实现 TenantHandler（多租户）
5. 实现变量表达式引擎

### Phase 5：测试与优化
1. 单元测试（各 Service）
2. 集成测试（完整流程测试）
3. API 测试（全部端点）
4. 性能优化（数据库查询、索引）
5. 接入前端设计器测试

---

## 十六、关键注意事项

### 16.1 ID 生成策略

原项目使用雪花算法生成 BIGINT 类型 ID（支持 14/15/19 位），Python 端需要对应实现：

```python
# app/utils/id_generator.py
import time
import threading

class SnowflakeIdGenerator:
    """雪花ID生成器"""
    def __init__(self, worker_id=1, datacenter_id=1):
        self.worker_id = worker_id
        self.datacenter_id = datacenter_id
        self.sequence = 0
        self.last_timestamp = -1
        self._lock = threading.Lock()
        # 起始时间戳 (2024-01-01)
        self.epoch = 1704067200000

    def generate(self) -> int:
        with self._lock:
            timestamp = int(time.time() * 1000)
            if timestamp == self.last_timestamp:
                self.sequence = (self.sequence + 1) & 0xFFF
                if self.sequence == 0:
                    timestamp = self._wait_next_millis(self.last_timestamp)
            else:
                self.sequence = 0
            self.last_timestamp = timestamp
            return (
                ((timestamp - self.epoch) << 22)
                | (self.datacenter_id << 17)
                | (self.worker_id << 12)
                | self.sequence
            )

    def _wait_next_millis(self, last_timestamp):
        timestamp = int(time.time() * 1000)
        while timestamp <= last_timestamp:
            timestamp = int(time.time() * 1000)
        return timestamp

_generator = SnowflakeIdGenerator()

def generate_id() -> int:
    return _generator.generate()
```

### 16.2 软删除

原项目通过 `del_flag` 字段实现软删除（`"0"`=正常，`"2"`=已删除），需要在查询时统一过滤：

```python
# 在 BaseService 中添加软删除过滤
async def list_all(self, **filters) -> list[T]:
    stmt = select(self.model).where(self.model.del_flag == "0")
    # ...
```

### 16.3 多租户

通过 `tenant_id` 字段实现数据隔离，需要在所有查询中注入租户条件：

```python
# 通过中间件或依赖注入获取 tenant_id
async def get_tenant_id(request: Request) -> str | None:
    tenant_handler = get_tenant_handler()
    return tenant_handler.get_tenant_id() if tenant_handler else None
```

### 16.4 权限标识格式

原项目节点的 `permission_flag` 使用 `@@` 分隔多个权限标识：
```
role:admin@@role:dept_manager@@user:1001
```

解析方式：
```python
def parse_permissions(permission_flag: str | None) -> list[str]:
    if not permission_flag:
        return []
    return [p.strip() for p in permission_flag.split("@@") if p.strip()]
```

### 16.5 流程变量

`flow_instance.variable` 和 `flow_his_task.variable` 存储 JSON 字符串，使用时需要序列化/反序列化：

```python
import json

def get_variable_map(variable: str | None) -> dict:
    if not variable:
        return {}
    return json.loads(variable)

def set_variable(variable_map: dict) -> str:
    return json.dumps(variable_map, ensure_ascii=False)
```

### 16.6 协作类型判定

通过 `node_ratio` 字段判断协作方式：

```python
from decimal import Decimal

def get_cooperate_mode(node_ratio: Decimal | None) -> str:
    if node_ratio is None or node_ratio <= 0:
        return "or_sign"       # 或签：任一人审批即可
    elif node_ratio >= 100:
        return "countersign"   # 会签：所有人必须审批
    else:
        return "vote_sign"     # 票签：达到比例即可
```

---

## 十七、与前端设计器对接

### 17.1 前端保持不变

前端 Vue3 设计器（基于 LogicFlow）可以保持原有实现不变，仅需：
1. 删除 `classics/` 目录
2. 将 `model_value` 默认值改为 `"FEISHU"`
3. API base URL 指向 Python 后端

### 17.2 API 兼容性

Python 后端的 API 路径和请求/响应格式需要与原 Java 后端完全一致，确保前端无缝对接：
- 路径前缀：`/warm-flow/`
- 响应格式：`{"code": 200, "msg": "操作成功", "data": {...}}`
- 字段命名：使用 camelCase（通过 Pydantic 的 `alias_generator` 或 `model_config` 配置）

```python
from pydantic import BaseModel, ConfigDict

class DefJson(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=lambda s: ''.join(
            word.capitalize() if i else word
            for i, word in enumerate(s.split('_'))
        )
    )
    # flowCode, flowName, modelValue 等驼峰命名自动映射
```

---

本文档完整分析了 warm-flow 项目的架构、数据模型、核心逻辑和 API 接口，提供了使用 FastAPI + SQLAlchemy + PostgreSQL 进行完整复刻的详细方案。设计器部分仅保留 MIMIC（重命名为 FEISHU）风格，删除 CLASSICS 相关代码。
