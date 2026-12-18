"""Selection of the language model provider from settings."""

from openai import AsyncAzureOpenAI, AsyncOpenAI

from copilot.llm.base import LlmConfigurationError, LlmProvider
from copilot.llm.openai_provider import OpenAiChatProvider
from copilot.settings import CopilotSettings

_SDK_RETRIES = 2


def build_llm_provider(settings: CopilotSettings) -> LlmProvider | None:
    """Return the configured provider, or None in offline mode.

    Raises:
        LlmConfigurationError: If a provider is selected but a setting it
            needs is missing. Failing at start-up is better than failing on
            the first user request.
    """
    if settings.llm_provider == "offline":
        return None
    api_key = settings.llm_api_key.get_secret_value()
    if not api_key:
        raise LlmConfigurationError("LLM_API_KEY is required when LLM_PROVIDER is not 'offline'")
    if not settings.llm_model:
        raise LlmConfigurationError(
            "LLM_MODEL is required: the model name, or the deployment name on Azure"
        )
    client: AsyncOpenAI | AsyncAzureOpenAI
    if settings.llm_provider == "azure":
        if not settings.azure_openai_endpoint:
            raise LlmConfigurationError("AZURE_OPENAI_ENDPOINT is required for LLM_PROVIDER=azure")
        client = AsyncAzureOpenAI(
            azure_endpoint=settings.azure_openai_endpoint,
            api_key=api_key,
            api_version=settings.azure_openai_api_version,
            timeout=settings.llm_timeout_seconds,
            max_retries=_SDK_RETRIES,
        )
    else:
        client = AsyncOpenAI(
            api_key=api_key,
            base_url=settings.llm_base_url or None,
            timeout=settings.llm_timeout_seconds,
            max_retries=_SDK_RETRIES,
        )
    return OpenAiChatProvider(
        client,
        name=settings.llm_provider,
        model=settings.llm_model,
        temperature=settings.llm_temperature,
    )
