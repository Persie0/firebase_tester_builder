import os
import subprocess
import tempfile
import unittest

import yaml
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "play_auto.yml"


class PlayAutoSupportedAppsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_audiobooster_is_not_selectable(self):
        self.assertNotIn("          - Audiobooster\n", self.text)

    def test_imagepdfscaler_is_selectable(self):
        self.assertIn("          - ImagePdfScaler\n", self.text)

    def test_alarmchallenges_builds_without_play_publishing(self):
        workflow = yaml.load(self.text, Loader=yaml.BaseLoader)
        self.assertIn("alarmchallenges", workflow["on"]["workflow_dispatch"]["inputs"]["app"]["options"])
        steps = {step.get("name"): step for step in workflow["jobs"]["build"]["steps"]}
        for name in ("Resolve next Play versionCode", "Upload Android release to Play Store"):
            self.assertEqual(steps[name]["if"], "inputs.app != 'alarmchallenges'")
        step = steps["Configure AlarmChallenges artifact build"]
        self.assertEqual(step["if"], "inputs.app == 'alarmchallenges'")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pubspec.yaml").write_text("name: alarmchallenges\nversion: 0.2.0+2\n")
            env = dict(os.environ, GITHUB_ENV=str(root / "env"), GITHUB_STEP_SUMMARY=str(root / "summary"))
            subprocess.run(["bash", "-c", step["run"]], cwd=root, env=env, check=True)
            settings = (root / "env").read_text()
            self.assertIn("BUILD_NAME=0.2.0\nBUILD_NUMBER=2\n", settings)
            self.assertIn("KEY_ALIAS=androiddebugkey\n", settings)

    def test_selected_app_uses_generic_repository_checkout(self):
        # Uniminder is deliberately sourced from Persie0/student.
        self.assertIn("inputs.app == 'uniminder' && 'Persie0/student'", self.text)
        self.assertIn("format('Persie0/{0}', inputs.app)", self.text)


if __name__ == "__main__":
    unittest.main()
