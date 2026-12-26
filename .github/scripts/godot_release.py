"""Validate a registered Godot app, configure its Android preset, and verify an AAB."""
import argparse
import configparser
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ANDROID = "{http://schemas.android.com/apk/res/android}"
MAX_CODE = 2_100_000_000
TARGET_SDK = 36


def registered_app(registry, app):
    entry = json.loads(Path(registry).read_text(encoding="utf-8")).get(app)
    if entry is None or not re.fullmatch(r"[A-Za-z0-9_-]+", app):
        raise ValueError(f"Unknown Godot app: {app}; add it to godot/apps.json")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", entry["package"]):
        raise ValueError("Invalid registered Android package")
    if not re.fullmatch(r"[A-Z][A-Z0-9_]+", entry["secret_prefix"]):
        raise ValueError("Invalid signing-secret prefix")
    project_dir = Path(entry.get("project_dir", "."))
    if project_dir.is_absolute() or ".." in project_dir.parts or "\n" in str(project_dir):
        raise ValueError("Project directory must be inside the app repository")
    preset = entry.get("preset", "Android")
    if not preset or "\n" in preset or "\r" in preset:
        raise ValueError("Invalid preset")
    signing = entry.get("signing", "dedicated")
    if signing not in {"shared-kotlin", "dedicated"}:
        raise ValueError("Invalid upload signing profile")
    install_revenuecat = entry.get("install_revenuecat", False)
    if not isinstance(install_revenuecat, bool) or (install_revenuecat and entry.get("billing") is not True):
        raise ValueError("RevenueCat installation requires a registered billing app")
    godot_version = entry.get("godot_version", "4.7.2")
    if godot_version not in {"4.7.2", "4.8"}:
        raise ValueError("Unsupported pinned Godot version")
    return dict(godot_version=godot_version, repository="Persie0/" + app, package=entry["package"],
                preset=preset, project_dir=str(project_dir),
                secret_prefix=entry["secret_prefix"], signing=signing,
                billing=str(bool(entry.get("billing", False))).lower(),
                install_revenuecat=str(install_revenuecat).lower())


def read_preset(project, preset, package, require_billing=False):
    project = Path(project)
    if not (project / "project.godot").is_file():
        raise ValueError("project.godot is missing")
    contents = (project / "project.godot").read_text(encoding="utf-8")
    features = re.search(r"^config/features\s*=\s*PackedStringArray\(([^\n]*)\)", contents, re.M)
    supported = {'"4.7"', '"4.8"'}
    pinned = os.environ.get("GODOT_VERSION")
    if pinned:
        if pinned not in {"4.7.2", "4.8"}:
            raise ValueError("Unsupported pinned Godot version")
        supported = {json.dumps(".".join(pinned.split(".")[:2]))}
    if not features or not any(v in features.group(1) for v in supported) or '"C#"' in features.group(1):
        raise ValueError("Project features do not match the supported pinned standard Godot runner")
    file = project / "export_presets.cfg"
    cfg = configparser.ConfigParser(interpolation=None, strict=True)
    cfg.optionxform = str
    cfg.read(file, encoding="utf-8")
    matches = [
        section for section in cfg.sections()
        if re.fullmatch(r"preset\.\d+", section)
        and cfg[section].get("platform") == '"Android"'
        and cfg[section].get("name") == json.dumps(preset)
    ]
    if len(matches) != 1 or matches[0] + ".options" not in cfg:
        raise ValueError("Expected exactly one registered Android export preset")
    section = cfg[matches[0] + ".options"]
    if section.get("package/unique_name") != json.dumps(package):
        raise ValueError("Android preset package does not match app registry")
    if section.get("architectures/arm64-v8a", "true") != "true":
        raise ValueError("Google Play release requires arm64-v8a")
    if int(section.get("gradle_build/target_sdk", '""').strip('"') or TARGET_SDK) > TARGET_SDK:
        raise ValueError("Preset needs a newer Android SDK than this pinned Godot runner")
    if require_billing:
        if "com.android.vending.BILLING" not in section.get("permissions/custom_permissions", ""):
            raise ValueError("Billing permission missing from registered billing app")
        if section.get("revenue_cat/enable_revenue_cat") != "true":
            raise ValueError("RevenueCat export plugin must be enabled")
        if not (project / "android/revenue_cat/revenue_cat.release.aar").is_file():
            raise ValueError("RevenueCat release AAR is missing")
    return file, cfg, section


