from .base import Provider, GenerationError
from .codex import CodexProvider

PROVIDERS = {"codex": CodexProvider}


def get_provider(name: str, **kwargs) -> Provider:
    try:
        return PROVIDERS[name](**kwargs)
    except KeyError:
        raise GenerationError(f"unknown provider {name!r}; available: {sorted(PROVIDERS)}")
