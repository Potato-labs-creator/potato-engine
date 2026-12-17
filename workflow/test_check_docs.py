import shutil
import tempfile
import unittest
from pathlib import Path

from check_docs import STATE_LIMIT, check

TEMPLATES = Path(__file__).resolve().parent / "templates"


class CheckDocsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        shutil.copytree(TEMPLATES, self.root, dirs_exist_ok=True)
        self.addCleanup(shutil.rmtree, self.root)

    def test_templates_pass(self):
        self.assertEqual(check(self.root), [])

    def test_missing_required_file(self):
        (self.root / "AGENTS.md").unlink()
        self.assertEqual(check(self.root), ["missing AGENTS.md"])

    def test_state_too_long(self):
        (self.root / "docs/STATE.md").write_text("x" * (STATE_LIMIT + 1), encoding="utf-8")
        self.assertIn("limit", check(self.root)[0])

    def test_unknown_and_duplicate_status(self):
        card = self.root / "docs/WORK/02-bad.md"
        card.write_text("<!-- work-step id=a status=done -->\n<!-- work-step id=a status=planned -->\n", encoding="utf-8")
        problems = check(self.root)
        self.assertIn("02-bad.md: step a has unknown status done", problems)
        self.assertIn("02-bad.md: duplicate step a", problems)


if __name__ == "__main__":
    unittest.main()
