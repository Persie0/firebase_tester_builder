# Android toolchains (December 28, 2026)

For independent Flutter, Kotlin and Capacitor Android apps, the latest stable
published Android Gradle Plugin is **9.5.3**, and the latest stable NDK
side-by-side package is **30.0.16248370** (NDK r30). Use an explicit compatible
application build pin, and keep the verified wrapper and JDK appropriate to
the AGP/app. Flutter 3.50 requires AGP >=9.1.1. AGP 9.5 requires Gradle >=9.6.0;
do not install preview AGP or NDK versions to satisfy a production build.

The debug/release builders install every distinct explicit local module NDK pin,
application first. Flutter builds also install the default NDK declared by the
installed SDK's `FlutterExtension.kt` (28.2.13676358 in the checked SDK), even
when the application explicitly pins r30. Plugins from pub.dev such as `jni`
can independently select `flutter.ndkVersion`; installing r30 alone is not
sufficient. Do not rewrite third-party plugins or change application-first
`ANDROID_NDK_HOME`. Existing side-by-side packages are skipped. Unknown SDK
layouts retain the previous 29.0.14206865 fallback plus 28.2.13676358. The pin
scanner does not evaluate arbitrary Gradle scripts.

The shared debug and native Play runners use Java 21 for Gradle 8.5+ (including
standalone Gradle selected by the detector), preserving Java 17 for older or
unrecognized wrapper distributions. Generated Flutter projects and the
existing Capacitor build path use Java 21. This supports SDK 36 Robolectric
tests that require Java 21 without forcing it on older Gradle wrappers.
Explicit Godot engine toolchain Java 17 remains unchanged.


## Godot Android export templates

The stable Godot 4.8 official export template is tied to AGP **8.13.2**,
Gradle **8.14.5**, Kotlin **2.1.21**, SDK **36**, build tools **36.1.0**,
NDK **29.0.14206865**, and Java **17**. Older supported Godot 4.7.2 templates
use AGP 8.6.1 and Gradle 8.11.1, with the same NDK.
The release workflow verifies the template's embedded config and wrapper
against the supported engine-specific values before export. Do not patch
the official archive to claim an upgrade: its native Godot library was built
with the official toolchain. A true NDK upgrade requires a tested custom
native engine rebuild (including ABI/16 KiB page compatibility and plugin
validation), or a new official engine release with that toolchain.

Projects using Godot 4.8:
- harvestlaufer (Crop Rally), flowforge (Gridveer), trafficalchemist: shared
  Play release workflow uses the exact official Android Gradle template.
- tetrace_godot4, DriftBlast: Godot editor and project source only, no committed
  Android Gradle project; future Android exports use the matching template.
- JellySqueeze: debug runner uses the prebuilt official APK, so installing a
  newer NDK would neither compile nor alter the native engine. Gradle Android
  export, if enabled, must use the matching official template.
- airlinesimulator: desktop-only .NET project (no Android export).

References:
- https://dl.google.com/dl/android/maven2/com/android/tools/build/gradle/maven-metadata.xml
- https://dl.google.com/android/repository/repository2-3.xml
- https://developer.android.com/build/releases/agp-9-5-0-release-notes
- https://docs.flutter.dev/release/breaking-changes/android-build-tool-minimum-versions
- https://github.com/godotengine/godot/blob/4.8-stable/platform/android/java/app/config.gradle
- https://github.com/godotengine/godot/blob/4.8-stable/platform/android/java/build.gradle
- https://github.com/godotengine/godot/blob/4.8-stable/platform/android/java/gradle/wrapper/gradle-wrapper.properties
- https://github.com/godotengine/godot/blob/4.7.2-stable/platform/android/java/app/config.gradle
