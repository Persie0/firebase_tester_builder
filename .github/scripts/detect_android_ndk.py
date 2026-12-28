"""List explicit numeric NDK pins, application first, then other modules.

This is not a Gradle evaluator. When given the installed Flutter SDK, append
its declared default NDK for third-party modules that use flutter.ndkVersion,
even if the application's own NDK version is different.
"""
import argparse
import os
import re
from pathlib import Path

SKIP_DIRS = {".git", ".gradle", ".dart_tool", "build", "node_modules", "Pods", "target"}
GRADLE_NAMES = {"build.gradle", "build.gradle.kts"}
PIN = re.compile(r'''(?m)^\s*ndkVersion\s*=?\s*(["'])(\d+\.\d+\.\d+)\1''')


def flutter_default_versions(sdk):
    # Current Flutter exposes its canonical default in FlutterExtension.kt.
    # Older/unknown toolchains retain the previous Play fallback and the AGP
    # default used by recent Flutter plugins; do not replace the app's pin.
    extension = Path(sdk) / "packages/flutter_tools/gradle/src/main/kotlin/FlutterExtension.kt"
    if extension.is_file():
        source = re.sub(r"/\*.*?\*/", "", extension.read_text(encoding="utf-8"), flags=re.S)
        matches = re.findall(
            r'(?m)^\s*(?:val|var)\s+ndkVersion\s*(?::\s*String)?\s*=\s*"(\d+\.\d+\.\d+)"',
            source,
        )
        if len(matches) == 1:
            return matches
    return ["29.0.14206865", "28.2.13676358"]


def versions(root, flutter_sdk=None):
    root = Path(root)
    files = []
    for path, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [
            name for name in dirs
            if name not in SKIP_DIRS and not name.startswith(".firebase_builder")
        ]
        for name in names:
            if name in GRADLE_NAMES:
                file = Path(path) / name
                if not file.is_symlink():
                    files.append(file)

    def priority(file):
        relative = file.relative_to(root)
        if relative.parent == Path("app"):
            return 0, str(relative)
        if relative.parent == Path("."):
            return 1, str(relative)
        return 2, str(relative)

    result = []
    for file in sorted(files, key=priority):
        code = file.read_text(encoding="utf-8")
        code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
        for match in PIN.finditer(code):
            version = match.group(2)
            if version not in result:
                result.append(version)
    if flutter_sdk is not None:
        for version in flutter_default_versions(flutter_sdk):
            if version not in result:
                result.append(version)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--flutter-sdk", type=Path, help="Installed Flutter SDK root")
    args = parser.parse_args()
    for version in versions(args.root, args.flutter_sdk):
        print(version)
