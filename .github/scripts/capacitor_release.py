"""Resolve a registered Capacitor Android app, choose release versions and verify AAB."""
import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from godot_release import choose_code, version_codes, write_outputs, ANDROID, TARGET_SDK

def registered_app(registry, app):
    entry = json.loads(Path(registry).read_text()).get(app)
    if entry is None or not re.fullmatch(r"[A-Za-z0-9_-]+", app):
        raise ValueError(f"Unknown Capacitor app: {app}")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", entry["package"]):
        raise ValueError("Invalid registered package")
    if not re.fullmatch(r"[A-Z][A-Z0-9_]+", entry["secret_prefix"]):
        raise ValueError("Invalid signing-secret prefix")
    directory = Path(entry.get("project_dir", "."))
    if directory.is_absolute() or ".." in directory.parts or not re.fullmatch(r"[A-Za-z0-9_./-]+", str(directory)):
        raise ValueError("Invalid project directory")
    signing = entry.get("signing", "dedicated")
    if signing not in {"shared-kotlin", "dedicated"}:
        raise ValueError("Invalid signing profile")
    generated = entry.get("generated", False)
    if not isinstance(generated, bool):
        raise ValueError("Invalid generated-platform flag")
    return dict(repository="Persie0/" + app, package=entry["package"], project_dir=str(directory),
                secret_prefix=entry["secret_prefix"], signing=signing, generated=str(generated).lower())

def read_gradle(project, package):
    project = Path(project)
    candidates = [p for p in (project/"android/app/build.gradle", project/"android/app/build.gradle.kts") if p.is_file()]
    if len(candidates) != 1:
        raise ValueError("Expected exactly one Android app build file")
    path = candidates[0]
    source = path.read_text()
    clean = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    clean = re.sub(r"(?m)^\s*//[^\n]*$", "", clean)
    ids = re.findall(r'(?m)^\s*applicationId\s*(?:=\s*)?["\']([^"\']+)["\']\s*$', clean)
    if ids != [package]:
        raise ValueError("Gradle applicationId does not match registered app")
    codes = re.findall(r"(?m)^\s*versionCode\s*(?:=\s*)?(\d+)\s*$", clean)
    names = re.findall(r'(?m)^\s*versionName\s*(?:=\s*)?["\']([^"\']+)["\']\s*$', clean)
    if len(codes) != 1 or len(names) != 1:
        raise ValueError("Expected literal versionCode and versionName")
    return path, source, int(codes[0])

def configure(project, package, override="", publish=False):
    path, source, local = read_gradle(project, package)
    existing = []
    if publish:
        from google.oauth2 import service_account
        from publish_play import build_service, SCOPE
        raw = os.environ.get("SERVICE_ACCOUNT_JSON", "")
        if not raw:
            raise ValueError("SERVICE_ACCOUNT_JSON is missing")
        credentials = service_account.Credentials.from_service_account_info(json.loads(raw), scopes=[SCOPE])
        existing = version_codes(build_service(credentials), package)
    code = choose_code(local, existing, override, publish)
    name = datetime.now(timezone.utc).strftime("%Y.%m.%d.%H%M")
    source, n = re.subn(r"(?m)^(\s*versionCode\s*(?:=\s*)?)\d+\s*$", lambda m: m[1]+str(code), source)
    if n != 1: raise ValueError("Ambiguous versionCode")
    source, n = re.subn(r'(?m)^(\s*versionName\s*(?:=\s*)?)["\'][^"\']+["\']\s*$', lambda m:m[1]+json.dumps(name), source)
    if n != 1: raise ValueError("Ambiguous versionName")
    # Some generated projects omit targetSdkVersion in the app block.
    # Preserve explicit targets and use the repository's declared target for omitted ones.
    if not re.search(r"(?m)^\s*targetSdk(?:Version)?\b", source):
        variables = Path(project)/"android/variables.gradle"
        targets = re.findall(r"(?m)^\s*targetSdkVersion\s*=\s*(\d+)\s*$", variables.read_text()) if variables.is_file() else []
        if len(targets)!=1 or int(targets[0])<TARGET_SDK: raise ValueError("Missing supported target SDK")
        syntax = "targetSdk = " if path.suffix==".kts" else "targetSdkVersion "
        source, n = re.subn(r"(?m)^(\s*)defaultConfig\s*\{", lambda m:m[0]+"\n"+m[1]+"    "+syntax+targets[0],source)
        if n!=1: raise ValueError("Ambiguous defaultConfig")
    path.write_text(source)
    read_gradle(project, package)
    return code, name

def verify_bundle(bundle, manifest, package, code, name):
    root=ET.parse(manifest).getroot()
    if root.tag!="manifest" or root.get("package")!=package:
        raise ValueError("Wrong AAB package")
    if root.get(ANDROID+"versionCode")!=str(code) or root.get(ANDROID+"versionName")!=name:
        raise ValueError("Wrong AAB version")
    sdk=root.find("uses-sdk")
    if sdk is None or int(sdk.get(ANDROID+"targetSdkVersion","0"))<TARGET_SDK:
        raise ValueError("AAB targets an Android version below Play minimum")
    app=root.find("application")
    if app is None or app.get(ANDROID+"debuggable")=="true":
        raise ValueError("AAB is not a release application")
    with zipfile.ZipFile(bundle) as z:
        if not any(i.filename=="base/assets/public/index.html" and i.file_size for i in z.infolist()):
            raise ValueError("AAB is missing Capacitor web entry point")
        libs=[i.filename for i in z.infolist() if re.search(r"/lib/[^/]+/[^/]+\.so$",i.filename) and i.file_size]
        if libs and not any("/lib/arm64-v8a/" in p for p in libs):
            raise ValueError("Native AAB lacks arm64-v8a")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    cmd=parser.add_subparsers(dest="command",required=True)
    resolve=cmd.add_parser("resolve-app");resolve.add_argument("--registry",required=True);resolve.add_argument("--app",required=True);resolve.add_argument("--github-output",required=True)
    version=cmd.add_parser("configure");version.add_argument("--project",required=True);version.add_argument("--package",required=True);version.add_argument("--override",default="");version.add_argument("--publish",action="store_true");version.add_argument("--github-env",required=True)
    verify=cmd.add_parser("verify");verify.add_argument("--bundle",required=True);verify.add_argument("--manifest",required=True);verify.add_argument("--package",required=True);verify.add_argument("--code",required=True,type=int);verify.add_argument("--name",required=True)
    a=parser.parse_args()
    if a.command=="resolve-app": write_outputs(a.github_output,registered_app(a.registry,a.app))
    elif a.command=="configure":
        code,name=configure(a.project,a.package,a.override,a.publish)
        write_outputs(a.github_env,{"BUILD_NUMBER":code,"BUILD_NAME":name})
        print(f"Release version: {name} ({code})")
    else: verify_bundle(a.bundle,a.manifest,a.package,a.code,a.name)
if __name__=="__main__":
    try: main()
    except (ValueError, KeyError, OSError) as exc: sys.exit(f"Capacitor release error: {exc}")
