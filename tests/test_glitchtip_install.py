"""Regression coverage for GlitchTip installer resilience and strict uploads."""
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/play_auto.yml"


class GlitchTipInstallTest(unittest.TestCase):
    def test_installer_retries_and_has_cargo_fallback(self):
        source = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("for attempt in 1 2 3; do", source)
        self.assertIn("--retry-all-errors", source)
        self.assertIn('timeout 120 sh "$installer"', source)
        self.assertIn("cargo install glitchtip-cli --version 1.0.0 --locked", source)
        self.assertNotIn("curl -fsSL https://glitchtip.com/install.sh | sh", source)

    def test_symbol_upload_remains_required(self):
        source = WORKFLOW.read_text(encoding="utf-8")
        step = source.split("- name: Sentry / GlitchTip upload", 1)[1]
        step = step.split("- name: Download bundletool", 1)[0]
        self.assertNotIn("continue-on-error", step)
        self.assertIn("Assembly completed.", step)
        self.assertIn("Assembly did not complete within timeout.", step)
        self.assertIn("exit 1", step)


if __name__ == "__main__":
    unittest.main()
