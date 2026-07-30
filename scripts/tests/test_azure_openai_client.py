import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from azure_openai_client import AzureOpenAIReviewer


class AzureOpenAIReviewerTests(unittest.TestCase):
    def test_review_file_returns_message_content(self):
        reviewer = AzureOpenAIReviewer(
            api_key="test-key",
            endpoint="https://example.openai.azure.com",
            deployment="test-deployment",
            api_version="2024-02-01",
        )

        fake_response = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="review ok"))]
        )
        fake_create = Mock(return_value=fake_response)
        reviewer._client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
        )

        review = reviewer.review_file("src/Foo.cs", "class Foo { }")

        self.assertEqual(review, "review ok")
        self.assertEqual(fake_create.call_args.kwargs["model"], "test-deployment")


if __name__ == "__main__":
    unittest.main()
