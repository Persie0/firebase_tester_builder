import unittest
from pathlib import Path

class SegmaDispatchTest(unittest.TestCase):
    def test_native_dispatch_isolated(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/play_kotlin_auto.yml").read_text()
        self.assertIn("          - sam3app\n", workflow)
        self.assertIn("if: inputs.app != 'sam3app'", workflow)
        self.assertIn("if: inputs.app == 'sam3app'", workflow)
        self.assertIn("--repo perzis/sam3app", workflow)
        self.assertIn('-f publish_to_play="$PUBLISH"', workflow)
        self.assertIn('-f play_track="$TRACK"', workflow)

if __name__ == "__main__":
    unittest.main()
