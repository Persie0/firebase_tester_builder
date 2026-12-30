#!/usr/bin/env python3
"""Locate an Android Gradle application within a mono-repository checkout."""

import argparse
import json
import os
import re
import tomllib
from pathlib import Path

SKIP_DIRS = {
    ".git", ".gradle", ".github", "build", ".dart_tool", "node_modules",
    ".firebase_builder", ".firebase_builder_detector", ".firebase_builder_helpers",
    "vendor", ".idea", "old", "out",
}


# Stay on the latest stable Gradle release for the detected AGP major.
# Gradle 9.9.4 is tested with AGP 9.x; retain Gradle 8 for older plugins.
# https://docs.gradle.org/current/userguide/compatibility.html
AGP_GRADLE_VERSIONS = {
    **{(8, minor): "8.14.9" for minor in range(9, 14)},
    **{(9, minor): "9.9.4" for minor in range(0, 6)},
}
ANDROID_PLUGIN = r"com\.android\.(?:application|library|test|dynamic-feature)"
VERSION = r"(\d+)\.(\d+)(?:\.[0-9A-Za-z.+-]+)?"
DEFAULT_GRADLE_VERSION = "8.14.9"


def standalone_gradle_version(root: Path) -> str:
    """Choose a compatible Gradle for projects without a wrapper."""
    plugin_version = None
    for relative in (
        "build.gradle.kts", "build.gradle", "settings.gradle.kts", "settings.gradle",
        "app/build.gradle.kts", "app/build.gradle",
    ):
        path = root / relative
        if not path.is_file():
            continue
        source = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        source = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("//"))
        match = re.search(
            rf"""["']{ANDROID_PLUGIN}["']\s*\)?\s*version\s*(?:\(\s*)?["']{VERSION}""",
            source,
        )
        if not match:
            match = re.search(rf"""["']com\.android\.tools\.build:gradle:{VERSION}""", source)
        if match:
            plugin_version = tuple(map(int, match.groups()))
            break

    if plugin_version is None:
        catalog = root / "gradle" / "libs.versions.toml"
        if catalog.is_file():
            try:
                data = tomllib.loads(catalog.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            for plugin in data.get("plugins", {}).values():
                if isinstance(plugin, str):
                    plugin_id, _, version = plugin.partition(":")
                elif isinstance(plugin, dict):
                    plugin_id = plugin.get("id", "")
                    version = plugin.get("version", "")
                    if isinstance(version, dict):
                        version = data.get("versions", {}).get(version.get("ref", ""), "")
                else:
                    continue
                if re.fullmatch(ANDROID_PLUGIN, plugin_id) and isinstance(version, str):
                    match = re.match(VERSION, version)
                    if match:
                        plugin_version = tuple(map(int, match.groups()))
                        break

    return AGP_GRADLE_VERSIONS.get(plugin_version, DEFAULT_GRADLE_VERSION)


def java_for_gradle(version: str) -> str:
    """Gradle 8.5 is the first stable release that can run on JDK 21.

    https://docs.gradle.org/current/userguide/compatibility.html#java
    Unknown/older wrappers retain the previous Java 17 runner policy.
    """
    match = re.fullmatch(r"(\d+)\.(\d+)(?:\.\d+)?", version)
    return "21" if match and tuple(map(int, match.groups())) >= (8, 5) else "17"


def wrapper_java_version(root: Path) -> str:
    path = root / "gradle" / "wrapper" / "gradle-wrapper.properties"
    if not path.is_file():
        return "17"
    matches = re.findall(
        r"(?m)^\s*distributionUrl\s*=.*?/gradle-(\d+\.\d+(?:\.\d+)?)-(?:bin|all)\.zip\s*$",
        path.read_text(encoding="utf-8"),
    )
    return java_for_gradle(matches[0]) if len(matches) == 1 else "17"


def flutter_project(workspace: Path, root: Path) -> dict[str, str]:
    android = root / "android"
    # Latest stable Flutter generates a modern wrapper. If the repository
    # already supplies one, honor that exact wrapper's runtime requirement.
    java_version = wrapper_java_version(android) if (android / "gradlew").is_file() else "21"
    return {"type": "flutter", "root": str(root.relative_to(workspace)),
            "has_wrapper": "false", "build_file": "", "java_version": java_version}


def is_gradle_app(root: Path, require_kotlin: bool) -> bool:
    if not any((root / name).is_file() for name in ("settings.gradle", "settings.gradle.kts")):
        return False
    if not any((root / "app" / name).is_file() for name in ("build.gradle", "build.gradle.kts")):
        return False
    if require_kotlin and not any((root / "app" / "src").rglob("*.kt")):
        return False
    return True


def is_capacitor_app(root: Path, allow_generated: bool = False) -> bool:
    if not any((root / f"capacitor.config.{ext}").is_file() for ext in ("json", "ts", "js")):
        return False
    if not is_gradle_app(root / "android", False) and not (allow_generated and not (root / "android").exists() and (root / "package-lock.json").is_file()):
        return False
    try:
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    dependencies = {**package.get("devDependencies", {}), **package.get("dependencies", {})}
    return all(name in dependencies for name in ("@capacitor/core", "@capacitor/android", "@capacitor/cli"))


def debug_project(workspace: Path, project: Path) -> dict[str, str] | None:
    # Explicit android/ selections should still build the owning web/Flutter app.
    root = project.parent if project != workspace and project.name == "android" else project
    if (root / "pubspec.yaml").is_file():
        return flutter_project(workspace, root)
    if is_capacitor_app(root, allow_generated=True):
        android = root / "android"
        generated = not android.exists()
        build_file = next((android / "app" / name for name in ("build.gradle.kts", "build.gradle") if (android / "app" / name).is_file()), android / "app" / "build.gradle")
        wrapper = generated or (android / "gradlew").is_file()
        version = (root / ".nvmrc").read_text().strip() if (root / ".nvmrc").is_file() else "24"
        if not version or "\n" in version or "\r" in version:
            raise ValueError("Invalid .nvmrc")
        result = {"type": "capacitor", "root": str(android.relative_to(workspace)),
                  "web_root": str(root.relative_to(workspace)), "node_version": version,
                  "build_file": str(build_file.relative_to(workspace)), "has_wrapper": str(wrapper).lower(),
                  "java_version": "21", "generated": str(generated).lower()}
        if not wrapper:
            result["gradle_version"] = standalone_gradle_version(android)
        return result
    return None


def detect(workspace: Path, project_dir: str = "", mode: str = "auto", app_name: str = "") -> dict[str, str]:
    workspace = workspace.resolve()
    if mode == "debug" and not project_dir:
        result = debug_project(workspace, workspace)
        if result:
            return result
    if mode == "auto" and not project_dir and (workspace / "pubspec.yaml").is_file():
        return flutter_project(workspace, workspace)
    if mode == "native-kotlin" and (workspace / "pubspec.yaml").is_file():
        raise ValueError("Flutter projects must use the Flutter workflow, not Kotlin Play automation")

    require_kotlin = mode == "native-kotlin"
    candidates = []
    if project_dir:
        project = (workspace / project_dir).resolve()
        if not project.is_relative_to(workspace) or project == workspace and project_dir not in (".", "./"):
            raise ValueError("project_dir must stay within the checkout")
        if mode == "debug":
            special = debug_project(workspace, project)
            if special:
                return special
        if not is_gradle_app(project, require_kotlin):
            raise ValueError(f"No supported {'Kotlin ' if require_kotlin else ''}Android app at {project_dir!r}")
        candidates = [project]
    else:
        for current, dirs, _ in os.walk(workspace):
            root = Path(current)
            depth = len(root.relative_to(workspace).parts)
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")) if depth < 3 else []
            if is_gradle_app(root, require_kotlin):
                candidates.append(root)
        # Preserve existing repo-root and android/ behavior when a mono-repo has
        # additional sample apps. All other multiple-app layouts are ambiguous.
        preferred = [workspace, workspace / "android"]
        for path in preferred:
            if path in candidates:
                candidates = [path]
                break

    if mode == "debug" and len(candidates) > 1 and app_name:
        matches = [p for p in candidates if p.name == app_name or (
            p.name == "android" and p.parent.name == app_name)]
        if len(matches) == 1:
            candidates = matches

    if not candidates and mode == "debug" and not project_dir:
        generated = []
        for current, dirs, _ in os.walk(workspace):
            root = Path(current)
            depth = len(root.relative_to(workspace).parts)
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")) if depth < 3 else []
            if is_capacitor_app(root, allow_generated=True) and not (root / "android").exists():
                generated.append(root)
        if len(generated) == 1:
            return debug_project(workspace, generated[0])
        if len(generated) > 1:
            raise ValueError("Multiple generated Capacitor projects found; set project_dir explicitly")
    if not candidates:
        raise ValueError("No Android Gradle app detected (settings.gradle[.kts] and app/build.gradle[.kts] required)")
    if len(candidates) > 1:
        names = ", ".join(str(p.relative_to(workspace)) for p in candidates)
        raise ValueError(f"Multiple Android projects found ({names}); set project_dir explicitly")

    root = candidates[0]
    if mode == "debug":
        special = debug_project(workspace, root)
        if special:
            return special
    build_file = next(root / "app" / name for name in ("build.gradle.kts", "build.gradle") if (root / "app" / name).is_file())
    wrapper = (root / "gradlew").is_file()
    result = {
        "type": "gradle-wrapper" if wrapper else "gradle-system",
        "root": str(root.relative_to(workspace)) or ".",
        "has_wrapper": str(wrapper).lower(),
        "build_file": str(build_file.relative_to(workspace)),
    }
    if not wrapper:
        result["gradle_version"] = standalone_gradle_version(root)
        result["java_version"] = java_for_gradle(result["gradle_version"])
    else:
        result["java_version"] = wrapper_java_version(root)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-dir", default="", help="Optional relative Gradle project directory")
    parser.add_argument("--mode", choices=("auto", "native-kotlin", "debug"), default="auto")
    parser.add_argument("--app-name", default="", help="Repository name for unambiguous nested debug apps")
    parser.add_argument("--github-output", help="Path to GITHUB_OUTPUT")
    parser.add_argument("--github-env", help="Path to GITHUB_ENV")
    args = parser.parse_args()
    try:
        result = detect(Path.cwd(), args.project_dir, args.mode, args.app_name)
    except ValueError as exc:
        parser.exit(1, f"::error::{exc}\n")

    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as out:
            for key, value in result.items():
                out.write(f"{key}={value}\n")
    if args.github_env:
        with open(args.github_env, "a", encoding="utf-8") as out:
            out.write(f"PROJECT_ROOT={result['root']}\n")
            if result["build_file"]:
                out.write(f"BUILD_FILE={result['build_file']}\n")
            out.write(f"HAS_WRAPPER={result['has_wrapper']}\n")
            if "web_root" in result:
                out.write(f"WEB_ROOT={result['web_root']}\n")
    print(f"Detected {result['type']} Android project at {result['root']}")


if __name__ == "__main__":
    main()
