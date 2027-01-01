import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
NAMES = ("play_auto.yml", "debug_create_app.yml", "debug_build_release_reusable.yml")


def workflow(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def step_script(text, name):
    block = re.search(
        rf"(?m)^      - name: {re.escape(name)}\n([\s\S]*?)(?=^      - |\Z)", text
    ).group(1)
    body = block.split("        run: |\n", 1)[1]
    return "\n".join(line[10:] for line in body.splitlines() if not line or line.startswith("          "))


class FlutterCiCachePolicyTests(unittest.TestCase):
    def test_latest_stable_sdk_only_cache(self):
        for name in NAMES:
            with self.subTest(name=name):
                text = workflow(name)
                setup = text.split("uses: subosito/flutter-action@v2", 1)[1].split("\n\n", 1)[0]
                self.assertIn("channel: stable", setup)
                if name == "debug_create_app.yml":
                    self.assertIn("cache: ${{ steps.target.outputs.owner == 'Persie0' }}", setup)
                else:
                    self.assertIn("cache: true", setup)
                self.assertIn("pub-cache: false", setup)
                self.assertNotIn("flutter-version", setup)

    def test_shared_gradle_cache_and_no_old_heap_override(self):
        for name in NAMES:
            with self.subTest(name=name):
                text = workflow(name)
                self.assertIn("gradle/actions/setup-gradle@v6", text)
                self.assertIn("cache-cleanup: always", text)
                self.assertIn("caches/build-cache-1", text)
                self.assertNotIn("uses: actions/cache@v6", text)
                self.assertNotIn("-Xmx13g", text)
                self.assertNotIn("org.gradle.workers.max=1", text)
        self.assertIn("cache-disabled: ${{ steps.target.outputs.owner != 'Persie0' }}", workflow("debug_create_app.yml"))

    def test_memory_step_is_idempotent_and_preserves_unrelated_settings(self):
        for name in NAMES:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "android").mkdir()
                props = root / "android/gradle.properties"
                props.write_text(
                    "# custom settings\nandroid.useAndroidX=true\nandroid.enableR8.fullMode=true\n"
                    " org.gradle.jvmargs = -Xmx13g\norg.gradle.workers.max=1\n"
                    "org.gradle.parallel=false\norg.gradle.caching=false\n"
                    "kotlin.daemon.jvmargs=-Xmx4g\nandroid.r8.jvmargs=-Xmx6g\nlast.setting=preserve"
                )
                env = dict(os.environ, PROJECT_ROOT=str(root), GRADLE_HEAP="6g")
                script = step_script(workflow(name), "Configure Gradle memory")
                subprocess.run(["bash", "-c", script], cwd=root, env=env, check=True)
                first = props.read_text()
                subprocess.run(["bash", "-c", script], cwd=root, env=env, check=True)
                self.assertEqual(first, props.read_text())
                self.assertIn("org.gradle.jvmargs=-Xmx6g", first)
                self.assertIn("org.gradle.parallel=true", first)
                self.assertIn("org.gradle.caching=true", first)
                self.assertNotIn("workers.max", first)
                self.assertNotIn("android.r8.jvmargs", first)
                self.assertIn("android.useAndroidX=true", first)
                self.assertIn("android.enableR8.fullMode=true", first)
                self.assertIn("last.setting=preserve\norg.gradle.jvmargs=", first)

    def test_appodeal_upgrade_opt_in_ordinary_get_and_no_duplicate_resolution(self):
        for name in NAMES:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                text = workflow(name)
                self.assertRegex(text, r"(?m)^      upgrade_appodeal:\n(?:        .*\n)*?        default: false$")
                script = step_script(text, "Resolve Flutter dependencies")
                root = Path(folder)
                flutter = root / "flutter"
                flutter.write_text('#!/bin/bash\nprintf "%s\\n" "$*" >> "$CALLS"\n')
                flutter.chmod(0o755)
                calls = root / "calls"
                for optin, dependency, expected in (
                    ("false", True, "pub get"),
                    ("true", True, "pub upgrade stack_appodeal_flutter"),
                    ("true", False, "pub get"),
                    ("", True, "pub get"),
                ):
                    calls.write_text("")
                    (root / "pubspec.yaml").write_text(
                        "dependencies:\n  stack_appodeal_flutter: any\n" if dependency else "dependencies: {}\n"
                    )
                    env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}", PROJECT_ROOT=str(root),
                               UPGRADE_APPODEAL=optin, CALLS=str(calls))
                    subprocess.run(["bash", "-c", script], cwd=root, env=env, check=True)
                    self.assertEqual(calls.read_text().strip(), expected)
                self.assertEqual(text.count("flutter pub get"), 1)
                self.assertEqual(text.count("flutter pub upgrade stack_appodeal_flutter"), 1)


if __name__ == "__main__":
    unittest.main()
