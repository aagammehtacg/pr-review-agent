import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from review_prompt import DOTNET_REVIEW_PROMPT


class ReviewPromptTests(unittest.TestCase):
    def test_prompt_covers_oop_and_net_standards(self):
        prompt = DOTNET_REVIEW_PROMPT.lower()

        self.assertIn("object-oriented programming", prompt)
        self.assertIn("oops", prompt)
        self.assertIn("asp.net core", prompt)
        self.assertIn("coding standards", prompt)
        self.assertIn("security", prompt)


if __name__ == "__main__":
    unittest.main()
