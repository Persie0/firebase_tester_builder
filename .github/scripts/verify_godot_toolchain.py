"""Verify the official Godot Android Gradle template's matching toolchain."""
import argparse
import re
from pathlib import Path
from zipfile import ZipFile

# Official stable release tags, platform/android/java/app/config.gradle and
# platform/android/java/gradle/wrapper/gradle-wrapper.properties.
EXPECTED = {
    "4.7.2": ("8.6.1", "29.0.14206865", "8.11.1"),
    "4.8": ("8.13.2", "29.0.14206865", "8.14.5"),
}


def verify_template(version, zip_path):
    if version not in EXPECTED:
        raise ValueError(f"Unknown Godot engine version: {version}")
    with ZipFile(zip_path) as archive:
        config = archive.read("config.gradle").decode()
        wrapper = archive.read("gradle/wrapper/gradle-wrapper.properties").decode()

    def literal(key):
        pattern = rf'''(?m)^\s*{key}\s*:\s*["']([\d.]+)["']'''
        matches = re.findall(pattern, config)
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one {key} in Godot template")
        return matches[0]

    matches = re.findall(r"(?m)^distributionUrl=.*gradle-([\d.]+)-(?:bin|all)\.zip\s*$", wrapper)
    if len(matches) != 1:
        raise ValueError("Malformed Godot Gradle wrapper distribution")
    actual = (literal("androidGradlePlugin"), literal("ndkVersion"), matches[0])
    if actual != EXPECTED[version]:
        raise ValueError(f"Godot {version} template: expected AGP/NDK/Gradle {EXPECTED[version]}, found {actual}")
    return actual


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--template", required=True, type=Path)
    args = parser.parse_args()
    agp, ndk, gradle = verify_template(args.version, args.template)
    print(f"Godot {args.version} template: AGP={agp}, NDK={ndk}, Gradle={gradle}")
