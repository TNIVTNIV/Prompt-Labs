"""Fast checks without installing the desktop application or creating a database."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import engine
import prefetch
import retrieval

SAMPLE = ROOT / "examples/lessons.md"


class SearchTest(unittest.TestCase):
    def test_submit_finds_column_lesson(self):
        message = prefetch.lookup(SAMPLE, "После импорта CSV проверь заголовки таблицы")
        self.assertIn('"id":"L001"', message)
        self.assertNotIn('"id":"L003"', message)
        self.assertLessEqual(len(message), prefetch.LIMIT)

    def test_prompt_is_not_echoed(self):
        value = "EXAMPLE_SECRET_DO_NOT_SEND"
        message = prefetch.lookup(SAMPLE, "Заголовки таблицы\npassword: " + value)
        self.assertNotIn(value, message)

    def test_empty_query_never_lists_the_catalogue(self):
        for prompt in ("", "LAB RO", "https://example.com/"):
            with self.subTest(prompt=prompt):
                self.assertNotIn('"id":', prefetch.lookup(SAMPLE, prompt))

    def test_obsolete_is_opt_in(self):
        items = engine.parse(SAMPLE.read_text(encoding="utf-8"))
        self.assertEqual(retrieval.search(items, "L003")["matches"], [])
        self.assertEqual(retrieval.search(items, "L003", include_obsolete=True)["matches"][0]["id"], "L003")

    def test_ambiguous_numbers_rejected(self):
        data = SAMPLE.read_text(encoding="utf-8").replace("L002", "L001")
        with self.assertRaises(ValueError):
            engine.parse(data)


if __name__ == "__main__":
    unittest.main()
