# RoomCaptions Reader for Android

This is a test viewer for Android 8 (API 26) and later. It does not record, transcribe, enroll voices, or request microphone or camera permissions. The RoomCaptions host still runs the laptop's microphone and Whisper.

1. Start a room on the host and create a reader invite. Copy the full invite link, including the part after `#`. You can use the stock Camera app to scan the QR and copy its link, or copy a link shared by the host. A browser may remove the token from its address bar after joining; copy the **original** link.
2. Open **RoomCaptions Reader**, paste the link, then tap **Join**. Use **A− / A+** to adjust caption size.
3. For an HTTP hotspot invite, the app asks before connecting. Only accept on private Wi-Fi you trust: nearby network users may be able to read captions or copy invitations. Private Tailscale HTTPS and HTTPS guest links use Android's normal certificate validation. A guest gateway that prompts for interactive login (such as Cloudflare Access) requires the browser instead; the APK does not share browser cookies. Browser-trusted, user-installed private CAs may not be trusted by the APK: it uses the Android system CA store and does not provide a certificate bypass. For privately issued LAN HTTPS certificates, use a browser that already trusts the issuing CA.
4. **Leave**, room expiry, and moving the app to the background clear the viewer. Rejoin using a valid invite to resume. The app does not intentionally save the invite or captions. If you copied an invite, the clipboard is managed by Android outside the app.

## Build a test APK

From Linux (or WSL), install JDK 17+ and Android SDK Platform 35 and Build-Tools 35.0.0 with the Android SDK Manager. Set `ANDROID_HOME` and optionally `JAVA_HOME`, then run `bash android/build-test-apk.sh`. Output is `android/build/RoomCaptions-Reader-test.apk` and its SHA-256 file. This contains no third-party Android runtime libraries.

The build is signed using a local **test** key kept outside the repository. Do not publish it to the Play Store or use that key for releases. To install on a consenting device, open the APK using Android's installer or run `adb install <apk>` on a device you control. If a previous test build has the same package name but a different signer, uninstall that earlier test build first. Only install an APK from a trusted source; check the checksum before side-loading.

Run the pure-Java invite parsing checks with `bash android/test-host.sh` (Linux and JDK 17+). A physical-phone check is still needed for sideloading, TalkBack, hotspot joining, live captions and the private VPN/guest-reader connection.
