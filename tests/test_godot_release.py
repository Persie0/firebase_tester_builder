import configparser
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".github" / "scripts"))
import godot_release as release

PACKAGE = "at.persie0.trafficalchemist"

PRESET = """[preset.0]
name="Android"
platform="Android"
runnable=true

[preset.0.options]
package/unique_name="at.persie0.trafficalchemist"
gradle_build/use_gradle_build=true
version/code=1
version/name="1.0.0"
architectures/arm64-v8a=true
permissions/custom_permissions=PackedStringArray("com.android.vending.BILLING")
revenue_cat/enable_revenue_cat=true

[preset.1]
name="Web"
platform="Web"

[preset.1.options]
version/code=9
"""


class GodotReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "project.godot").write_text('[application]\nconfig/features=PackedStringArray("4.7", "GL Compatibility")\n')
        (self.root / "export_presets.cfg").write_text(PRESET)
        aar = self.root / "android/revenue_cat/revenue_cat.release.aar"
        aar.parent.mkdir(parents=True)
        aar.write_bytes(b"fixture")

    def test_registered_app_and_unknown_rejection(self):
        registry = ROOT / "godot/apps.json"
        entry = release.registered_app(registry, "trafficalchemist")
        self.assertEqual(entry["package"], PACKAGE)
        self.assertEqual(entry["repository"], "Persie0/trafficalchemist")
        self.assertEqual(entry["billing"], "true")
        self.assertEqual(entry["signing"], "shared-kotlin")
        with self.assertRaises(ValueError):
            release.registered_app(registry, "../other")

    def test_flowforge_registry_and_installed_plugin(self):
        registry = ROOT / "godot/apps.json"
        entry = release.registered_app(registry, "flowforge")
        self.assertEqual(entry["repository"], "Persie0/flowforge")
        self.assertEqual(entry["package"], "at.persie0.gridveer")
        self.assertEqual(entry["preset"], "Android AAB (Google Play)")
        self.assertEqual(entry["billing"], "true")
        self.assertEqual(entry["signing"], "shared-kotlin")
        self.assertEqual(entry["install_revenuecat"], "true")
        self.assertEqual(release.registered_app(registry, "trafficalchemist")["install_revenuecat"], "false")
        preset = PRESET.replace(PACKAGE, entry["package"]).replace('name="Android"', 'name="Android AAB (Google Play)"').replace("revenue_cat/enable_revenue_cat=true\n", "")
        file = self.root / "export_presets.cfg"
        file.write_text(preset)
        plugin = self.root / "addons/godotx_revenue_cat/plugin.cfg"
        with self.assertRaisesRegex(ValueError, "editor plugin"):
            release.enable_revenuecat(self.root, entry["preset"], entry["package"])
        self.assertEqual(file.read_text(), preset)
        plugin.parent.mkdir(parents=True)
        plugin.write_text("[plugin]\n")
        aar = self.root / "android/revenue_cat/revenue_cat.release.aar"
        aar.unlink()
        with self.assertRaisesRegex(ValueError, "release AAR"):
            release.enable_revenuecat(self.root, entry["preset"], entry["package"])
        self.assertEqual(file.read_text(), preset)
        aar.write_bytes(b"fixture")
        release.enable_revenuecat(self.root, entry["preset"], entry["package"])
        _, cfg, section = release.read_preset(self.root, entry["preset"], entry["package"], True)
        self.assertEqual(section["revenue_cat/enable_revenue_cat"], "true")
        self.assertEqual(cfg["preset.1.options"]["version/code"], "9")
        release.configure(self.root, entry["preset"], entry["package"], 2, "validation", False, True)
        _, _, section = release.read_preset(self.root, entry["preset"], entry["package"], True)
        self.assertEqual(section["gradle_build/export_format"], "1")
        self.assertEqual(section["package/signed"], "false")

    def test_croprally_uses_latest_pinned_godot_and_billing(self):
        registry = ROOT / "godot/apps.json"
        entry = release.registered_app(registry, "harvestlaufer")
        self.assertEqual(entry["package"], "at.persie0.croprally")
        self.assertEqual(entry["billing"], "true")
        self.assertEqual(entry["install_revenuecat"], "true")
        self.assertEqual(entry["godot_version"], "4.8")
        self.assertEqual(release.registered_app(registry, "flowforge")["godot_version"], "4.7.2")
        self.assertEqual(release.registered_app(registry, "trafficalchemist")["godot_version"], "4.7.2")
        (self.root / "project.godot").write_text('[application]\nconfig/features=PackedStringArray("4.8", "GL Compatibility")\n')
        (self.root / "export_presets.cfg").write_text(PRESET.replace(PACKAGE, entry["package"]))
        release.configure(self.root, entry["preset"], entry["package"], 2, "validation", False, True)
        _, _, section = release.read_preset(self.root, entry["preset"], entry["package"], True)
        self.assertEqual(section["gradle_build/export_format"], "1")
        with patch.dict("os.environ", {"GODOT_VERSION": "4.8"}):
            release.read_preset(self.root, entry["preset"], entry["package"], True)
        with patch.dict("os.environ", {"GODOT_VERSION": "4.7.2"}):
            with self.assertRaisesRegex(ValueError, "pinned"):
                release.read_preset(self.root, entry["preset"], entry["package"], True)

    def test_install_revenuecat_requires_billing_registration(self):
        registry = self.root / "apps.json"
        entry = {"package": PACKAGE, "secret_prefix": "GAME", "billing": False, "install_revenuecat": True}
        registry.write_text(json.dumps({"game": entry}))
        with self.assertRaisesRegex(ValueError, "registered billing"):
            release.registered_app(registry, "game")

    def test_dedicated_signing_default_and_invalid_profile(self):
        registry = self.root / "apps.json"
        entry = {"package": PACKAGE, "secret_prefix": "GAME"}
        registry.write_text(json.dumps({"game": entry}))
        self.assertEqual(release.registered_app(registry, "game")["signing"], "dedicated")
        entry["signing"] = "unknown"
        registry.write_text(json.dumps({"game": entry}))
        with self.assertRaises(ValueError):
            release.registered_app(registry, "game")

    def test_project_path_traversal_rejected(self):
        registry = self.root / "apps.json"
        registry.write_text(json.dumps({"game": {"package": PACKAGE, "project_dir": "../other", "secret_prefix": "GAME"}}))
        with self.assertRaises(ValueError):
            release.registered_app(registry, "game")

    def test_configure_only_selected_android_preset(self):
        release.configure(self.root, "Android", PACKAGE, 42, "2026.12.25.1234", True, True)
        _, cfg, section = release.read_preset(self.root, "Android", PACKAGE, True)
        self.assertEqual(section["gradle_build/export_format"], "1")
        self.assertEqual(section["gradle_build/target_sdk"], '"36"')
        self.assertEqual(section["package/signed"], "true")
        self.assertEqual(section["version/code"], "42")
        self.assertEqual(cfg["preset.1.options"]["version/code"], "9")
        self.assertIn("com.android.vending.BILLING", section["permissions/custom_permissions"])

    def test_unsigned_validation_preset(self):
        release.configure(self.root, "Android", PACKAGE, 1, "validation", False)
        _, _, section = release.read_preset(self.root, "Android", PACKAGE)
        self.assertEqual(section["package/signed"], "false")
        self.assertNotIn("keystore/release_password", section)

    def test_wrong_package_billing_and_newer_sdk_rejected(self):
        with self.assertRaises(ValueError):
            release.read_preset(self.root, "Android", "other.package")
        (self.root / "export_presets.cfg").write_text(PRESET.replace("com.android.vending.BILLING", "other"))
        with self.assertRaises(ValueError):
            release.read_preset(self.root, "Android", PACKAGE, True)
        (self.root / "export_presets.cfg").write_text(PRESET.replace("version/code=1", 'gradle_build/target_sdk="37"\nversion/code=1', 1))
        with self.assertRaises(ValueError):
            release.read_preset(self.root, "Android", PACKAGE)

    def test_version_codes(self):
        self.assertEqual(release.choose_code(3, [5, 12], publishing=True), 13)
        self.assertEqual(release.choose_code(3), 3)
        self.assertEqual(release.choose_code(3, [5], "6", True), 6)
        for override in ["5", "0", "nan", "-1", "2100000001"]:
            with self.assertRaises(ValueError):
                release.choose_code(3, [5], override, True)

    def test_probe_collects_codes_and_deletes_edit(self):
        service = Mock()
        edits = service.edits.return_value
        edits.insert.return_value.execute.return_value = {"id": "test-edit"}
        edits.bundles.return_value.list.return_value.execute.return_value = {"bundles": [{"versionCode": 7}]}
        edits.apks.return_value.list.return_value.execute.return_value = {"apks": [{"versionCode": 4}]}
        edits.tracks.return_value.list.return_value.execute.return_value = {"tracks": [{"releases": [{"versionCodes": ["9"]}]}]}
        self.assertEqual(release.version_codes(service, PACKAGE), [7, 4, 9])
        edits.delete.assert_called_once_with(packageName=PACKAGE, editId="test-edit")
        edits.delete.reset_mock()
        edits.tracks.return_value.list.return_value.execute.side_effect = RuntimeError("test")
        with self.assertRaises(RuntimeError):
            release.version_codes(service, PACKAGE)
        edits.delete.assert_called_once()

    def manifest(self, package=PACKAGE, target=36, billing=True, version=7, billing_version="8.3.0"):
        file = self.root / "manifest.xml"
        permission = '<uses-permission android:name="com.android.vending.BILLING"/>' if billing else ""
        metadata = f'<application><meta-data android:name="com.google.android.play.billingclient.version" android:value="{billing_version}"/></application>' if billing_version else ""
        file.write_text(f'<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{package}" android:versionCode="{version}" android:versionName="release"><uses-sdk android:targetSdkVersion="{target}"/>{permission}{metadata}</manifest>')
        return file

    def bundle(self, arm64=True):
        file = self.root / "game.aab"
        with ZipFile(file, "w") as archive:
            archive.writestr("base/lib/arm64-v8a/libgodot_android.so" if arm64 else "base/lib/armeabi-v7a/libgodot_android.so", "fixture")
        return file

    def test_manifest_and_arm64_verification(self):
        release.verify_bundle(self.bundle(), self.manifest(), PACKAGE, 7, "release", True)
        for kwargs in [{"package": "other.game"}, {"target": 35}, {"billing": False}, {"version": 6}, {"billing_version": ""}, {"billing_version": "7.1.1"}]:
            with self.assertRaises(ValueError):
                release.verify_bundle(self.bundle(), self.manifest(**kwargs), PACKAGE, 7, "release", True)
        with self.assertRaises(ValueError):
            release.verify_bundle(self.bundle(False), self.manifest(), PACKAGE, 7, "release", True)

    def test_workflow_uses_shared_publisher_and_scoped_secrets(self):
        text = (ROOT / ".github/workflows/play_godot_auto.yml").read_text()
        self.assertIn("godot/apps.json", text)
        self.assertIn("publish_play.py", text)
        self.assertIn("--install-android-build-template", text)
        self.assertIn("Persie0/Audiobooster", text)
        self.assertIn("secrets.STORE_PASSWORD", text)
        self.assertIn("secrets.KEY_PASSWORD", text)
        self.assertIn("-storepass:env SIGNING_STORE_PASSWORD -keypass:env SIGNING_KEY_PASSWORD", text)
        self.assertIn("test \"$actual\" = \"$expected\"", text)
        self.assertNotIn("args+=(--signed)", text)
        self.assertLess(text.index("Export unsigned release"), text.index("Checkout shared Kotlin signing identity"))
        self.assertIn("if: inputs.publish_to_play && env.SIGNING_ENABLED == 'true'", text)
        self.assertIn("bundletool", text)
        self.assertIn("$PROJECT_ROOT/config/revenuecat.cfg", text)
        self.assertNotIn("_REVENUECAT_ANDROID_KEY", text)
        self.assertIn("steps.target.outputs.install_revenuecat == 'true'", text)
        self.assertLess(text.index("Install pinned repository RevenueCat plugin"), text.index("Resolve release version"))
        self.assertLess(text.index("enable-revenuecat"), text.index("Import assets and run headless game checks"))
        self.assertIn("run_flowforge_check gameplay_tests.gd", text)
        self.assertIn("- harvestlaufer", text)
        self.assertIn("--script res://tests/check.gd", text)
        self.assertIn("Failures: 0", text)
        self.assertIn("steps.target.outputs.godot_version", text)
        self.assertIn("b8469c093e25fab3b78c8e3e12474cd962550116ba363eac7bb83adc9c730c78", text)
        self.assertNotIn("production", text)


if __name__ == "__main__":
    unittest.main()
