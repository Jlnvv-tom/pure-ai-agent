# 聊天 Agent 基础能力 v1 设计文档

## 1. 概述

### 1.1 问题/背景

`pure-ai` 是一个全新的 AI 应用项目，当前仅有 `specs/` 规范目录，尚无任何可运行代码。我们需要从零搭建一个最小可用、结构清晰的聊天 Agent 服务，作为后续所有功能（RAG、工具调用、多轮记忆增强、用户体系等）的地基。

v1 的目标不是功能丰富，而是把"对话 + 会话持久化 + 容器化部署"这条主干打通，让项目可以本地跑起来、可以 Docker 一键起、可以被后续迭代持续扩展。

### 1.2 目标

- 搭建一个基于 **FastAPI + LangChain + MongoDB** 的对话服务
- 支持多会话（session）隔离的多轮对话，历史消息持久化到 MongoDB
- 提供 SSE 流式输出与非流式两种调用方式
- 提供会话的创建 / 查询 / 删除能力
- 通过 Docker / docker-compose 一键拉起应用 + MongoDB，开箱即用
- 建立清晰的分层目录结构与配置管理，为后续迭代铺路

### 1.3 非目标（v1 不做）

- 用户认证与多租户隔离（v1 默认单租户，会话以 `session_id` 区分）
- RAG 检索增强、Function Calling / 工具调用、Agent 自主决策
- 向量库、Embedding、知识库
- 消息编辑 / 重新生成 / 分支对话
- 限流、计费、监控告警

以上能力在后续 feature 文档中单独设计。

## 2. 用户场景

### 场景 1: 发起一个新会话并开始聊天

**Given** 服务已通过 docker-compose 启动，LLM API Key 已配置
**When** 客户端调用 `POST /api/sessions` 创建会话，得到 `session_id`，随后调用 `POST /api/sessions/{session_id}/messages`（流式）发送第一条消息"你好"
**Then** 服务返回 SSE 流，逐 token 输出 LLM 回复，回复完成后该轮 user/assistant 消息落库到 MongoDB

### 场景 2: 在已有会话中继续多轮对话

**Given** 会话 `session_id` 已存在且包含若干历史消息
**When** 客户端在同一 `session_id` 下继续发送新消息
**Then** 服务从 MongoDB 加载该会话历史消息，拼接到 LLM 上下文中，生成带上下文记忆的回复，并将新一轮消息追加落库

### 场景 3: 查看与清理会话

**Given** 存在若干历史会话
**When** 客户端调用 `GET /api/sessions/{session_id}/messages` 查看历史，或调用 `DELETE /api/sessions/{session_id}` 删除会话
**Then** 查询接口返回该会话全部消息（按时间正序）；删除接口级联删除该会话及其下所有消息

### 场景 4: 本地一键启动

**Given** 开发者克隆了仓库，配置好 `.env`
**When** 执行 `docker compose up -d`
**Then** 应用容器与 MongoDB 容器同时启动，服务在 `http://localhost:8000` 可访问，`/health` 返回 200，可直接用 `/docs` 调试接口

## 3. 功能需求

### FR-1: 会话管理

- `POST /api/sessions`：创建会话，可选传入 `title`，返回 `session_id`
- `GET /api/sessions/{session_id}`：获取会话元信息
- `DELETE /api/sessions/{session_id}`：删除会话，级联删除其下消息

### FR-2: 消息对话

- `POST /api/sessions/{session_id}/messages`：发送消息并获取回复
  - 请求体字段：`content`（必填）、`stream`（可选，默认 `true`）
  - `stream=true`：返回 `text/event-stream`（SSE），事件类型 `token` / `done` / `error`
  - `stream=false`：返回 JSON，含完整 `reply` 与 `message_id`
- `GET /api/sessions/{session_id}/messages`：分页获取历史消息（正序）

### FR-3: 上下文记忆

- 每次对话前，从 MongoDB 读取该 `session_id` 的历史消息，按角色（user/assistant）拼装为 LangChain 消息列表传入 LLM
- v1 采用"全量历史"策略（受 `MAX_HISTORY_MESSAGES` 上限截断），不做摘要压缩

