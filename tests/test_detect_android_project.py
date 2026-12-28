import importlib.util
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "detect_android_project.py"
spec = importlib.util.spec_from_file_location("detect_android_project", SCRIPT)
detector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(detector)


def create_project(base: Path, relative: str, *, kotlin: bool = True, wrapper: bool = True):
    root = base / relative
    (root / "app" / "src" / "main" / "java").mkdir(parents=True)
    (root / "settings.gradle.kts").write_text('include(":app")')
    (root / "app" / "build.gradle.kts").write_text('plugins { id("com.android.application") }')
    if kotlin:
        (root / "app" / "src" / "main" / "java" / "MainActivity.kt").write_text(
            "class MainActivity"
        )
    if wrapper:
        (root / "gradlew").write_text("#!/bin/sh\n")
    return root


class AndroidProjectDetectorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_capacitor_debug_project(self):
        create_project(self.root, "android", kotlin=False)
        (self.root / "package.json").write_text(
            '{"dependencies":{"@capacitor/core":"9","@capacitor/android":"9"},'
            '"devDependencies":{"@capacitor/cli":"9"}}'
        )
        (self.root / "capacitor.config.json").write_text('{"webDir":"dist-native"}')
        (self.root / ".nvmrc").write_text("24\n")
        for selected in ("", ".", "android"):
            with self.subTest(selected=selected):
                result = detector.detect(self.root, selected, mode="debug")
                self.assertEqual(result["type"], "capacitor")
                self.assertEqual(result["root"], "android")
                self.assertEqual(result["web_root"], ".")
                self.assertEqual(result["node_version"], "24")
                self.assertEqual(result["has_wrapper"], "true")
                self.assertEqual(result["java_version"], "21")
        self.assertEqual(detector.detect(self.root)["type"], "gradle-wrapper")

    def test_capacitor_without_wrapper_nested(self):
        create_project(self.root, "apps/demo/android", kotlin=False, wrapper=False)
        web = self.root / "apps/demo"
        (web / "package.json").write_text(
            '{"dependencies":{"@capacitor/core":"9","@capacitor/android":"9","@capacitor/cli":"9"}}'
        )
        (web / "capacitor.config.ts").write_text("export default {}")
        result = detector.detect(self.root, mode="debug")
        self.assertEqual(result["type"], "capacitor")
        self.assertEqual(result["web_root"], "apps/demo")
        self.assertEqual(result["has_wrapper"], "false")
        self.assertIn("gradle_version", result)

    def test_nested_flutter_selected_and_detected(self):
        for name in ("norwegian", "yoyilloall"):
            create_project(self.root, f"apps/{name}/android")
            (self.root / "apps" / name / "pubspec.yaml").write_text(f"name: {name}")
        for selected in ("apps/yoyilloall", "apps/yoyilloall/android"):
            result = detector.detect(self.root, selected, mode="debug")
            self.assertEqual((result["type"], result["root"]), ("flutter", "apps/yoyilloall"))
        result = detector.detect(self.root, mode="debug", app_name="yoyilloall")
        self.assertEqual((result["type"], result["root"]), ("flutter", "apps/yoyilloall"))
        with self.assertRaisesRegex(ValueError, "Multiple Android projects"):
            detector.detect(self.root, mode="debug", app_name="other")

    def test_explicit_generated_flutter_root(self):
        root = self.root / "apps" / "demo"
        root.mkdir(parents=True)
        (root / "pubspec.yaml").write_text("name: demo")
        self.assertEqual(detector.detect(self.root, "apps/demo", mode="debug")["type"], "flutter")

    def test_unrelated_package_is_not_capacitor(self):
        create_project(self.root, "android")
        (self.root / "package.json").write_text('{"dependencies":{"react":"19"}}')
        (self.root / "capacitor.config.json").write_text("{}")
        self.assertEqual(detector.detect(self.root, mode="debug")["type"], "gradle-wrapper")

    def test_root_project(self):
        create_project(self.root, ".")
        result = detector.detect(self.root, mode="native-kotlin")
        self.assertEqual(result["root"], ".")
        self.assertEqual(result["type"], "gradle-wrapper")
        self.assertEqual(result["build_file"], "app/build.gradle.kts")

    def test_android_project_without_wrapper(self):
        create_project(self.root, "android", wrapper=False)
        result = detector.detect(self.root, mode="native-kotlin")
        self.assertEqual(result["root"], "android")
        self.assertEqual(result["has_wrapper"], "false")
        self.assertEqual(result["type"], "gradle-system")

    def test_standalone_gradle_matches_android_plugin(self):
        project = create_project(self.root, "android", wrapper=False)
        build = project / "build.gradle.kts"
        for agp, gradle in (
            ("9.5.0", "9.9.4"), ("9.4.0", "9.9.4"), ("9.3.0", "9.9.4"),
            ("9.2.0", "9.9.4"), ("9.1.1", "9.9.4"), ("9.0.1", "9.9.4"),
            ("8.13.0", "8.14.9"), ("8.12.0", "8.14.9"), ("8.9.0", "8.14.9"),
        ):
            with self.subTest(agp=agp):
                build.write_text(f'plugins {{ id("com.android.application") version "{agp}" apply false }}')
                self.assertEqual(detector.detect(self.root)["gradle_version"], gradle)

    def test_standalone_gradle_from_catalog(self):
        project = create_project(self.root, "android", wrapper=False)
        (project / "gradle").mkdir()
        (project / "gradle" / "libs.versions.toml").write_text(
            '[versions]\nagp = "9.4.0"\n[plugins]\nandroid = { id = "com.android.application", version.ref = "agp" }\n'
        )
        self.assertEqual(detector.detect(self.root)["gradle_version"], "9.9.4")

    def test_standalone_gradle_from_groovy_classpath(self):
        project = create_project(self.root, "android", wrapper=False)
        (project / "build.gradle").write_text("classpath 'com.android.tools.build:gradle:9.0.1'")
        self.assertEqual(detector.detect(self.root)["gradle_version"], "9.9.4")

    def test_java_version_from_exact_wrapper(self):
        project = create_project(self.root, ".")
        props = project / "gradle" / "wrapper" / "gradle-wrapper.properties"
        props.parent.mkdir(parents=True)
        for version, java in (
            ("7.6.4", "17"), ("8.4", "17"), ("8.5", "21"),
            ("8.14.9", "21"), ("9.9.4", "21"),
        ):
            with self.subTest(version=version):
                props.write_text(
                    f"distributionUrl=https\\://services.gradle.org/distributions/gradle-{version}-bin.zip\n"
                )
                self.assertEqual(detector.detect(self.root)["java_version"], java)

    def test_unknown_wrapper_keeps_java_17(self):
        project = create_project(self.root, ".")
        self.assertEqual(detector.detect(self.root)["java_version"], "17")
        props = project / "gradle" / "wrapper" / "gradle-wrapper.properties"
        props.parent.mkdir(parents=True)
        props.write_text("distributionUrl=https://example.invalid/custom.zip\n")
        self.assertEqual(detector.detect(self.root)["java_version"], "17")

    def test_standalone_gradle_uses_java_21(self):
        project = create_project(self.root, ".", wrapper=False)
        (project / "build.gradle.kts").write_text(
            'plugins { id("com.android.application") version "9.5.3" apply false }'
        )
        result = detector.detect(self.root, mode="native-kotlin")
        self.assertEqual(result["gradle_version"], "9.9.4")
        self.assertEqual(result["java_version"], "21")

    def test_flutter_uses_java_21_when_generated(self):
        (self.root / "pubspec.yaml").write_text("name: demo")
        for mode in ("auto", "debug"):
            self.assertEqual(detector.detect(self.root, mode=mode)["java_version"], "21")

    def test_flutter_existing_lower_wrapper_keeps_java_17(self):
        (self.root / "pubspec.yaml").write_text("name: demo")
        project = create_project(self.root, "android")
        props = project / "gradle" / "wrapper" / "gradle-wrapper.properties"
        props.parent.mkdir(parents=True)
        props.write_text("distributionUrl=https://services.gradle.org/distributions/gradle-8.4-all.zip\n")
        self.assertEqual(detector.detect(self.root, mode="debug")["java_version"], "17")
        props.write_text("distributionUrl=https://services.gradle.org/distributions/gradle-9.9.4-all.zip\n")
        self.assertEqual(detector.detect(self.root, mode="auto")["java_version"], "21")

    def test_skip_silence_player_layout(self):
        create_project(self.root, "kotlin-android")
        (self.root / "swift-ios").mkdir()
        result = detector.detect(self.root, mode="native-kotlin")
        self.assertEqual(result["root"], "kotlin-android")
        self.assertEqual(result["build_file"], "kotlin-android/app/build.gradle.kts")
        self.assertEqual(result["has_wrapper"], "true")

    def test_nested_directory_is_supported(self):
        create_project(self.root, "apps/player/android")
        result = detector.detect(self.root, mode="native-kotlin")
        self.assertEqual(result["root"], "apps/player/android")

    def test_fails_on_ambiguous_nested_projects(self):
        create_project(self.root, "kotlin-android")
        create_project(self.root, "samples/demo")
        with self.assertRaisesRegex(ValueError, "Multiple Android projects"):
            detector.detect(self.root, mode="native-kotlin")
        result = detector.detect(self.root, "kotlin-android", mode="native-kotlin")
        self.assertEqual(result["root"], "kotlin-android")

    def test_prefers_existing_root_layout(self):
        create_project(self.root, ".")
        create_project(self.root, "samples/demo")
        self.assertEqual(detector.detect(self.root, mode="native-kotlin")["root"], ".")

    def test_rejects_flutter_in_kotlin_mode(self):
        (self.root / "pubspec.yaml").write_text("name: demo")
        create_project(self.root, "android")
        self.assertEqual(detector.detect(self.root)["type"], "flutter")
        with self.assertRaisesRegex(ValueError, "Flutter"):
            detector.detect(self.root, mode="native-kotlin")

    def test_filters_non_kotlin_gradle_projects(self):
        create_project(self.root, "kotlin-android", kotlin=False)
        with self.assertRaisesRegex(ValueError, "No Android Gradle app"):
            detector.detect(self.root, mode="native-kotlin")

    def test_rejects_path_outside_checkout(self):
        create_project(self.root, "kotlin-android")
        with self.assertRaisesRegex(ValueError, "within the checkout"):
            detector.detect(self.root, "../", mode="native-kotlin")

    def test_does_not_scan_embedded_checkout(self):
        create_project(self.root, ".firebase_builder_detector/sample")
        create_project(self.root, "kotlin-android")
        self.assertEqual(
            detector.detect(self.root, mode="native-kotlin")["root"], "kotlin-android"
        )


if __name__ == "__main__":
    unittest.main()
