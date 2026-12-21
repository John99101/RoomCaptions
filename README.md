# RoomCaptions

**Local German and English live captions, experimental speaker labels, and optional phone readers.**
No account, cloud speech service or audio recordings. One laptop works on its own; phones can read locally or through an opt-in remote reader. Signal
processing runs on the same computer in a dedicated local Whisper process.

## Linux: portable build

Extract the Linux x86-64 `tar.gz` into a writable folder and run:

```sh
cd RoomCaptions-Linux-x86_64
./run-linux.sh
```

No compiler, Git, installer or admin rights are needed. You need Python 3.11+,
a current Chrome/Chromium browser, an AVX2-capable x86-64 CPU and the system
runtime versions listed in the archive's `LINUX-BUILD.txt`. The first run
downloads the pinned ~190 MB model; after that, captions work offline.
Open **http://127.0.0.1:8765/** when the server is ready. This is not a
Linux ARM build. If the binary does not match your distribution, build
from source on that machine.

To reproduce the archive on x86-64 Linux, follow the source build below,
then run `python3 packaging/package-linux.py RoomCaptions-Linux-x86_64.tar.gz`.
The packager verifies the decoder and model hashes and checks that the
binary only links to approved OS and language runtimes.

## Build from source on your laptop

You need Git, a recent Chromium browser (Chrome or Edge), **Python 3.11+**,
**CMake 3.24+**, and a C++ compiler. On Windows, use Visual Studio 2022 Build
Tools with the **Desktop development with C++** workload and run the commands
from the **x64 Native Tools Command Prompt**. On Linux, GCC or Clang plus Make
works. The default x86-64 build uses AVX2, FMA, F16C, BMI2 and SSE4.2 (a recent
x64 laptop); no GPU is needed. The tested host was Linux x86-64, not Windows.

```sh
git clone https://github.com/John99101/RoomCaptions.git
cd RoomCaptions
python setup_engine.py
python roomcaptions.py
```

On Windows use `py -3` if `python` is unavailable; on Linux use `python3` if
needed. Setup downloads pinned source and about 190 MB of model weights,
checks their licenses and integrity, then compiles the CPU decoder.
**Microphone capture and transcription run locally**. Open **http://127.0.0.1:8765/** on the same laptop.
If that port is in use, pass `--port 8766` to the server and use that port.
The controller binds only to IPv4 loopback. Phone joining is off by default and
uses separate read-only listeners when configured.

Choose **English** or **Deutsch** before starting. Tell everyone that live
captions will be on, then click **Start room** and allow microphone access.
Choose the system's default microphone before starting. Draft captions can
change in place; low-confidence text may become `[unclear]`. Scroll up to
pause and use **Back to live** to resume. Text size and theme have visible
controls. If supported, the browser keeps the display awake and offers
installation from its menu; it still needs the local server running.

**End room** stops the mic and clears the lines. A lost mic or connection
shows a visual warning. Keep the page in the foreground while testing;
browsers can suspend capture or deny screen wake lock.

### Windows: if setup cannot find a build tool

