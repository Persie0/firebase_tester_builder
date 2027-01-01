# Debug Create App

`Debug Create App` builds a debug APK for a selected GitHub repository and publishes it as a prerelease on that repository's GitHub Releases page.

Workflow: `.github/workflows/debug_create_app.yml`

## Inputs

- `app` — repository name, for example `3dimageapp`
- `owner` — repository owner, defaults to `Persie0`
- `branch` — optional branch, tag, or SHA; empty uses the target repository default branch
- `upgrade_appodeal` — refresh the Appodeal Flutter fork explicitly; defaults to false (push triggers use normal resolution)
- `project_dir` — optional Flutter, Capacitor, or Gradle Android project subfolder; autodetected when omitted (for example `kotlin-android`)

## Supported Android project layouts

The workflow detects and builds:

- Flutter projects (`pubspec.yaml`), including nested app roots
- npm-based Capacitor Android projects with committed native project and package lock (e.g. `scienceworkout`): Node from `.nvmrc` or 24, JDK 21, native web build and Android sync before Gradle
- Android projects with an `android/gradlew` wrapper
- Android projects with a root `gradlew` wrapper
- Android projects without a committed wrapper but with Gradle settings under `android/`
- Android projects without a committed wrapper but with Gradle settings at repository root
- Nested Gradle projects such as `SkipSilencePlayer/kotlin-android/` (including Kotlin and Gradle Kotlin DSL)

For multiple nested apps, a unique directory matching the repository name is selected automatically (e.g. `apps/yoyilloall`). Otherwise provide `project_dir` explicitly. For Flutter/Capacitor projects use the app root or its `android/` directory. The reusable workflow retains its existing Gradle/Flutter detection.

Rust-backed projects automatically install Android Rust targets. Native/CMake projects automatically install an NDK. The default native fallback is NDK `28.2.13676358` when a project does not declare an NDK version.

## Release credentials

For private target repositories and cross-repository Release publishing, configure one of these Actions secrets in `firebase_tester_builder`:

1. `GH_RELEASE_TOKEN` — preferred. A fine-grained token scoped only to the repositories that may be built, with **Contents: Read and write**.
2. `GH_TOKEN` — fallback. It must have the same Contents write permission if Releases should be published.

A token with repository read access only can checkout and build an app, but GitHub will return HTTP 403 when the workflow attempts to create the target Release.

## Output

For target commit `<sha>` the workflow:

1. builds the debug APK;
2. uploads an Actions artifact named `<app>-debug-<short-sha>` for 3 days;
3. creates or updates target-repository prerelease `debug-<short-sha>`;
4. uploads `<app>-debug.apk` to that Release.

The APK is a debug/test build and is intentionally marked as a prerelease.

## Safer per-repository alternative

`debug_build_release_reusable.yml` is a reusable version of the same pipeline. A target repository can call it with its own `GITHUB_TOKEN` and `permissions: contents: write`, avoiding any cross-repository write token. This requires GitHub-hosted Actions runners to be available for the target repository.

## Capacitor Android

A Capacitor root with its package lock, CLI/core/Android dependencies and Android
Gradle project is detected automatically. The native web build is selected from
the repository's mobile/build:native/build scripts and synced for Android only.
If the Android platform is absent, a unique lockfile-backed Capacitor root can
also be generated with the installed CLI; specify project_dir for ambiguity.
The current Little Bible (Persie0/biblestories) Flutter root requires
`node prepare.mjs` before Flutter commands. Both debug APK workflows install
Node 24 and run the checked-out app's actual generator in the detected Flutter
project root, before tests or APK assembly. The generator's failure or missing
nonempty key/stages/catalog stops the build. Its generated key, sealed stages
and static content remain in the runner workspace; the workflow still uploads
only the intended debug APK, not those files or source scripts. Other Flutter
apps are unchanged. Old Little Bible Capacitor branches (biblestories/mobile)
retain their Android-only branding and release minification adapter. Existing
Flutter, Godot and Kotlin release automation are separate. For signed Play AABs see [Capacitor release setup](../CAPACITOR_WORKFLOW_SETUP.md).

## Build caches and Flutter SDK

Both debug entrypoints resolve the latest stable Flutter SDK each run rather
than pinning a version. The central build caches the SDK for Persie0 apps only;
Dart pub caching is disabled to avoid a separate archive for each lockfile.
Gradle wrapper and standalone builds now both use Gradle setup, with enhanced
caching and local build-cache outputs excluded in the public central builder.
External-owner targets cannot read or write this shared Gradle cache.
The reusable workflow caches within the caller repository, not the central
builder; private callers use the basic cache provider and a 4 GiB Gradle heap.
Public Flutter jobs use a 6 GiB heap and concurrent Gradle workers, while
preserving unrelated app properties. Each Flutter build resolves dependencies
once, with optional `upgrade_appodeal` (also available to reusable callers),
then uses that resolution for tests and debug assembly.
