#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")"
: "${ANDROID_HOME:?Set ANDROID_HOME to the Android SDK directory}"
bt="${RC_ANDROID_BUILD_TOOLS:-$ANDROID_HOME/build-tools/35.0.0}"
platform="$ANDROID_HOME/platforms/android-35/android.jar"
signing_dir="${RC_ANDROID_SIGNING_DIR:-${HOME}/.roomcaptions-test}"
out="$PWD/build"
jdk="${JAVA_HOME:+$JAVA_HOME/bin/}"
mkdir -p "$out" "$signing_dir"
work="$(mktemp -d "$out/.apk-build.XXXXXXXX")"
trap 'rm -rf "$work"' EXIT
mkdir "$work/classes" "$work/dex"
"${jdk}javac" --release 8 -cp "$platform" -d "$work/classes" src/org/roomcaptions/reader/*.java
"${jdk}jar" cf "$work/classes.jar" -C "$work/classes" .
"$bt/d8" --min-api 26 --lib "$platform" --output "$work/dex" "$work/classes.jar"
"$bt/aapt2" compile --dir res -o "$work/res.zip"
"$bt/aapt2" link -I "$platform" --manifest AndroidManifest.xml -o "$work/base.apk" "$work/res.zip"
(cd "$work/dex"; zip -q -0 "$work/base.apk" classes.dex)
"$bt/zipalign" -f -p 4 "$work/base.apk" "$work/aligned.apk"
key="$signing_dir/roomcaptions-test.p12"
if [ ! -f "$key" ]; then
    (umask 077; "${jdk}keytool" -genkeypair -keystore "$key" -storetype PKCS12 \
        -storepass android -alias roomcaptions-test -keyalg RSA -keysize 2048 -validity 3650 \
        -dname 'CN=RoomCaptions Test Build')
fi
apk="$work/RoomCaptions-Reader-test.apk"
"$bt/apksigner" sign --ks "$key" --ks-pass pass:android --ks-key-alias roomcaptions-test \
    --out "$apk" "$work/aligned.apk"
"$bt/apksigner" verify --verbose --print-certs "$apk"
"$bt/zipalign" -c -p 4 "$apk"
mv -f "$apk" "$out/"
(cd "$out"; sha256sum RoomCaptions-Reader-test.apk > RoomCaptions-Reader-test.apk.sha256)
