import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".github" / "scripts"))
from detect_android_ndk import versions
from verify_godot_toolchain import verify_template


class ToolchainTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, contents):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)

    def test_application_pin_precedes_all_distinct_library_pins(self):
        self.write("a-library/build.gradle", "android {\n ndkVersion '29.0.14206865'\n}")
        self.write("app/build.gradle.kts", 'android {\n ndkVersion = "30.0.16248370"\n}')
        self.write("b-library/build.gradle", "ndkVersion '29.0.14206865'")
        self.assertEqual(versions(self.root), ["30.0.16248370", "29.0.14206865"])

    def test_ignore_unrelated_generated_files_and_comments(self):
        self.write("app/build.gradle.kts", '// ndkVersion = "25.0.1"\nandroid {\n/*\n ndkVersion = "26.0.1"\n*/\nndkVersion = flutter.ndkVersion\n}')
        self.write("app/build/generated/build.gradle", "ndkVersion '27.0.1'")
        self.write("node_modules/example/build.gradle", "ndkVersion '28.0.1'")
        self.assertEqual(versions(self.root), [])

    def test_direct_root_module_and_single_quotes(self):
        self.write("build.gradle", "ndkVersion = '30.0.16248370'")
        self.assertEqual(versions(self.root), ["30.0.16248370"])

    def test_flutter_default_is_installed_after_explicit_app_pin(self):
        self.write("app/build.gradle.kts", 'ndkVersion = "30.0.16248370"')
        self.write("flutter/packages/flutter_tools/gradle/src/main/kotlin/FlutterExtension.kt",
                   'val ndkVersion: String = "28.2.13676358"')
        self.assertEqual(versions(self.root, self.root / "flutter"),
                         ["30.0.16248370", "28.2.13676358"])

    def test_flutter_default_deduplicates_and_dynamic_defaults(self):
        self.write("app/build.gradle.kts", 'ndkVersion = "28.2.13676358"')
        self.write("flutter/packages/flutter_tools/gradle/src/main/kotlin/FlutterExtension.kt",
                   'val ndkVersion: String = "28.2.13676358"')
        self.assertEqual(versions(self.root, self.root / "flutter"), ["28.2.13676358"])
        self.write("app/build.gradle.kts", "ndkVersion = flutter.ndkVersion")
        self.assertEqual(versions(self.root, self.root / "flutter"), ["28.2.13676358"])

    def test_unknown_flutter_sdk_preserves_previous_fallback_and_agp_default(self):
        self.write("app/build.gradle.kts", 'ndkVersion = "30.0.16248370"')
        self.assertEqual(versions(self.root, self.root / "unknown"),
                         ["30.0.16248370", "29.0.14206865", "28.2.13676358"])

    def archive(self, agp="8.13.2", ndk="29.0.14206865", wrapper="8.14.5"):
        target = self.root / "android_source.zip"
        with ZipFile(target, "w") as archive:
            archive.writestr("config.gradle", f"ext.versions = [\n androidGradlePlugin: '{agp}',\n ndkVersion: '{ndk}',\n]")
            archive.writestr("gradle/wrapper/gradle-wrapper.properties", f"distributionUrl=https\\://services.gradle.org/distributions/gradle-{wrapper}-bin.zip\n")
        return target

    def test_matching_engine_template(self):
        self.assertEqual(verify_template("4.8", self.archive()), ("8.13.2", "29.0.14206865", "8.14.5"))
        self.assertEqual(verify_template("4.7.2", self.archive(agp="8.6.1", wrapper="8.11.1")), ("8.6.1", "29.0.14206865", "8.11.1"))

    def test_reject_unmatched_template_versions(self):
        for kwargs in ({"agp": "9.5.3"}, {"ndk": "30.0.16248370"}, {"wrapper": "9.9.4"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                verify_template("4.8", self.archive(**kwargs))

    def test_unknown_engine_rejected(self):
        with self.assertRaises(ValueError):
            verify_template("4.9", self.archive())


if __name__ == "__main__":
    unittest.main()
