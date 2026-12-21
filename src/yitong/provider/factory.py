"""按配置创建聊天模型：业务代码不直接依赖具体供应商。"""

from langchain_core.language_models import BaseChatModel

from yitong.config import settings
from yitong.provider.schema import ModelConfig


def create_chat_model(
    config: ModelConfig,
    max_tokens: int | None = None,
    thinking: bool | None = None,
    reasoning_effort: str | None = None,
) -> BaseChatModel:
    """返回一个 LangChain 聊天模型。

    ollama 走本地；其余（openai / deepseek / qwen / zhipu / kimi）都按
    OpenAI 兼容协议处理，区别只在于 base_url 和 api_key。
    thinking / reasoning_effort 目前只对 DeepSeek 和 Ollama 显式生效。
    """
    temperature = config.temperature if config.temperature is not None else settings.temperature

    if config.provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=config.model,
            base_url=config.base_url or settings.ollama_base_url,
            temperature=temperature,
            num_ctx=settings.ollama_num_ctx,
            reasoning=thinking if thinking is not None else settings.ollama_reasoning,
            num_predict=max_tokens,
        )

    from langchain_openai import ChatOpenAI

    if not config.api_key:
        raise ValueError("云端模型缺少 API Key")

    extra: dict = {}
    if config.provider == "deepseek" and thinking is not None:
        # DeepSeek 的思考开关放在 extra_body，reasoning_effort 控制强度
        extra["extra_body"] = {
            "thinking": {"type": "enabled" if thinking else "disabled"}
        }
        if thinking and reasoning_effort:
            extra["reasoning_effort"] = reasoning_effort

    return ChatOpenAI(
        model=config.model,
        base_url=config.base_url or settings.openai_base_url,
        api_key=config.api_key,
        temperature=temperature,
        timeout=settings.request_timeout,
        max_retries=settings.max_retries,
        max_tokens=max_tokens,
        **extra,
    )