def enable_revenuecat(project, preset, package):
    """Enable the installed plugin only on the registered Android AAB preset."""
    project = Path(project)
    file, cfg, section = read_preset(project, preset, package)
    if "com.android.vending.BILLING" not in section.get("permissions/custom_permissions", ""):
        raise ValueError("Billing permission missing from registered billing app")
    if not (project / "addons/godotx_revenue_cat/plugin.cfg").is_file():
        raise ValueError("RevenueCat editor plugin is missing")
    if not (project / "android/revenue_cat/revenue_cat.release.aar").is_file():
        raise ValueError("RevenueCat release AAR is missing")
    section["revenue_cat/enable_revenue_cat"] = "true"
    with file.open("w", encoding="utf-8") as output:
        cfg.write(output, space_around_delimiters=False)
    read_preset(project, preset, package, require_billing=True)


def version_codes(service, package):
    edits = service.edits()
    edit_id = edits.insert(packageName=package, body={}).execute()["id"]
    args = {"packageName": package, "editId": edit_id}
    try:
        codes = [int(x["versionCode"]) for x in edits.bundles().list(**args).execute().get("bundles", [])]
        codes += [int(x["versionCode"]) for x in edits.apks().list(**args).execute().get("apks", [])]
        for track in edits.tracks().list(**args).execute().get("tracks", []):
            for release in track.get("releases", []):
                codes.extend(int(v) for v in release.get("versionCodes", []))
        return codes
    finally:
        edits.delete(**args).execute()


def choose_code(local, existing=(), override="", publishing=False):
    local = int(local)
    highest = max([local, 0, *existing])
    if override:
        if not re.fullmatch(r"[0-9]+", override):
            raise ValueError("version_code must be a positive integer")
        code = int(override)
        if publishing and code <= max([0, *existing]):
            raise ValueError("Explicit version_code must exceed all existing Play codes")
        if code < local:
            raise ValueError("version_code must not downgrade the project version")
    else:
        code = highest + 1 if publishing else local
    if not 1 <= code <= MAX_CODE:
        raise ValueError("versionCode outside Google Play limits")
    return code


def configure(project, preset, package, code, name, signed, require_billing=False):
    file, cfg, section = read_preset(project, preset, package, require_billing)
    if not 1 <= code <= MAX_CODE or not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        raise ValueError("Invalid release version")
    section["version/code"] = str(code)
    section["version/name"] = json.dumps(name)
    section["gradle_build/use_gradle_build"] = "true"
    section["gradle_build/export_format"] = "1"  # Godot 4.7/4.8 enum: AAB
    section["gradle_build/target_sdk"] = json.dumps(str(TARGET_SDK))
    section["package/signed"] = str(signed).lower()
    with file.open("w", encoding="utf-8") as output:
        cfg.write(output, space_around_delimiters=False)


