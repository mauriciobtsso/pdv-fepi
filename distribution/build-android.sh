#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
command -v gradle >/dev/null || { echo 'Instale Gradle 8.9 e JDK 17.'; exit 1; }
[[ -n "${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}" ]] || { echo 'Configure Android SDK 35 / ANDROID_HOME.'; exit 1; }
mkdir -p release
if [[ -n "${PDV_ANDROID_KEYSTORE:-}" ]]; then
  : "${PDV_ANDROID_STORE_PASSWORD:?}" "${PDV_ANDROID_KEY_ALIAS:?}" "${PDV_ANDROID_KEY_PASSWORD:?}"
  gradle -p android --no-daemon :app:assembleRelease
  cp android/app/build/outputs/apk/release/app-release.apk release/PDV_FEPI_0.15.0_android.apk
else
  gradle -p android --no-daemon :app:assembleDebug
  cp android/app/build/outputs/apk/debug/app-debug.apk release/PDV_FEPI_0.15.0_android_TESTE.apk
fi
