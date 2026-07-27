"""Legacy module retained as a no-op shim for compatibility."""


class GeminiReviewer:
    """Deprecated placeholder kept to avoid import failures in older integrations."""

    def __init__(self, *args, **kwargs):
        raise RuntimeError(
            "GeminiReviewer is no longer supported. Use AzureOpenAIReviewer instead."
        )