### FR-4: 持久化

- MongoDB 至少两个集合：`sessions`、`messages`
- 消息记录角色、内容、token 用量（如可获取）、时间戳
- 会话记录标题、创建/更新时间、消息计数

### FR-5: 健康检查与可观测

- `GET /health`：返回应用存活状态与 MongoDB 连通性
- 结构化日志（JSON 格式），记录请求 session_id、耗时、token 用量

### FR-6: 配置管理

- 通过环境变量 / `.env` 配置：LLM Provider、模型名、API Key、MongoDB URI、历史消息上限等
- 所有配置集中在 `app.core.config.Settings`，启动时校验必填项

### FR-7: 容器化

- 提供 `Dockerfile`（多阶段构建，最终镜像精简）
- 提供 `docker-compose.yml`：app + mongo 两个服务，含数据卷与网络
- 提供 `.env.example` 作为配置模板

## 4. 实现方案

### 4.1 技术栈选型

| 层 | 选型 | 说明 |
|----|------|------|
| Web 框架 | FastAPI | 异步、自带 OpenAPI 文档 |
| LLM 编排 | LangChain（`langchain-core` + 对应 provider 包） | 通过 `ChatModel` 抽象，便于切换模型 |
| 数据库 | MongoDB 7.x | 文档型，契合会话/消息结构 |
| MongoDB 驱动 | Motor（async） | 与 FastAPI 异步生态一致 |
| 配置 | pydantic-settings | 类型安全的配置管理 |
| 容器 | Docker + docker-compose | 本地一键起 |

> LangChain 版本选择当前稳定线（0.3+）。LLM Provider 默认兼容 OpenAI 接口（可指向 OpenAI / DeepSeek / 本地 vLLM 等），通过环境变量切换。

### 4.2 目录结构

```
pure-ai/
├── app/
│   ├── __init__.py
│   ├── main.py                  # FastAPI 应用入口、路由挂载、生命周期
│   ├── api/
│   │   ├── __init__.py
│   │   ├── deps.py              # 依赖注入（DB、Agent 等）
│   │   ├── chat.py              # 对话相关路由
│   │   └── session.py           # 会话相关路由
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py            # Settings 配置
│   │   ├── logging.py           # 日志配置
│   │   └── mongo.py             # MongoDB 连接管理（Motor）
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── chat_agent.py        # LangChain 链封装（构建消息、调用 LLM）
│   │   └── prompts.py           # 系统提示词模板
│   ├── models/
│   │   ├── __init__.py
│   │   ├── session.py           # 会话相关 Pydantic schema
│   │   └── message.py           # 消息相关 Pydantic schema
│   ├── repositories/
│   │   ├── __init__.py
│   │   ├── session_repo.py      # sessions 集合 CRUD
│   │   └── message_repo.py      # messages 集合 CRUD
│   └── services/
│       ├── __init__.py
│       ├── session_service.py   # 会话业务逻辑
│       └── chat_service.py      # 对话编排：取历史 -> 调 Agent -> 落库
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   ├── test_session.py
│   └── test_chat.py
├── specs/                       # 已存在
├── .env.example
├── .dockerignore
├── .gitignore
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── pyproject.toml               # 可选：ruff/pytest 等工具配置
└── README.md
```

### 4.3 数据模型（MongoDB）

`sessions` 集合：

```jsonc
{
  "_id": ObjectId,
  "session_id": "uuid-string",      // 业务 ID，对外暴露
  "title": "新对话",                  // 可空，默认占位
  "message_count": 0,
  "created_at": ISODate,
  "updated_at": ISODate
}
```

- 对外暴露 `session_id`（UUID），`_id` 仅内部使用
- 在 `session_id` 上建唯一索引

`messages` 集合：

