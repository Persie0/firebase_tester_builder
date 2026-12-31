# Android projects in subfolders (Kotlin)

Kotlin **debug** and **release** builds use separate workflows again.

| Workflow | Purpose |
| --- | --- |
| `debug_create_app.yml` | Build a debug APK for any chosen GitHub repository; upload an Actions artifact and target-repository prerelease |
| `debug_build_release_reusable.yml` | Reusable debug APK/release publisher for caller repositories |
| `play_kotlin_auto.yml` | Kotlin **release only**: AAB artifact and optional Google Play upload |
| `play_auto.yml` | Flutter releases |
| `app_store_auto.yml` | iOS releases |

Standalone project-validation/checking workflows remain removed.

## Kotlin subfolder support

All Kotlin Gradle workflows use `.github/scripts/detect_android_project.py` to find `settings.gradle[.kts]` and `app/build.gradle[.kts]`, plus Kotlin source files in `app/src` for the Kotlin Play release workflow.

Supported layouts include:

- Gradle project at the repository root
- `android/`
- `kotlin-android/` — used by `Persie0/SkipSilencePlayer`
- `kotlin/` — used by `Persie0/scienceworkout` (RepLab)
- `apps/player/android/` and similar deeper layouts

The project wrapper is used if available; otherwise standalone Gradle is configured. Root and `android/` take priority when more than one Gradle app exists; otherwise, pass `project_dir` to explicitly select one.

## SkipSilencePlayer

**Debug APK:** Actions → **Debug Create App**, set `app=SkipSilencePlayer`, `owner=Persie0`, and leave `project_dir` blank or set `kotlin-android`. The workflow builds `:app:testDebugUnitTest :app:assembleDebug` and publishes a debug APK artifact/prerelease.

**Release AAB:** Actions → **Kotlin Play Store Automation**, choose `app=SkipSilencePlayer`, leave `project_dir` blank or set `kotlin-android`. The workflow uses the app's existing upload keystore and the shared `STORE_PASSWORD` / `KEY_PASSWORD` secrets, Java 21 and Android SDK 37.0. Set `publish_to_play=false` to build a signed test AAB without uploading to Play; enable `build_apk` for a signed universal APK, or `run_tests` for Firebase Test Lab Robo tests. Set `publish_to_play=true` and `play_track=internal` only after the app listing, service account, signing identity and permission declarations are ready. The Play workflow resolves the next versionCode automatically. Artifact-only mode retains the source versionCode.

Skip Silence diagnostics are disabled unless the app-specific `SKIP_SILENCE_GLITCHTIP_DSN` secret and matching project ID/slug variables are configured (see [GlitchTip setup](kotlin-glitchtip.md)).

## ScienceWorkout (RepLab)

**Current native Android release:** Actions → **Kotlin Play Store Automation**, choose `app=scienceworkout`. Leave `project_dir` blank or use `kotlin`; the builder requires `kotlin/` and verifies `applicationId=at.persie0.replab` and the shared catalog/model inputs. The archived `old/` Capacitor tree is not a native release target. The legacy Capacitor workflow remains available for explicitly selected compatible older branches; both workflows are manual (`workflow_dispatch`), neither is scheduled.

For validation, explicitly set **`publish_to_play=false`**. The workflow retains the source versionCode, runs unit tests and release lint, requires the existing global 25% R8 gate, builds a signed AAB with the same shared upload identity already registered for legacy RepLab, and optionally builds a universal APK (`build_apk=true`) or runs the Firebase Test Lab (`run_tests=true`). The temporary key is cleaned up and the signed AAB's certificate, application ID and versionCode are checked before artifacts or Play upload. If the optional project-held Gradle signing configuration has already signed the AAB, the builder verifies that exact single signature and expected certificate instead of signing twice; incomplete or multiple signatures fail closed. The app must have a passing optimized release build; no broad keep rules or gate exceptions are added. ScienceWorkout now has app-managed release Sentry initialization. The builder does not inject, copy, or log its DSN; runtime crash tracking is preserved. Its mapping upload is deferred until the server project slug is verified and the matching ProGuard UUID is generated and embedded in the AAB. This means obfuscated stack traces may not be symbolicated by GlitchTip yet. Other configured apps retain the existing mapping workflow.

Only select `publish_to_play=true` when the signed native release has passed validation and the matching Play app/service account is ready. This invokes the same existing automatic Play versionCode handling and internal/internal-sharing tracks; no production track or live publication is triggered merely by adding the app to this workflow.

Existing configured Kotlin apps use the previous release signing, Play version selection, EULA refresh, R8 verification, GlitchTip mapping uploads, and optional Firebase Test Lab when `publish_to_play=true`.

No debug APK build is performed by the Kotlin Play release workflow. No separate validation/checking Actions have been restored.
