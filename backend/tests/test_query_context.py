import unittest
from types import SimpleNamespace

from rag.query_context import extract_latest_user_turn


class ExtractLatestUserTurnTests(unittest.TestCase):
    def test_ignores_messages_after_latest_user_turn(self):
        messages = [
            SimpleNamespace(role="user", content="My landlord kept my deposit."),
            SimpleNamespace(role="assistant", content="What state are you in?"),
            SimpleNamespace(role="user", content="What should I do next?"),
            SimpleNamespace(role="assistant", content="A stale later reply."),
        ]

        current, prior, conversation = extract_latest_user_turn(messages)

        self.assertEqual(current, "What should I do next?")
        self.assertEqual(prior, ["My landlord kept my deposit."])
        self.assertEqual(conversation[-1], {
            "role": "user",
            "content": "What should I do next?",
        })
        self.assertNotIn("A stale later reply.", [item["content"] for item in conversation])

    def test_returns_empty_context_when_no_user_message_exists(self):
        messages = [SimpleNamespace(role="assistant", content="Hello")]

        self.assertEqual(extract_latest_user_turn(messages), (None, [], []))

    def test_limits_history_to_twenty_messages_and_three_prior_user_turns(self):
        messages = []
        for number in range(13):
            messages.extend([
                SimpleNamespace(role="user", content=f"Question {number}"),
                SimpleNamespace(role="assistant", content=f"Answer {number}"),
            ])

        current, prior, conversation = extract_latest_user_turn(messages)

        self.assertEqual(current, "Question 12")
        self.assertEqual(prior, ["Question 9", "Question 10", "Question 11"])
        self.assertEqual(len(conversation), 20)
        self.assertEqual(conversation[-1]["content"], "Question 12")


if __name__ == "__main__":
    unittest.main()
