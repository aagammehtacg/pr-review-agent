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
        api_version: str = "2024-02-01",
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

        try:
            client = self._get_client()
            response = client.chat.completions.create(
                model=self._deployment,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are an expert .NET/C# code reviewer. Provide concise, "
                            "actionable feedback with severity and suggested fixes."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                max_tokens=1800,
                top_p=0.95,
            )
            return response.choices[0].message.content.strip()
        except Exception as exc:
            return f"## ⚠️ Review failed for `{file_path}`\nError: {exc}"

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
