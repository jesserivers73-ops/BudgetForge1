# BudgetForge V10 — Android preview source

This is the Android Studio project, not an APK. The existing V10 Personal HTML is embedded in a native Android WebView, with the original BudgetForge icon, local storage, native file picker/save and printing, and external product research links. Shared server hosting and sign-in are not bundled. Catalogs and policy calculations remain purchasing plans, not completed transactions. Live retailer retrieval remains credential- and provider-dependent; WebView API CORS compatibility needs a real device test.

## Easiest build on a computer
1. Install Android Studio (https://developer.android.com/studio), including Android SDK platform 36 and build tools 35.0.0. Use JDK 17 and Gradle 8.11.1 (Android Studio can configure these; there is no Gradle wrapper binary included). If needed, install Gradle 8.11.1 from https://gradle.org/releases/ and set Android Studio's Gradle distribution to that local installation.
2. Extract this ZIP. Open the BudgetForge_Android_Source folder (the folder with settings.gradle), allow Gradle sync.
3. Build a debug APK via Build > Generate App Bundles or APKs > Generate APKs (menu wording may vary), or run `gradle :app:assembleDebug` in a terminal with the SDK/JDK/Gradle configured.
4. The file is `app/build/outputs/apk/debug/app-debug.apk`. Copy it to an Android device, open it in Files and allow installs from that source only if you trust this build. Android security settings or device policy may prohibit sideloading. Disable that install permission afterward.

## Alternative: GitHub Actions (no local Android SDK)
Create a private GitHub repository, put the extracted project contents at its root, including the hidden `.github/workflows/android.yml` file, and push to main. The workflow can also be manually run in the Actions tab. If uploading in the web interface omits hidden files, create `.github/workflows/android.yml` explicitly and paste its contents. When the build succeeds, open its run and download the `BudgetForge-Android-test` artifact. Extract `BudgetForge_V10_test.apk` and its SHA256SUMS.txt. This process has not been run here. Do not upload credentials, real purchase data or signing keys.

## Before distributing
- Test the debug APK on actual Android devices, including offline startup, save/import CSV and JSON, print to PDF, rotation, large catalogs, policy review, and external browser links. Test live retailer calls only with authorized credentials; no key is bundled.
- Browser data does not automatically migrate into the Android app. Export a V10 personal backup or catalogs and import them inside the app. Keep the originals until verified. Android private app data is erased upon uninstall; export backups first.
- Use Android Studio's Generate Signed Bundle / APK wizard and create a private release signing key for trusted distribution. Keep that key and passwords offline and backed up. Use the same application ID and signing key for updates, increment versionCode. Debug APKs are for internal testing only and may have different signing keys on different build machines. For Google Play, build a signed Android App Bundle (AAB) and check current Play policies, target API requirements, developer verification and testing requirements before release.
- The package ID com.budgetforge.purchasing is a proposed ID; confirm ownership/uniqueness before public release. The app currently supports Android 8+ in the manifest, not verified on devices. SDK 36 and target 36 were selected for this preview. No server or paid licensing is implemented in the wrapper.

## Verification status
Source files and embedded JS syntax were checked locally. The Android SDK, Gradle and network access were unavailable in the authoring environment, so no APK was compiled, signed, installed or runtime-tested. The native Android wrapper and CI build are unverified until an actual build runs. Do not advertise this source as a tested Android release.
