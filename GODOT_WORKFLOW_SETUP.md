# Godot Android releases

Run **Godot Play Store Automation** in GitHub Actions. This is a shared Godot 4.7 workflow, separate from the Flutter, Kotlin and iOS workflows. The first registered app is `trafficalchemist` (`at.persie0.trafficalchemist`). To add another, register its repository, fixed Android package, preset name, signing profile and secret prefix in `godot/apps.json`; the same dispatch workflow builds it.

The pinned non-.NET Godot 4.7.2 editor and matching Android export templates are verified by SHA-256 and cached. The workflow uses JDK 17, the SDK/NDK/build-tools versions from the pinned export template, Gradle AAB export, Android target API 36, and arm64-v8a. It imports the project and runs `tests/run_checks.py` when present. It verifies the actual AAB package, version, target SDK, arm64 library, billing permission for registered billing apps and upload certificate before handing off to the existing shared Play uploader.

## Setup once

Traffic Alchemist uses the **existing Kotlin app upload key** from `Persie0/Audiobooster` (`app/key.jks`, alias `key` verified against `key.properties`). No new signing secrets or keys are required. The workflow reuses the builder repository's existing [Actions secrets](https://github.com/Persie0/firebase_tester_builder/settings/secrets/actions):

| Secret | Value |
|---|---|
| `PRIVATE_REPO_TOKEN` (or existing fallback token) | Access to the selected game and shared Kotlin signing repository |
| `STORE_PASSWORD` | Existing Kotlin keystore password |
| `KEY_PASSWORD` | Existing Kotlin private-key password |
| `SERVICE_ACCOUNT_JSON` | Existing Google Play publisher service account (must have access to this app) |

The RevenueCat public Android SDK key (`goog_...`) is supplied by the game repository in `config/revenuecat.cfg`; the workflow checks it without overwriting it or requiring an Actions secret. Do not commit any private RevenueCat API key.

New apps can explicitly select `"signing": "shared-kotlin"` when using this upload identity. For an app with its own registered upload key, choose `"signing": "dedicated"` (the default) and configure `<PREFIX>_UPLOAD_KEYSTORE_BASE64`, `<PREFIX>_UPLOAD_KEY_ALIAS` and `<PREFIX>_UPLOAD_PASSWORD` as before.

Godot exports an unsigned AAB, then JDK jarsigner applies the upload key using separate store/key password inputs for the Kotlin identity. The workflow verifies the signature and its certificate against the expected key, keeps the key outside the game, and removes the sparse checkout and temporary key before artifact upload. No key is included in artifacts or build caches. Never change the upload key of an already released app unless Play Console has registered the replacement. For a brand-new app, Google Play may require its first signed AAB to be uploaded manually before the publishing API is available.

## Release

1. Select the app (`trafficalchemist`), optional branch, and leave **publish_to_play** off for a validation build. With signing configured, the artifact is a signed AAB usable for manual upload; dedicated apps without signing configured produce an explicitly named UNSIGNED-validation-only artifact. The shared Kotlin profile requires its existing signing credentials.
2. Enable **publish_to_play** to upload to `internal` (internal testing) or `internalsharing`. A stable upload key and Play credentials are mandatory. No production rollout is performed. The versionCode defaults to the next value above the existing Play and project codes. A manual override is validated against existing codes.
3. Download the AAB artifact from the completed workflow. RevenueCat live purchasing requires the repository's public SDK key, provisioned Google Play products, and a store sandbox test.

The shared publisher handles the Play review query parameter and resumable upload recovery. A successful build alone does not mean Google Play accepted the upload.

References: [Godot 4.7 Android export guide](https://docs.godotengine.org/en/4.7/tutorials/export/exporting_for_android.html), [Godot 4.7.2 Gradle template configuration](https://github.com/godotengine/godot/blob/4.7.2-stable/platform/android/java/app/config.gradle), [Google Play target API policy](https://support.google.com/googleplay/android-developer/answer/11926878).