Run `git --version` and `cmake --version` in the same terminal. If CMake
is missing, install [CMake 3.24+](https://cmake.org/download/) and enable the
PATH option, or pass its full location to `setup_engine.py --cmake`. Open a
fresh [x64 Native Tools Command Prompt](https://learn.microsoft.com/en-us/cpp/build/building-on-the-command-line/)
with the Visual Studio **Desktop development with C++** workload installed
before running setup. The source ZIP contains source, not a prebuilt decoder.

## Optional German Accuracy mode

**Fast** remains the default. To compare it with a larger local model, stop
the server, then run from the updated source folder:

```sh
python setup_engine.py --download-german-accuracy
python roomcaptions.py --german-accuracy
```

This downloads ~539 MB once and verifies the pinned MIT Whisper Large v3
Turbo weights. It reuses the already built decoder; no recompilation is needed
for an existing Step 1 build. The optional server keeps both models loaded
to allow switching between rooms, so expect higher memory use. Accuracy uses Fast drafts and rechecks the final
line with Medium. Final captions can take longer. No audio
or captions are sent off-device.

Refresh the page, choose **Deutsch**, then choose **Fast** or **Accuracy**
before starting a room. End the room before changing modes. English always
uses Fast. On a slower laptop, Accuracy may lag; start the server without
the flag to run Fast only. A larger model is not a guarantee of correct
dialect or mixed-language transcription.

Compare the same short phrases at the same mic distance. Test regional
Standard German, non-native accents, and dialect separately rather than
combining them. Note missed/wrong words, first readable draft time, and
stable caption time for each. The app does not save audio; for a room test,
have each participant repeat the phrase rather than enabling recordings.

## Speakers and optional voice profiles

- A final line gets an anonymous speaker label when the microphone audio
  supplies consistent acoustic features. Drafts and ambiguous audio show
  **Unknown**. Click a numbered label to rename it for this room; its earlier
  lines update too. Grouping uses short audio windows and natural pauses, not
  independent separation of overlapping voices.
- Ask participants before enabling the microphone. Each person who wants a
  voice profile must enter their own name and explicitly consent. In
  **Speaker labels and voice profiles**, click **Enroll my voice**, then
  read aloud or speak normally for about 30 seconds; others should stay quiet.
  The app aims for 24 seconds of usable single-speaker audio, pauses captions
  during enrollment and saves no recording.
- A suggested profile is always labelled **Maybe**. The experimental acoustic
  method uses original signal-processing code, not a pretrained speaker model.
  It can split one person into multiple labels, mix similar voices, or abstain.
  Only use manual names when a person can confirm who spoke.
- **Delete profile** removes its voice vector and clears past automatic
  name suggestions. Manual labels are separate. Ending the room discards
  all profiles, names, labels and captions.

## Join on a phone: private Wi-Fi or remote

The laptop always runs Whisper and handles the microphone and temporary
voice profiles. Reader modes are **off by default**. When enabled they
share live caption text and displayed speaker labels with invite holders,
not audio or voice fingerprints. Tell participants before sharing captions
outside the room. Keep the controller at `http://127.0.0.1:8765/` **on the laptop**.
Never proxy or port-forward its port.

Start a room, expand **Invite a reader**, choose a connection and expiry, then
create a QR or copy the link. Links can be forwarded, so share them privately
and use **Revoke** when a reader leaves. Changing the expiry selector affects
new invites only. Ending the room or losing the microphone invalidates all
invites. A revoked link cannot retract text someone has already seen.

### Private hotspot, no certificate

Put the laptop and phones on a private Wi-Fi network or hotspot you control.
Make sure devices can reach one another and use the laptop's actual private
IPv4 address on that network. No internet is needed once the speech model is
installed:

```powershell
python roomcaptions.py --hotspot-host 192.168.1.23 --hotspot-port 8767
```

Open the host controls as usual and choose the hotspot option. This mode is
**unencrypted**: the invite and captions can be observed on the network.
Use it for private testing only, not public Wi-Fi or sensitive conversations.
Restrict the Windows firewall rule to the private subnet and chosen port;
do not allow it through the public profile or forward it on your router.

### Join on a phone over trusted HTTPS

For encrypted local-only use, have your network administrator provide a
certificate chain and matching private key for the laptop's private IPv4 address.
The certificate needs that address as an IP Subject Alternative Name, and the
phone must trust the chain. Do not bypass warnings, commit the key, or
port-forward this port.

```powershell
python roomcaptions.py --lan-host 192.168.1.23 --lan-port 8766 --lan-cert "C:\certs\room-chain.pem" --lan-key "C:\certs\room-key.pem"
```

### Private remote readers via Tailscale Serve

Install and configure Tailscale separately on the host and grant readers access
to the host in your tailnet. Enable HTTPS for Serve. Use the actual machine name
and tailnet name from [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve),
not the example below. Do **not** use Funnel. Run the two commands in separate
terminals on the laptop:

```powershell
python roomcaptions.py --tailscale-origin https://your-laptop.your-tailnet.ts.net --tailscale-port 8768
```

```powershell
tailscale serve 8768
```

Invite readers using the Tailscale connection option. Tailscale handles HTTPS;
RoomCaptions exposes only its read-only upstream on loopback. Stop Serve when
finished. No Tailscale software is bundled or installed by RoomCaptions.

### Remote guests via an HTTPS tunnel

Use a dedicated HTTPS hostname on a named tunnel. For example, follow the
[Cloudflare Tunnel setup guide](https://developers.cloudflare.com/tunnel/get-started/)
and map `captions.example.com` to **only** `http://127.0.0.1:8769` on the laptop.
Replace the example hostname in both the tunnel and RoomCaptions configuration:

```powershell
python roomcaptions.py --guest-origin https://captions.example.com --guest-port 8769 --allow-guest-link
```

Keep the configured hostname in the upstream `Host` header and preserve
`Origin` and reader authentication headers. Disable caching for this hostname,
including `/api/*`, and do not configure logging of captions, response bodies
or authentication headers. Prefer an identity allowlist (for example
Cloudflare Access) for browser guests, plus a short RoomCaptions invite.
If an identity gate redirects to sign-in, have readers complete sign-in in
their browser, then reopen the original full invite. Browser sessions do not
transfer to the native Android viewer. Without an identity gate, **anyone holding a valid invite**
can read until it expires or you revoke it. The tunnel provider handles
caption traffic. This is not the offline mode. Disable the tunnel after use.
RoomCaptions doesn't install, configure, or manage an external provider.

You can combine listener flags with distinct ports and add `--german-accuracy`
if you already installed the larger local model. Always use trusted HTTPS
for remote readers. Do not open firewall ports for the two loopback upstreams.

### Android viewer

The Android app is a separate, read-only caption viewer. Start the room on
the laptop and use the **same invite link** as the browser. The app does not
turn the phone into a microphone. A guest site that requires browser sign-in
should be opened in the phone's browser instead. See [the Android build
instructions](android/README.md) for installing a test build.

## Your room test

1. Test in both languages on the intended laptop and mic. Start with one
   speaker nearby, then use normal distance, quick hand-offs and room noise.
   Check for missed words and unwanted guesses, not just output speed.
2. Compare time from spoken onset to first draft versus stable text.
   This prototype does not guarantee a one-second response on a laptop.
3. Scroll back during speech, adjust size/theme, and return to live.
4. Seat four people around the table for ten minutes. Compare labels with
   an observer's reference for non-overlapping lines; separately count
   incorrect names, unknowns, and speaker-label delays. Include one person
   who never enrolled. The 90% accuracy target is not yet verified.
5. Join on a phone, then unplug the mic or stop the local server. Confirm
   the visible warning appears within **3 seconds**. End the room and
   confirm the invite stops working and no lines or profiles remain.
6. Record hardware, language, noise conditions, timings and incorrect text.
   Do not commit any conversation audio or transcripts.

No captions export is implemented. Speaker labels and automatic names are
experimental; use in-room testing rather than relying on them as identities.

## Development checks

```sh
python -m unittest discover -s tests -v
python setup_engine.py --check
```

The HTTP tests use a deterministic fake decoder for isolation, lifecycle,
error paths and partial-to-final updates. The separate [smoke report](TESTING.md)
describes the real local engine/browser checks. License inventory:
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

Conversation samples and lines stay in bounded memory and are not written
to app files, caches, request logs, or analytics. Room shutdown removes
active state and drops old queued results; no export is implemented. As with
other locally processed data, this isn't a guarantee against OS memory dumps,
swap, browser extensions or screen recording.
