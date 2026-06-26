"""系统提示词模板。"""

DEFAULT_SYSTEM_PROMPT = (
    "你是一个乐于助人的 AI 助手。请根据用户的问题与上下文历史，给出准确、简洁、有用的回答。"
)


def get_system_prompt(override: str = "") -> str:
    return override.strip() or DEFAULT_SYSTEM_PROMPT
