"""List explicit numeric NDK pins, application first, then other modules.

This is not a Gradle evaluator. Dynamic values such as flutter.ndkVersion
remain Gradle's responsibility; callers keep their existing fallback policies.
"""
import argparse
import os
import re
from pathlib import Path

SKIP_DIRS = {".git", ".gradle", ".dart_tool", "build", "node_modules", "Pods", "target"}
GRADLE_NAMES = {"build.gradle", "build.gradle.kts"}
PIN = re.compile(r'''(?m)^\s*ndkVersion\s*=?\s*(["'])(\d+\.\d+\.\d+)\1''')


def versions(root):
    root = Path(root)
    if not root.is_dir():
        return []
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
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    for version in versions(args.root):
        print(version)
