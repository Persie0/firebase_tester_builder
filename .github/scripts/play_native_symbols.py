"""Configure release symbol extraction and diagnose missing AAB symbol metadata."""
import argparse
import re
import subprocess
from pathlib import Path
from zipfile import ZipFile

PREFIX = "BUNDLE-METADATA/com.android.tools.build.debugsymbols/"


def configure(path):
    source = path.read_text(encoding="utf-8")
    without_comments = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    without_comments = re.sub(r"(?m)^\s*//[^\n]*$", "", without_comments)
    if re.search(r"\bdebugSymbolLevel\b\s*(?:=\s*|\s+)[\"'](?:FULL|SYMBOL_TABLE)[\"']",
                 without_comments):
        print(f"Existing native symbol setting preserved: {path}")
        return
    quote = '"' if path.suffix == ".kts" else "'"
    statement = (
        "\n// CI: attach native crash symbols to the Google Play app bundle.\n"
        f"android.buildTypes.getByName({quote}release{quote})"
        f".ndk.debugSymbolLevel = {quote}SYMBOL_TABLE{quote}\n"
    )
    path.write_text(source + statement, encoding="utf-8")
    print(f"Enabled native SYMBOL_TABLE debug symbols in {path}")


def has_symbols(path):
    try:
        result = subprocess.run(["readelf", "-WS", str(path)], text=True,
                                capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return bool(re.search(r"\s\.(?:symtab|debug_info|zdebug_info)\s", result.stdout))


def inspect(bundle, roots):
    with ZipFile(bundle) as archive:
        entries = [item.filename for item in archive.infolist() if item.file_size]
    native = {
        (parts[-2], parts[-1])
        for entry in entries if entry.endswith(".so")
        for parts in [entry.split("/")] if len(parts) == 4 and parts[1] == "lib"
    }
    symbols = {
        (parts[-2], parts[-1].removesuffix(".dbg").removesuffix(".sym"))
        for entry in entries if entry.startswith(PREFIX)
        and entry.endswith((".dbg", ".sym"))
        for parts in [entry.split("/")] if len(parts) >= 4
    }
    if not native:
        print("No native libraries found in AAB; native symbols are not required.")
        return
    if symbols:
        print(f"Play AAB includes {len(symbols)} native debug symbol file(s).")
    missing = native - symbols
    if not missing:
        return
    # Inspect unstripped release inputs, never the deliberately stripped AAB
    # payload. AGP's mergeReleaseNativeLibs output includes dependencies.
    candidates = {}
    for root in roots:
        for directory in (root / "intermediates/merged_native_libs",):
            if not directory.is_dir():
                continue
            for path in directory.rglob("*.so"):
                relative = path.relative_to(directory)
                if not any("release" in part.lower() for part in relative.parts[:-2]):
                    continue
                key = (path.parent.name, path.name)
                if key in missing:
                    candidates.setdefault(key, []).append(has_symbols(path))

    recoverable, stripped, unknown = [], [], []
    for key in sorted(missing):
        values = candidates.get(key, [])
        label = "/".join(key)
        if True in values:
            recoverable.append(label)
        elif values and all(value is False for value in values):
            stripped.append(label)
        else:
            unknown.append(label)
    if stripped:
        print(f"::notice::{len(stripped)} native libraries were already stripped "
              "before packaging; obtain matching unstripped binaries from their supplier "
              "for native crash symbolication.")
        print("Already stripped: " + ", ".join(stripped))
    if recoverable:
        print(f"::warning::{len(recoverable)} native libraries have recoverable symbols "
              "but no matching AAB metadata: " + ", ".join(recoverable))
    if unknown:
        print(f"::warning::Could not verify native symbol availability for {len(unknown)} "
              "libraries missing AAB metadata: " + ", ".join(unknown))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    config = sub.add_parser("configure")
    config.add_argument("build_file", type=Path)
    scan = sub.add_parser("inspect")
    scan.add_argument("bundle", type=Path)
    scan.add_argument("roots", type=Path, nargs="*")
    args = parser.parse_args()
    if args.command == "configure":
        configure(args.build_file)
    else:
        inspect(args.bundle, args.roots)


if __name__ == "__main__":
    main()
