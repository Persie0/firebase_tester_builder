"""Regression tests for shared native-symbol configuration and diagnostics."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / ".github/scripts/play_native_symbols.py"
WORKFLOWS = {
    "play_auto.yml": (
        ("Configure Skip Silence native debug symbols", "Build and verify Android release",
         "Inspect Skip Silence native debug symbols"),
        ("Configure Play native debug symbols", "Build app bundle",
         "Inspect native debug symbols in Play bundle"),
    ),
    "play_kotlin_auto.yml": (
        ("Configure Play native debug symbols", "Build Kotlin release app bundle",
         "Inspect native debug symbols in Play bundle"),
    ),
}


def run_script(*args):
    return subprocess.run(["python3", str(SCRIPT), *map(str, args)], text=True,
                          capture_output=True, check=True).stdout


class PlayNativeSymbolsTests(unittest.TestCase):
    def test_steps_are_wired_before_release_upload(self):
        for workflow, steps in WORKFLOWS.items():
            text = (REPO / ".github/workflows" / workflow).read_text()
            for configure, build, inspect in steps:
                with self.subTest(workflow=workflow, build=build):
                    config_pos = text.index("name: " + configure)
                    build_pos = text.index("name: " + build, config_pos)
                    inspect_pos = text.index("name: " + inspect, build_pos)
                    upload_pos = text.index("/publish_play.py \\", inspect_pos)
                    self.assertLess(config_pos, build_pos)
                    self.assertLess(build_pos, inspect_pos)
                    self.assertLess(inspect_pos, upload_pos)

    def test_groovy_and_kotlin_are_configured_idempotently(self):
        for suffix, quote in ((".gradle", "'"), (".gradle.kts", '"')):
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / ("build" + suffix)
                path.write_text("android { }\n")
                for _ in range(2):
                    run_script("configure", path)
                content = path.read_text()
                self.assertEqual(content.count("debugSymbolLevel"), 1)
                self.assertIn(f"getByName({quote}release{quote})", content)
                self.assertIn("SYMBOL_TABLE", content)

    def test_preserves_existing_full_symbols(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "build.gradle"
            original = "android { defaultConfig { ndk { debugSymbolLevel 'FULL' } } }\n"
            path.write_text(original)
            run_script("configure", path)
            self.assertEqual(path.read_text(), original)

    def test_bundle_symbol_check_detects_both_metadata_formats(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "release.aab"
            for extension in ("dbg", "sym"):
                with ZipFile(path, "w") as archive:
                    archive.writestr("base/lib/arm64-v8a/libexample.so", b"ELF")
                    archive.writestr(
                        "BUNDLE-METADATA/com.android.tools.build.debugsymbols/"
                        f"arm64-v8a/libexample.so.{extension}", b"symbols",
                    )
                result = run_script("inspect", path)
                self.assertIn("includes 1 native debug symbol", result)
                self.assertNotIn("::warning::", result)

    def test_no_native_libraries_does_not_warn(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "release.aab"
            with ZipFile(path, "w") as archive:
                archive.writestr("base/dex/classes.dex", b"dex")
            self.assertIn("No native libraries found", run_script("inspect", path))

    def test_missing_metadata_without_inputs_is_not_silenced(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "release.aab"
            with ZipFile(path, "w") as archive:
                archive.writestr("base/lib/arm64-v8a/libexample.so", b"ELF")
            self.assertIn("::warning::Could not verify", run_script("inspect", path))

    @unittest.skipUnless(all(shutil.which(x) for x in ("gcc", "strip", "readelf")),
                         "ELF toolchain unavailable")
    def test_known_stripped_and_recoverable_inputs_are_distinguished(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library_dir = root / "intermediates/merged_native_libs/release/mergeReleaseNativeLibs/out/lib/x86_64"
            library_dir.mkdir(parents=True)
            source = root / "test.c"
            source.write_text("int foo(void) { return 1; }")
            for name in ("recoverable", "stripped"):
                lib = library_dir / f"lib{name}.so"
                subprocess.run(["gcc", "-g", "-shared", "-fPIC", str(source), "-o", str(lib)], check=True)
            subprocess.run(["strip", "--strip-all", str(library_dir / "libstripped.so")], check=True)
            path = root / "release.aab"
            with ZipFile(path, "w") as archive:
                for name in ("recoverable", "stripped"):
                    archive.writestr(f"base/lib/x86_64/lib{name}.so", b"ELF")
            result = run_script("inspect", path, root)
            self.assertIn("::notice::1 native libraries were already stripped", result)
            self.assertIn("::warning::1 native libraries have recoverable symbols", result)
            self.assertIn("x86_64/librecoverable.so", result)
            self.assertNotIn("Could not verify", result)


if __name__ == "__main__":
    unittest.main()
