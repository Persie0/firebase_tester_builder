# Godot Android releases

Run **Godot Play Store Automation** in GitHub Actions. This is a shared Godot 4.7 workflow, separate from the Flutter, Kotlin and iOS workflows. The first registered app is `trafficalchemist` (`at.persie0.trafficalchemist`). To add another, register its repository, fixed Android package, preset name and signing-secret prefix in `godot/apps.json`; the same dispatch workflow builds it.

The pinned non-.NET Godot 4.7.2 editor and matching Android export templates are verified by SHA-256 and cached. The workflow uses JDK 17, the SDK/NDK/build-tools versions from the pinned export template, Gradle AAB export, Android target API 36, and arm64-v8a. It imports the project and runs `tests/run_checks.py` when present. It verifies the actual AAB package, version, target SDK, arm64 library, billing permission for registered billing apps and upload certificate before handing off to the existing shared Play uploader.

## Setup once

In [the builder repository Actions secrets](https://github.com/Persie0/firebase_tester_builder/settings/secrets/actions), configure:

| Secret | Value |
|---|---|
| `TRAFFICALCHEMIST_UPLOAD_KEYSTORE_BASE64` | Base64 of the existing upload keystore for this Play app. For a brand-new app, create and securely back up a dedicated key before first upload. |
| `TRAFFICALCHEMIST_UPLOAD_KEY_ALIAS` | Alias inside the upload keystore |
| `TRAFFICALCHEMIST_UPLOAD_PASSWORD` | Godot uses one password for both the keystore and key; they must match |
| `TRAFFICALCHEMIST_REVENUECAT_ANDROID_KEY` | Optional public RevenueCat Android SDK key (`goog_...`), not a private API token |
| `SERVICE_ACCOUNT_JSON` | Existing Google Play publisher service account (must have access to this app) |

The target game is checked out using the shared private-repository token. Signing keys are decoded into the runner's temporary directory only, passed through Godot's environment-variable interface, removed after the workflow, and never committed or included in artifacts. Do not generate a different signing key for an already released app. For a brand-new app, Google Play may require its first signed AAB to be uploaded manually before the publishing API is available.

## Release

1. Select the app (`trafficalchemist`), optional branch, and leave **publish_to_play** off for a validation build. With signing configured, the artifact is a signed AAB usable for manual upload; without signing configured, the artifact is explicitly named UNSIGNED-validation-only.
2. Enable **publish_to_play** to upload to `internal` (internal testing) or `internalsharing`. A stable upload key and Play credentials are mandatory. No production rollout is performed. The versionCode defaults to the next value above the existing Play and project codes. A manual override is validated against existing codes.
3. Download the AAB artifact from the completed workflow. RevenueCat live purchasing requires the public SDK key, provisioned Google Play products, and a store sandbox test.

The shared publisher handles the Play review query parameter and resumable upload recovery. A successful build alone does not mean Google Play accepted the upload.

References: [Godot 4.7 Android export guide](https://docs.godotengine.org/en/4.7/tutorials/export/exporting_for_android.html), [Godot 4.7.2 Gradle template configuration](https://github.com/godotengine/godot/blob/4.7.2-stable/platform/android/java/app/config.gradle), [Google Play target API policy](https://support.google.com/googleplay/android-developer/answer/11926878).