```jsonc
{
  "_id": ObjectId,
  "message_id": "uuid-string",
  "session_id": "uuid-string",      // 关联会话
  "role": "user" | "assistant",
  "content": "消息内容",
  "tokens": { "prompt": 0, "completion": 0 },  // 可选，尽力填充
  "created_at": ISODate
}
```

- 在 `session_id` 上建索引，在 `(session_id, created_at)` 上建复合索引
- `role` 仅 `user` / `assistant`（v1 不引入 system/tool 角色）

### 4.4 API 设计

#### 会话

```
POST   /api/sessions                       创建会话
GET    /api/sessions/{session_id}          获取会话信息
DELETE /api/sessions/{session_id}          删除会话（级联）
```

#### 对话

```
POST   /api/sessions/{session_id}/messages              发送消息（stream 默认 true）
GET    /api/sessions/{session_id}/messages              历史消息列表（分页）
```

`POST .../messages` 请求体：

```json
{
  "content": "你好",
  "stream": true
}
```

流式响应（SSE）：

```
event: token
data: {"content": "你"}

event: token
data: {"content": "好"}

event: done
data: {"message_id": "...", "tokens": {...}}
```

非流式响应：

```json
{
  "message_id": "...",
  "reply": "你好！有什么可以帮你的吗？",
  "tokens": { "prompt": 12, "completion": 8 }
}
```

错误（SSE 内）：

```
event: error
data: {"message": "LLM 调用失败", "detail": "..."}
```

#### 系统

```
GET /health      健康检查（含 DB 连通性）
GET /            信息接口 / 重定向到 /docs
```

### 4.5 对话编排流程（chat_service）

```
1. 校验 session_id 存在，不存在返回 404
2. 写入 user 消息到 messages 集合，更新 session.message_count / updated_at
3. 从 message_repo 读取该 session 最近 N 条历史（含本轮 user），按时间正序
4. 转换为 LangChain 消息列表（HumanMessage / AIMessage），前置 SystemMessage
5. 调用 ChatModel：
   - stream=true: 逐 chunk 产出，SSE 推送 token，同时累积完整回复
   - stream=false: 一次性获取完整回复
6. 写入 assistant 消息到 messages 集合（含 token 用量），更新 session 计数
7. stream 模式发送 done 事件；非 stream 模式返回 JSON
```

> 写入 user 消息在调用 LLM 之前完成，保证即便 LLM 失败，用户输入也不丢失；assistant 消息在拿到完整回复后写入。

### 4.6 LangChain 集成方式

- 使用 `ChatModel`（如 `ChatOpenAI`），通过 `Settings` 配置 `base_url` / `api_key` / `model`
- 不使用 `ConversationChain`，直接用 LCEL：`model.invoke(messages)` 或 `model.stream(messages)`
- 历史消息从 MongoDB 构造为 `HumanMessage` / `AIMessage` 列表，前面拼一个 `SystemMessage`
- v1 不引入 LangChain 的 memory 抽象，自己用 repository 管理持久化，更可控、更易测试

### 4.7 配置项（.env.example）

```dotenv
# 应用
APP_HOST=0.0.0.0
APP_PORT=8000
APP_ENV=development
LOG_LEVEL=INFO

# MongoDB
MONGO_URI=mongodb://mongo:27017
MONGO_DB_NAME=pure_ai

# LLM
LLM_PROVIDER=openai          # openai 兼容接口
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=sk-xxx
LLM_MODEL=gpt-4o-mini
LLM_TEMPERATURE=0.7
LLM_MAX_TOKENS=1024

# 对话
MAX_HISTORY_MESSAGES=20      # 拼入上下文的最大历史条数
```

### 4.8 Docker 化

`Dockerfile`（多阶段）：

- 阶段 1：基于 `python:3.12-slim`，安装依赖到虚拟环境
- 阶段 2：复制虚拟环境 + 应用代码，非 root 用户运行，暴露 8000

`docker-compose.yml`：

- `app` 服务：构建本地镜像，依赖 `mongo`，注入环境变量，映射端口
- `mongo` 服务：`mongo:7`，持久化卷 `mongo_data`，仅暴露给 app（不对外）
- 健康检查：app 依赖 mongo 的 `mongosh` 健康检查通过后再启动

