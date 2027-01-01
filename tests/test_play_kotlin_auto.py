import json
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

import yaml


REPO_ROOT = Path(__file__).resolve().parents[1]
KOTLIN_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "play_kotlin_auto.yml"
FLUTTER_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "play_auto.yml"


class KotlinPlayAutoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kotlin = KOTLIN_WORKFLOW.read_text(encoding="utf-8")
        cls.flutter = FLUTTER_WORKFLOW.read_text(encoding="utf-8")

    def test_audiobooster_is_only_in_kotlin_release_workflow(self):
        self.assertIn("          - Audiobooster\n", self.kotlin)
        self.assertNotIn("          - Audiobooster\n", self.flutter)

    def test_fake_gps_detector_is_routed_to_kotlin(self):
        self.assertIn("          - fake_gps_detector\n", self.kotlin)
        self.assertNotIn("          - fake_gps_detector\n", self.flutter)

    def test_video_upscaler_is_native_kotlin_release_target(self):
        self.assertIn("          - video_upscaler_android\n", self.kotlin)
        self.assertNotIn("          - video_upscaler_android\n", self.flutter)
        self.assertIn('"video_upscaler_android": (', self.kotlin)
        self.assertIn('"24", "video_upscaler"', self.kotlin)
        self.assertIn("at.persie0.VideoUpscaler", self.kotlin)

    def test_video_upscaler_reuses_private_audiobooster_keystore(self):
        self.assertIn("Checkout Audiobooster signing identity", self.kotlin)
        self.assertIn("repository: 'Persie0/Audiobooster'", self.kotlin)
        self.assertIn("app/key.jks", self.kotlin)
        self.assertIn("key.properties", self.kotlin)
        self.assertIn("find .audiobooster-signing/app", self.kotlin)
        self.assertIn("-name '*.jks'", self.kotlin)
        self.assertIn("-exec cp -t app/ -- {} +", self.kotlin)
        self.assertIn("cp .audiobooster-signing/key.properties key.properties", self.kotlin)
        self.assertIn("rm -rf .audiobooster-signing", self.kotlin)
        self.assertIn("keytool -list -keystore", self.kotlin)
        self.assertIn("secrets.STORE_PASSWORD", self.kotlin)
        self.assertIn("secrets.KEY_PASSWORD", self.kotlin)
        self.assertLess(
            self.kotlin.index("Install Video Upscaler upload signing files"),
            self.kotlin.index("Configure keystore"),
        )

    def test_project_directory_detection_is_shared(self):
        self.assertIn("--mode native-kotlin", self.kotlin)
        self.assertIn("detect_android_project.py", self.kotlin)
        self.assertIn("inputs.project_dir", self.kotlin)
        self.assertIn("PROJECT_ROOT", self.kotlin)

    def test_nested_player_is_available_in_release_workflow(self):
        self.assertIn("          - SkipSilencePlayer", self.kotlin)
        self.assertIn("inputs.publish_to_play", self.kotlin)
        self.assertIn("AAB_PATH=$AAB_PATH", self.kotlin)

    def test_skip_silence_release_is_not_blocked_by_missing_dsn(self):
        self.assertIn('if app == "SkipSilencePlayer":', self.kotlin)
        self.assertIn('secrets.SKIP_SILENCE_GLITCHTIP_DSN', self.kotlin)
        self.assertIn('vars.SKIP_SILENCE_GLITCHTIP_PROJECT_ID', self.kotlin)
        self.assertIn('Skip Silence must have its own GlitchTip project', self.kotlin)
        self.assertIn('crash reporting and mapping upload disabled', self.kotlin)
        self.assertIn("env.SENTRY_PROJECT != ''", self.kotlin)

    def test_skip_silence_signed_artifact_and_firebase_test_lab_without_play_upload(self):
        self.assertIn("Verify Skip Silence upload signing identity", self.kotlin)
        self.assertIn("at.persie0.skipsilenceplayer", self.kotlin)
        self.assertIn("Resolve artifact-only Skip Silence version", self.kotlin)
        self.assertIn("(inputs.publish_to_play || inputs.app == 'SkipSilencePlayer' || inputs.app == 'scienceworkout') && inputs.run_tests", self.kotlin)
        self.assertIn("inputs.app == 'SkipSilencePlayer' && '21' || '17'", self.kotlin)
        self.assertIn("build-tools;37.0.0", self.kotlin)
        self.assertIn("- name: Upload Android release to Play Store\n        if: inputs.publish_to_play\n", self.kotlin)

    def test_scienceworkout_is_native_manual_target_with_legacy_identity(self):
        workflow = yaml.load(self.kotlin, Loader=yaml.BaseLoader)
        self.assertEqual(list(workflow["on"]), ["workflow_dispatch"])
        self.assertEqual(workflow["on"]["workflow_dispatch"]["inputs"]["app"]["options"].count("scienceworkout"), 1)
        legacy = yaml.load((REPO_ROOT / ".github/workflows/play_capacitor_auto.yml").read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(list(legacy["on"]), ["workflow_dispatch"])
        registry = json.loads((REPO_ROOT / "capacitor/apps.json").read_text())
        self.assertEqual(registry["scienceworkout"]["package"], "at.persie0.replab")
        self.assertEqual(registry["scienceworkout"]["signing"], "shared-kotlin")

    def test_scienceworkout_guarded_nested_project_detection(self):
        workflow = yaml.load(self.kotlin, Loader=yaml.BaseLoader)
        step = next(s for s in workflow["jobs"]["build"]["steps"] if s.get("id") == "project")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            # Mirror the migrated native root and archived web root. The real
            # common detector must select Kotlin and JDK21, not old/android.
            for name in ("kotlin", "old/android"):
                project = root / name
                (project / "app/src/main/java").mkdir(parents=True)
                (project / "app/src/main/java/MainActivity.kt").write_text("class MainActivity")
                (project / "settings.gradle.kts").write_text('include(":app")')
                (project / "app/build.gradle.kts").write_text('plugins { id("com.android.application") version "9.0.1" }')
                (project / "gradlew").write_text("#!/bin/sh\n")
                props = project / "gradle/wrapper/gradle-wrapper.properties"
                props.parent.mkdir(parents=True)
                props.write_text("distributionUrl=https://services.gradle.org/distributions/gradle-9.1.0-bin.zip\n")
            target = root / ".firebase_builder_detector/.github/scripts/detect_android_project.py"
            target.parent.mkdir(parents=True)
            shutil.copyfile(REPO_ROOT / ".github/scripts/detect_android_project.py", target)
            for choice in ("", "./kotlin", "kotlin/", "old/android"):
                with self.subTest(choice=choice):
                    for f in ("output", "env", "summary"):
                        (root / f).write_text("")
                    env = dict(os.environ, KOTLIN_APP="scienceworkout", SELECTED_PROJECT_DIR=choice,
                               GITHUB_OUTPUT=str(root / "output"), GITHUB_ENV=str(root / "env"),
                               GITHUB_STEP_SUMMARY=str(root / "summary"))
                    r = subprocess.run(["bash", "-c", step["run"]], cwd=root, env=env, text=True, capture_output=True)
                    if choice == "old/android":
                        self.assertNotEqual(r.returncode, 0)
                        self.assertIn("must be kotlin/", r.stdout)
                        self.assertEqual((root / "output").read_text(), "")
                    else:
                        self.assertEqual(r.returncode, 0, r.stderr)
                        self.assertIn("PROJECT_ROOT=kotlin\n", (root / "env").read_text())
                        self.assertIn("java_version=21\n", (root / "output").read_text())

    def test_scienceworkout_signing_and_privacy_policy(self):
        workflow = yaml.load(self.kotlin, Loader=yaml.BaseLoader)
        steps = {s.get("name"):s for s in workflow["jobs"]["build"]["steps"] if s.get("name")}
        checkout = steps["Checkout ScienceWorkout shared upload identity"]
        self.assertEqual(checkout["if"], "inputs.app == 'scienceworkout'")
        self.assertEqual(checkout["with"]["repository"], "Persie0/Audiobooster")
        self.assertEqual(checkout["with"]["persist-credentials"], "false")
        self.assertIn("app/key.jks", checkout["with"]["sparse-checkout"])
        config = steps["Configure keystore"]["run"]
        self.assertIn('KEYSTORE_PATH="$RUNNER_TEMP/scienceworkout-upload.jks"', config)
        self.assertIn("-storepass:env STORE_PASS -alias key", config)
        sign = steps["Sign ScienceWorkout release AAB and verify upload certificate"]
        self.assertEqual(sign["if"], "inputs.app == 'scienceworkout'")
        self.assertIn("-keypass:env KEY_PASS", sign["run"])
        self.assertIn('test "$actual" = "$expected"', sign["run"])
        self.assertIn("unsigned entries", sign["run"])
        self.assertIn("at.persie0.replab", steps["Verify ScienceWorkout native package and shared inputs"]["run"])
        self.assertIn("/manifest/@package", steps["Verify built versionCode"]["run"])
        self.assertNotIn("inputs.app != 'scienceworkout'", steps["Resolve GlitchTip project from app DSN"]["if"])
        self.assertNotIn("inputs.app != 'scienceworkout'", steps["Sentry / GlitchTip R8 mapping upload"]["if"])
        self.assertIn('"30", "replab-android"', self.kotlin)
        self.assertIn('"33", "datarecoveryapp"', self.kotlin)
        self.assertIn('npx --yes @sentry/cli@2.58.2 upload-proguard --require-one --uuid "$UUID" "$MAPPING"', self.kotlin)
        docs = (REPO_ROOT / "docs" / "kotlin_subfolder_builds.md").read_text(encoding="utf-8")
        self.assertIn("runtime crash tracking is preserved", docs)
        self.assertIn("mapping upload uses the ProGuard UUID embedded in the AAB", docs)
        self.assertNotIn("app currently has no GlitchTip initializer", docs)
        self.assertIn("always()", steps["Remove ScienceWorkout temporary upload identity"]["if"])
        self.assertLess(self.kotlin.index("Sign ScienceWorkout release AAB"), self.kotlin.index("Upload Android release to Play Store"))

    def test_scienceworkout_signing_shell_dry_run_fails_closed_on_wrong_certificate(self):
        workflow = yaml.load(self.kotlin, Loader=yaml.BaseLoader)
        steps = {s.get("name"):s for s in workflow["jobs"]["build"]["steps"] if s.get("name")}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            temp_dir = root / "runner"
            temp_dir.mkdir()
            # Dry run only: generated dummy key bytes and command stubs, no
            # production credentials, Play requests or claimed genuine signature.
            for name, script in {
                "keytool": """#!/bin/sh
case "$1" in
  -list) exit 0 ;;
  -exportcert) printf cert-a ;;
  -printcert) if [ "${MISMATCH:-0}" = 1 ]; then printf cert-b; else printf cert-a; fi ;;
  *) exit 1 ;;
esac
""",
                "jarsigner": "#!/bin/sh\nif [ \"$1\" = -verify ]; then echo 'jar verified.'; else echo sign >> \"$SIGN_CALLS\"; fi\n",
                "openssl": "#!/bin/sh\ncat\n",
            }.items():
                file = bin_dir / name
                file.write_text(script)
                file.chmod(0o700)
            identity = root / ".scienceworkout-signing"
            (identity / "app").mkdir(parents=True)
            (identity / "app/key.jks").write_bytes(b"dummy test key")
            (identity / "key.properties").write_text("storeFile=./key.jks\nkeyAlias=key\n")
            env_file = root / "env"
            env_file.write_text("")
            env = dict(os.environ, PATH=str(bin_dir)+os.pathsep+os.environ["PATH"],
                       GITHUB_WORKSPACE=str(root), RUNNER_TEMP=str(temp_dir), GITHUB_ENV=str(env_file),
                       STORE_PASS="test-store-password", KEY_PASS="test-key-password", PACKAGE_NAME="at.persie0.replab")
            config = steps["Configure keystore"]["run"].replace("${{ inputs.app }}", "scienceworkout")
            r = subprocess.run(["bash", "-c", config], cwd=root, env=env, text=True, capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            key = temp_dir / "scienceworkout-upload.jks"
            self.assertEqual(key.read_bytes(), b"dummy test key")
            self.assertEqual(key.stat().st_mode & 0o777, 0o600)
            self.assertFalse(identity.exists())
            self.assertIn(f"KEYSTORE_PATH={key}", env_file.read_text())
            self.assertIn("KEY_ALIAS=key", env_file.read_text())
            aab = root / "dummy.aab"
            with zipfile.ZipFile(aab,"w") as archive:
                archive.writestr("base/manifest/AndroidManifest.xml", b"dummy test manifest")
            sign_calls = root / "sign-calls"
            env.update(KEYSTORE_PATH=str(key), KEY_ALIAS="key", AAB_PATH=str(aab), SIGN_CALLS=str(sign_calls))
            script = steps["Sign ScienceWorkout release AAB and verify upload certificate"]["run"]
            self.assertEqual(subprocess.run(["bash", "-c", script], cwd=root, env=env, capture_output=True).returncode, 0)
            self.assertEqual(sign_calls.read_text(), "sign\n")
            # Simulate the app's optional Gradle release signing configuration.
            with zipfile.ZipFile(aab,"a") as archive:
                archive.writestr("META-INF/UPLOAD.RSA", b"dummy signature block")
                archive.writestr("META-INF/UPLOAD.SF", b"dummy signature file")
            self.assertEqual(subprocess.run(["bash", "-c", script], cwd=root, env=env, capture_output=True).returncode, 0)
            self.assertEqual(sign_calls.read_text(), "sign\n")  # no second signing
            rejected = subprocess.run(["bash", "-c", script], cwd=root, env=dict(env, MISMATCH="1"), text=True, capture_output=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("RepLab AAB signer mismatch", rejected.stdout)
            self.assertEqual(sign_calls.read_text(), "sign\n")
            with zipfile.ZipFile(aab,"a") as archive:
                archive.writestr("META-INF/OTHER.RSA", b"dummy second signer")
                archive.writestr("META-INF/OTHER.SF", b"dummy second signature")
            rejected = subprocess.run(["bash", "-c", script], cwd=root, env=env, text=True, capture_output=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("Incomplete or multiple AAB signatures", rejected.stdout)
            self.assertEqual(sign_calls.read_text(), "sign\n")
            cleanup = steps["Remove ScienceWorkout temporary upload identity"]["run"]
            self.assertEqual(subprocess.run(["bash", "-c", cleanup], cwd=root, env=env).returncode, 0)
            self.assertFalse(key.exists())

    def test_scienceworkout_artifact_no_play_api_and_r8_not_bypassed(self):
        workflow = yaml.load(self.kotlin, Loader=yaml.BaseLoader)
        steps = {s.get("name"):s for s in workflow["jobs"]["build"]["steps"] if s.get("name")}
        for name in ("Resolve next Play versionCode", "Upload Android release to Play Store", "Install Play API helper"):
            self.assertEqual(steps[name]["if"], "inputs.publish_to_play")
        self.assertEqual(steps["Resolve artifact-only ScienceWorkout version"]["if"], "inputs.app == 'scienceworkout' && !inputs.publish_to_play")
        for name in ("Run Kotlin unit tests and release lint", "Enforce global R8 25% gate", "Extract universal APK", "Run Firebase Test Lab"):
            self.assertIn("inputs.app == 'scienceworkout'", steps[name]["if"])
        self.assertIn("verify_r8_min_scores.py", steps["Enforce global R8 25% gate"]["run"])
        self.assertLess(self.kotlin.index("Enforce global R8 25% gate"), self.kotlin.index("Upload Android release to Play Store"))

    def test_release_and_debug_workflows_are_separate(self):
        self.assertNotIn("build_variant", self.kotlin)
        self.assertNotIn(":app:assembleDebug", self.kotlin)
        self.assertNotIn("Upload Kotlin debug APK", self.kotlin)
        self.assertIn(":app:bundleRelease", self.kotlin)
        for path in ("debug_create_app.yml", "debug_build_release_reusable.yml"):
            workflow = (REPO_ROOT / ".github" / "workflows" / path).read_text()
            self.assertIn(":app:assembleDebug", workflow)
            self.assertIn("detect_android_project.py", workflow)
            self.assertIn("inputs.project_dir", workflow)

    def test_kotlin_sources_are_required(self):
        detector = (REPO_ROOT / ".github" / "scripts" / "detect_android_project.py").read_text()
        self.assertIn('root / "app" / "src"', detector)
        self.assertIn('rglob("*.kt")', detector)

    def test_native_gradle_release_and_debug_are_used(self):
        self.assertIn(":app:testDebugUnitTest :app:lintRelease", self.kotlin)
        self.assertIn(":app:bundleRelease", self.kotlin)
        self.assertNotIn(":app:assembleDebug", self.kotlin)
        self.assertNotIn("flutter build appbundle", self.kotlin)
        self.assertNotIn("subosito/flutter-action", self.kotlin)

    def test_private_checkout_uses_token_fallback(self):
        self.assertIn(
            "secrets.PRIVATE_REPO_TOKEN || secrets.GH_TOKEN || secrets.GH_RELEASE_TOKEN",
            self.kotlin,
        )

    def test_release_policy_and_play_upload_are_preserved(self):
        gate = self.kotlin.index("verify_r8_min_scores.py")
        upload = self.kotlin.index("/publish_play.py \\", gate)
        self.assertLess(gate, upload)
        self.assertIn("retention-days: 3", self.kotlin)

    def test_preview_compile_sdks_are_supported(self):
        self.assertIn("sdkmanager --channel=3", self.kotlin)
        self.assertIn(r"release\s*\(\s*\K[0-9]+", self.kotlin)

    def test_play_only_steps_are_guarded(self):
        for step in (
            "Resolve next Play versionCode", "Configure keystore",
            "Sentry / GlitchTip R8 mapping upload", "Upload Android release to Play Store",
        ):
            self.assertIn(
                f"- name: {step}\n        if: inputs.publish_to_play",
                self.kotlin,
            )

    def test_release_and_debug_workflows_exist_without_validation_workflows(self):
        workflows = sorted(path.name for path in (REPO_ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertEqual(
            workflows, [
                "app_store_auto.yml",
                "debug_build_release_reusable.yml",
                "debug_create_app.yml",
                "play_auto.yml",
                "play_capacitor_auto.yml",
                "play_godot_auto.yml",
                "play_kotlin_auto.yml",
            ]
        )

    def test_version_code_is_resolved_and_verified(self):
        self.assertIn("Resolve next Play versionCode", self.kotlin)
        self.assertIn("Verify built versionCode", self.kotlin)
        self.assertIn("bundletool.jar dump manifest", self.kotlin)


if __name__ == "__main__":
    unittest.main()
