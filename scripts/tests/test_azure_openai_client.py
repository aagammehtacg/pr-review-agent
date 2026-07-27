import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from azure_openai_client import AzureOpenAIReviewer


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class AzureOpenAIReviewerTests(unittest.TestCase):
    def test_review_file_returns_message_content(self):
        reviewer = AzureOpenAIReviewer(
            api_key="test-key",
            endpoint="https://example.openai.azure.com",
            deployment="test-deployment",
            api_version="2024-02-01",
        )

        payload = {"choices": [{"message": {"content": "review ok"}}]}
        with patch("azure_openai_client.requests.post", return_value=FakeResponse(payload)) as mock_post:
            review = reviewer.review_file("src/Foo.cs", "class Foo { }")

        self.assertEqual(review, "review ok")
        self.assertEqual(mock_post.call_args.kwargs["headers"]["api-key"], "test-key")


if __name__ == "__main__":
    unittest.main()
