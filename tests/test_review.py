import json
import unittest
from types import SimpleNamespace
from app.evaluation import independent_review, reviewer_prompts


class ReviewTests(unittest.TestCase):
    def test_source_in_actual_review_and_visible_prompt(self):
        contract = SimpleNamespace(objective="核验", acceptance_criteria=["忠于来源"], source_ref="local", source_sha256="digest")
        class Reviewer:
            def ask(self, system, user, **kwargs):
                self.user = json.loads(user)
                return SimpleNamespace(text='{"verdict":"PASS","feedback":"ok"}')
        reviewer = Reviewer()
        checks = [{"passed": True}]
        independent_review(reviewer, contract, "文章", checks, "真实数据42")
        _, visible = reviewer_prompts(contract, "文章", checks, "真实数据42")
        self.assertEqual(reviewer.user, json.loads(visible))
        self.assertEqual(reviewer.user["source_text"], "真实数据42")
        result, call = independent_review(reviewer, contract, "文章", checks)
        self.assertEqual(result.verdict, "UNKNOWN")
        self.assertIsNone(call)

if __name__ == "__main__":
    unittest.main()
