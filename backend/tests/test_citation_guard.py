import unittest

from rag.citation_guard import quoted_text_is_supported


class QuotedTextSupportTests(unittest.TestCase):
    def setUp(self):
        self.sources = [{
            "text": "Article 21: No person shall be deprived of his life or personal liberty except according to procedure established by law."
        }]

    def test_accepts_exact_straight_or_curly_quotes(self):
        answers = (
            'Article 21 says "No person shall be deprived of his life or personal liberty except according to procedure established by law."',
            "Article 21 says “No person shall be deprived of his life or personal liberty except according to procedure established by law.”",
            '"No person shall be deprived of his life or personal liberty except according to\nprocedure established by law."',
        )
        for answer in answers:
            with self.subTest(answer=answer):
                self.assertTrue(quoted_text_is_supported(answer, self.sources))

    def test_rejects_unsupported_constitutional_quotation(self):
        answer = 'Article 21 states: "The State shall not make any law which abrogates or subverts any fundamental rights."'

        self.assertFalse(quoted_text_is_supported(answer, self.sources))

    def test_does_not_reject_answers_without_quotes(self):
        self.assertTrue(quoted_text_is_supported("Article 21 protects life and personal liberty.", self.sources))


if __name__ == "__main__":
    unittest.main()
