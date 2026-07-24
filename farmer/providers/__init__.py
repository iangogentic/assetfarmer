"""Provider registry + selection.

`get_provider(name)` constructs a provider, raising ProviderUnavailable AT
SELECTION TIME if its prerequisites are missing (script/CLI/API key). Never
mid-pipeline: a returned instance is usable.

`get_provider("auto")` walks the fallback chain codex -> gemini -> openai ->
fal and returns the first available, or raises ProviderUnavailable listing why
each one was skipped.
"""

from .base import Provider, GenerationError, ProviderUnavailable
from .codex import CodexProvider
from .gemini import GeminiProvider
from .openai_api import OpenAIProvider
from .fal import FalProvider

PROVIDERS = {
    "codex": CodexProvider,
    "gemini": GeminiProvider,
    "openai": OpenAIProvider,
    "fal": FalProvider,
}

AUTO_CHAIN = ("codex", "gemini", "openai", "fal")


def get_provider(name: str = "auto", **kwargs) -> Provider:
    if name == "auto":
        reasons = []
        for candidate in AUTO_CHAIN:
            try:
                provider = PROVIDERS[candidate](**kwargs)
                if reasons:
                    print(f"[providers] auto: using {candidate!r} "
                          f"(skipped: {'; '.join(reasons)})")
                return provider
            except ProviderUnavailable as exc:
                reasons.append(str(exc))
        raise ProviderUnavailable(
            "no provider available. Tried, in order:\n  - " + "\n  - ".join(reasons))
    try:
        cls = PROVIDERS[name]
    except KeyError:
        raise GenerationError(
            f"unknown provider {name!r}; available: {sorted(PROVIDERS)} or 'auto'")
    return cls(**kwargs)
