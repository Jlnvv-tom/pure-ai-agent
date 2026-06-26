"""LangChain ChatModel 封装。

v1 使用 OpenAI 兼容接口（ChatOpenAI），通过 Settings 配置 base_url / api_key / model。
不使用 ConversationChain 与 memory 抽象，直接用 LCEL：
  - 流式：model.stream(messages)
  - 非流式：model.invoke(messages)
"""

from typing import Iterator, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage, SystemMessage

from app.agent.prompts import get_system_prompt
from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.message import Role

logger = get_logger("agent")

# 角色 -> LangChain 消息类型
_ROLE_TO_MSG = {
    "user": HumanMessage,
    "assistant": AIMessage,
}


class ChatAgent:
    """对话 Agent：负责构建消息列表与调用 LLM。"""

    def __init__(self, model: Optional[BaseChatModel] = None):
        self._model = model or self._build_default_model()

    @staticmethod
    def _build_default_model() -> BaseChatModel:
        settings = get_settings()
        provider = settings.llm_provider.lower()
        if provider == "openai":
            # 延迟导入，避免未安装 langchain-openai 时影响其它路径
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                model=settings.llm_model,
                api_key=settings.llm_api_key,
                base_url=settings.llm_base_url,
                temperature=settings.llm_temperature,
                max_tokens=settings.llm_max_tokens,
                timeout=settings.llm_request_timeout,
                streaming=True,
            )
        raise ValueError(f"不支持的 LLM_PROVIDER: {provider}（v1 仅支持 openai 兼容接口）")

    def build_messages(self, history: list[dict], system_prompt: str = "") -> list[BaseMessage]:
        """将历史消息（dict）转换为 LangChain 消息列表，前置 SystemMessage。

        history 中每条 dict 需含 role / content。
        """
        messages: list[BaseMessage] = [SystemMessage(content=get_system_prompt(system_prompt))]
        for item in history:
            role: Role = item["role"]
            content: str = item["content"]
            msg_cls = _ROLE_TO_MSG.get(role)
            if msg_cls is None:
                continue
            messages.append(msg_cls(content=content))
        return messages

    def invoke(self, messages: list[BaseMessage]) -> tuple[str, Optional[dict]]:
        """非流式调用，返回 (完整回复, token 用量)。"""
        result: AIMessage = self._model.invoke(messages)
        return result.content, _extract_usage(result)

    def stream(self, messages: list[BaseMessage]) -> Iterator[AIMessageChunk]:
        """流式调用，逐 chunk 产出。"""
        yield from self._model.stream(messages)


def _extract_usage(msg: AIMessage) -> Optional[dict]:
    """尽力从响应中提取 token 用量（不同 provider 字段位置不一）。"""
    meta = getattr(msg, "usage_metadata", None) or {}
    if meta:
        return {
            "prompt": int(meta.get("input_tokens", 0)),
            "completion": int(meta.get("output_tokens", 0)),
        }
    # 部分实现放在 response_metadata.token_usage
    resp_meta = getattr(msg, "response_metadata", {}) or {}
    usage = resp_meta.get("token_usage") or resp_meta.get("usage") or {}
    if usage:
        return {
            "prompt": int(usage.get("prompt_tokens", usage.get("input_tokens", 0))),
            "completion": int(usage.get("completion_tokens", usage.get("output_tokens", 0))),
        }
    return None