def verify_bundle(bundle, manifest, package, code, name, require_billing=False):
    root = ET.parse(manifest).getroot()
    if root.tag != "manifest" or root.get("package") != package:
        raise ValueError("AAB has the wrong package")
    if root.get(ANDROID + "versionCode") != str(code) or root.get(ANDROID + "versionName") != name:
        raise ValueError("AAB has the wrong version")
    sdk = root.find("uses-sdk")
    if sdk is None or int(sdk.get(ANDROID + "targetSdkVersion", "0")) < TARGET_SDK:
        raise ValueError("AAB targets an Android version below Play minimum")
    permissions = {x.get(ANDROID + "name") for x in root.findall("uses-permission")}
    if require_billing and "com.android.vending.BILLING" not in permissions:
        raise ValueError("Billing permission missing from actual AAB manifest")
    if require_billing:
        versions = [item.get(ANDROID + "value", "") for item in root.findall("./application/meta-data")
                    if item.get(ANDROID + "name") == "com.google.android.play.billingclient.version"]
        if len(versions) != 1 or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", versions[0]) or int(versions[0].split(".")[0]) < 8:
            raise ValueError("Actual AAB needs Play Billing Library 8.0.0 or newer (missing or outdated billingclient.version)")
        print(f"Verified Play Billing Library version: {versions[0]}")
    with zipfile.ZipFile(bundle) as archive:
        if not any(n.startswith("base/lib/arm64-v8a/") and n.endswith(".so") for n in archive.namelist()):
            raise ValueError("AAB has no arm64-v8a native library")
    print(f"Verified AAB: {package} {name} ({code}), target API {sdk.get(ANDROID+'targetSdkVersion')}, arm64-v8a")


def write_outputs(destination, entries):
    with open(destination, "a", encoding="utf-8") as output:
        for key, value in entries.items():
            output.write(f"{key}={value}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    resolve = commands.add_parser("resolve-app")
    resolve.add_argument("--registry", required=True)
    resolve.add_argument("--app", required=True)
    resolve.add_argument("--github-output", required=True)
    enable = commands.add_parser("enable-revenuecat")
    enable.add_argument("--project", required=True)
    enable.add_argument("--preset", required=True)
    enable.add_argument("--package", required=True)
    for cmd in ("version", "configure"):
        sub = commands.add_parser(cmd)
        sub.add_argument("--project", required=True)
        sub.add_argument("--preset", required=True)
        sub.add_argument("--package", required=True)
        sub.add_argument("--billing", action="store_true")
        if cmd == "version":
            sub.add_argument("--publish", action="store_true")
            sub.add_argument("--override", default="")
            sub.add_argument("--github-env", required=True)
        else:
            sub.add_argument("--code", type=int, required=True)
            sub.add_argument("--name", required=True)
            sub.add_argument("--signed", action="store_true")
    verify = commands.add_parser("verify")
    verify.add_argument("--bundle", required=True)
    verify.add_argument("--manifest", required=True)
    verify.add_argument("--package", required=True)
    verify.add_argument("--code", type=int, required=True)
    verify.add_argument("--name", required=True)
    verify.add_argument("--billing", action="store_true")
    args = parser.parse_args()
    if args.command == "resolve-app":
        write_outputs(args.github_output, registered_app(args.registry, args.app))
    elif args.command == "enable-revenuecat":
        enable_revenuecat(args.project, args.preset, args.package)
    elif args.command == "version":
        _, _, section = read_preset(args.project, args.preset, args.package, args.billing)
        local = int(section.get("version/code", "1"))
        existing = []
        if args.publish:
            from google.oauth2 import service_account
            from publish_play import build_service, SCOPE
            raw = os.environ.get("SERVICE_ACCOUNT_JSON", "")
            if not raw:
                raise ValueError("SERVICE_ACCOUNT_JSON is missing")
            credentials = service_account.Credentials.from_service_account_info(json.loads(raw), scopes=[SCOPE])
            existing = version_codes(build_service(credentials), args.package)
        code = choose_code(local, existing, args.override, args.publish)
        name = datetime.now(timezone.utc).strftime("%Y.%m.%d.%H%M")
        write_outputs(args.github_env, {"BUILD_NUMBER": code, "BUILD_NAME": name})
        print(f"Release version: {name} ({code})")
    elif args.command == "configure":
        configure(args.project, args.preset, args.package, args.code, args.name, args.signed, args.billing)
    else:
        verify_bundle(args.bundle, args.manifest, args.package, args.code, args.name, args.billing)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(f"Godot release error: {exc}")
