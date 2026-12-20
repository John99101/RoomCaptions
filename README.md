# RoomCaptions

**Step 1: a local laptop microphone and large, live German or English captions.**
No account, cloud speech service, second device, or audio recordings. Signal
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
**Runtime is offline**. Open **http://127.0.0.1:8765/** on the same laptop.
If that port is in use, pass `--port 8766` to the server and use that port.
The server binds only to IPv4 loopback; a phone cannot join this prototype.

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

## Your room test

1. Test in both languages on the intended laptop and mic. Start with one
   speaker nearby, then use normal distance, quick hand-offs and room noise.
   Check for missed words and unwanted guesses, not just output speed.
2. Compare time from spoken onset to first draft versus stable text.
   This prototype does not guarantee a one-second response on a laptop.
3. Scroll back during speech, adjust size/theme, and return to live.
4. Unplug the mic or stop the local server. Confirm the warning appears
   within **3 seconds**. End the room and check no lines remain.
5. Record hardware, language, noise conditions, timings and incorrect text.
   Do not commit any conversation audio or transcripts.

No named/numbered speakers, enrollment, QR joining, or export yet.
The Small model, single-mic acoustics and conservative confidence heuristic
are not a substitute for in-room accuracy testing.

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
