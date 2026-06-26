# pure-ai

基于 **LangChain + FastAPI + MongoDB** 的最小可用聊天 Agent 服务。

## 特性

- 多会话隔离的多轮对话，历史消息持久化到 MongoDB
- SSE 流式输出 + 非流式两种调用方式
- 会话的创建 / 查询 / 删除
- Docker / docker-compose 一键拉起应用 + MongoDB

## 快速开始

### 1. 准备配置

```bash
cp .env.example .env
# 编辑 .env，填入 LLM_API_KEY 等
```

### 2. Docker 一键启动

```bash
docker compose up -d
```

启动后：

- 服务地址：http://localhost:8000
- API 文档：http://localhost:8000/docs
- 健康检查：http://localhost:8000/health

### 3. 本地开发（不用 Docker）

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 需要本地 MongoDB，或在 .env 中指向远程实例
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## API 速览

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/sessions` | 创建会话 |
| GET | `/api/sessions/{session_id}` | 获取会话信息 |
| DELETE | `/api/sessions/{session_id}` | 删除会话（级联消息） |
| POST | `/api/sessions/{session_id}/messages` | 发送消息（`stream` 默认 true） |
| GET | `/api/sessions/{session_id}/messages` | 历史消息列表（分页） |
| GET | `/health` | 健康检查 |

### 发起对话（流式）

```bash
curl -N -X POST http://localhost:8000/api/sessions/<session_id>/messages \
  -H "Content-Type: application/json" \
  -d '{"content": "你好", "stream": true}'
```

返回 SSE 流，事件类型 `token` / `done` / `error`。

## 测试

```bash
pytest
```

## 目录结构

```
app/
├── api/           # 路由层
├── core/          # 配置、日志、MongoDB 连接
├── agent/         # LangChain 封装
├── models/        # Pydantic schema
├── repositories/  # MongoDB CRUD
└── services/      # 业务编排
```

设计文档见 `specs/features/`。
