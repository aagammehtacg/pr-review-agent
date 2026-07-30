"""
azure_openai_client.py — Azure OpenAI / OpenAI-compatible chat-completions client.
"""

from __future__ import annotations

from typing import Any

from openai import AzureOpenAI

from review_prompt import DOTNET_REVIEW_PROMPT


class AzureOpenAIReviewer:
    """Sends code to Azure OpenAI using the official OpenAI SDK client."""

    def __init__(
        self,
        api_key: str,
        endpoint: str,
        deployment: str,
        api_version: str = "2024-12-01-preview",
        max_file_chars: int = 28_000,
    ) -> None:
        if not api_key:
            raise ValueError("AZURE_OPENAI_API_KEY is not set.")
        if not endpoint:
            raise ValueError("AZURE_OPENAI_ENDPOINT is not set.")
        if not deployment:
            raise ValueError("AZURE_OPENAI_DEPLOYMENT is not set.")

        self._api_key = api_key
        self._endpoint = endpoint.rstrip("/")
        self._deployment = deployment
        self._api_version = api_version
        self._max_file_chars = max_file_chars
        self._client: Any | None = None

    def review_file(self, file_path: str, file_content: str) -> str:
        """Review a single file and return a markdown-formatted review."""
        content = self._truncate_if_needed(file_content)
        prompt = DOTNET_REVIEW_PROMPT.format(
            file_path=file_path,
            file_content=content,
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "You are an expert .NET/C# code reviewer. Provide concise, "
                    "actionable feedback with severity and suggested fixes."
                ),
            },
            {"role": "user", "content": prompt},
        ]

        try:
            client = self._get_client()
            return self._create_completion(client, messages)
        except Exception as exc:
            return f"## Review failed for `{file_path}`\nError: {exc}"

    def _create_completion(self, client: Any, messages: list) -> str:
        """
        Try different parameter combinations to support any model variant.

        - Newer / reasoning models (o1, o3, gpt-5 family):
            require max_completion_tokens, reject temperature/top_p
        - Standard models (gpt-4o, gpt-4.1-mini, gpt-4.1-nano, Phi-4 …):
            use max_tokens, accept temperature/top_p
        """
        # Token-limit param: try newest first, then legacy, then none
        token_options = [
            {"max_completion_tokens": 1800},
            {"max_tokens": 1800},
            {},
        ]
        # Sampling params: reasoning models reject these
        sampling_options = [
            {"temperature": 0.2, "top_p": 0.95},
            {},
        ]

        last_exc: Exception | None = None
        for tok in token_options:
            for samp in sampling_options:
                try:
                    response = client.chat.completions.create(
                        model=self._deployment,
                        messages=messages,
                        **tok,
                        **samp,
                    )
                    return response.choices[0].message.content.strip()
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    err_msg = str(exc).lower()
                    # Only retry on parameter-related errors
                    param_error_keywords = (
                        "unsupported parameter",
                        "unexpected keyword argument",
                        "invalid_request_error",
                        "not supported with this model",
                    )
                    if not any(kw in err_msg for kw in param_error_keywords):
                        raise  # non-param error — surface immediately
        raise last_exc  # type: ignore[misc]

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = AzureOpenAI(
                api_key=self._api_key,
                api_version=self._api_version,
                azure_endpoint=self._endpoint,
            )
        return self._client

    def _truncate_if_needed(self, content: str) -> str:
        if len(content) > self._max_file_chars:
            return content[: self._max_file_chars] + "\n\n... [truncated — file too large]"
        return content
