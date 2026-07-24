from typing import Any

from langchain.chat_models import init_chat_model

from domain.enums import AIProvider
from domain.models import AIAnalysisModelConfig


MODEL_PROVIDERS = {
    AIProvider.OPENAI.value: "openai",
    AIProvider.GOOGLE.value: "google_genai",
    AIProvider.ANTHROPIC.value: "anthropic",
    AIProvider.OLLAMA.value: "ollama",
}

OLLAMA_CLOUD_BASE_URL = "https://ollama.com"


def build_ai_analysis_model(
    model_config: AIAnalysisModelConfig,
    **kwargs: Any,
):
    try:
        model_provider = MODEL_PROVIDERS[model_config.organization]
    except KeyError as exc:
        supported = ", ".join(MODEL_PROVIDERS)
        raise ValueError(
            f"Unsupported provider `{model_config.organization}`. "
            f"Supported providers: {supported}."
        ) from exc

    options = {"temperature": 0, **kwargs}
    if model_config.api_key and model_provider == "ollama":
        options["base_url"] = OLLAMA_CLOUD_BASE_URL
        options["client_kwargs"] = {
            "headers": {"Authorization": f"Bearer {model_config.api_key}"}
        }
    elif model_config.api_key:
        options["api_key"] = model_config.api_key

    return init_chat_model(
        model=model_config.model,
        model_provider=model_provider,
        **options,
    )