`.dockerignore`：排除 `.env`、`specs/`、`tests/`、`__pycache__`、`.git` 等。

### 4.9 错误处理

- 全局异常处理器统一返回 `{ "detail": "..." }` 格式
- 会话不存在 → 404
- LLM 调用超时 / 鉴权失败 → 502（对外屏蔽内部细节）
- 请求体校验失败 → 422（FastAPI 默认）
- SSE 流中发生错误 → 发送 `error` 事件后关闭流，已写入的 user 消息保留

## 5. 边界情况

| 场景 | 处理方式 |
|------|---------|
| 会话不存在时发消息 | 返回 404，不创建隐式会话 |
| 历史消息为空（首轮） | 仅传 SystemMessage + 本轮 user |
| 历史超过 `MAX_HISTORY_MESSAGES` | 取最近 N 条，从旧到新拼入 |
| LLM 流式中途断开 | 已累积的部分回复作为 assistant 消息落库（标记 `truncated: true` 可选） |
| 用户发送空 content | 422 校验拒绝 |
| 重复创建相同 title 会话 | 允许，session_id 唯一即可 |
| 删除不存在的会话 | 返回 404 |
| MongoDB 连接失败 | 启动时 fast-fail；运行中重连由 Motor 驱动处理 |
| 并发对同一 session 写消息 | v1 不做强一致锁，依赖写时间戳顺序；后续可加乐观锁 |

## 6. 涉及文件

新增文件（v1 全量）：

```
app/main.py
app/api/deps.py
app/api/chat.py
app/api/session.py
app/core/config.py
app/core/logging.py
app/core/mongo.py
app/agent/chat_agent.py
app/agent/prompts.py
app/models/session.py
app/models/message.py
app/repositories/session_repo.py
app/repositories/message_repo.py
app/services/session_service.py
app/services/chat_service.py
tests/conftest.py
tests/test_session.py
tests/test_chat.py
.env.example
.gitignore
.dockerignore
Dockerfile
docker-compose.yml
requirements.txt
README.md
```

> `specs/` 目录已存在，本设计文档位于 `specs/features/chat-agent-foundation/`。

## 7. 验收标准

1. **可启动**：`docker compose up -d` 成功拉起 app + mongo，`GET /health` 返回 200 且 DB 状态为 ok
2. **会话闭环**：
   - `POST /api/sessions` 返回 `session_id`
   - `GET /api/sessions/{id}` 能查到该会话
   - `DELETE /api/sessions/{id}` 后再查返回 404，其下消息也被清除
3. **流式对话**：`POST .../messages`（stream=true）返回 SSE，能逐 token 收到回复，结束有 `done` 事件，MongoDB 中存在对应 user + assistant 两条消息
4. **非流式对话**：stream=false 返回完整 JSON，含 `reply` 与 `message_id`
5. **多轮记忆**：在同一 session 连续两轮对话，第二轮回复能体现对第一轮内容的理解（人工抽检）
6. **历史查询**：`GET .../messages` 返回该会话全部消息，按时间正序，分页参数生效
7. **配置生效**：修改 `LLM_MODEL` / `MAX_HISTORY_MESSAGES` 后行为相应变化
8. **OpenAPI 文档**：`/docs` 可访问，所有接口参数与响应有清晰描述
9. **测试**：`pytest` 通过，覆盖会话 CRUD 与对话核心流程（可用 mock LLM）
10. **错误处理**：对不存在的 session 发消息返回 404；LLM 异常时流式返回 error 事件、非流式返回 502

## 8. 后续迭代方向（备忘）

- v1.x：用户认证 + 会话归属
- v2：RAG（向量库 + 检索）
- v2：Function Calling / 工具调用 / ReAct Agent
- v2：对话摘要压缩长上下文
- v2：消息重新生成、编辑、分支
- v3：多模型路由、限流、用量计费、可观测（Prometheus / tracing）
