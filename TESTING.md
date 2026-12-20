# Step 1 verification

Verified locally on Linux x86-64 on an AMD EPYC 9V74 cloud host using four
decoder threads. These were synthetic offline fixtures, not a room test.
Chromium and synthetic speech generators were development-only; they aren't
parts of the shipped application. No audio fixtures are committed.

| Check | Result |
|---|---|
| Fresh CPU-only decoder build and MIT allowlist/source/weights check | Passed. Dynamic linkage showed only OS/C/C++ runtime libraries. |
| Six HTTP/lifecycle unit tests | Passed: drafts update in place, session timeout, session cleanup, one mic, local request checks, quiet input and visible decoder failure. |
| Real-time synthetic English through local HTTP + native model | First draft ~1.5 s after the start of the fixture feed; final line ~7.3 s (5.8 s fixture including 1 s of padding). The expected sentence was transcribed. |
| Real-time synthetic German through local HTTP + native model | First draft ~1.5 s after the start of the fixture feed; final line ~7.8 s (5.4 s fixture including 1 s of padding). The library and Monday statements came through; the short greeting contained a wrong word in the final output. |
| Headless Chromium, logged-out, fake mic fed from each WAV | The complete page → browser audio → local HTTP → Whisper → page path showed English and German drafts. First visible line ~1.3 s after the browser displayed “Live captions are on” in both runs. First visible line may be a partial result. |
| Microphone stopped | Browser warning appeared ~0.23 s after programmatically stopping the capture track; the server's missing-frame watchdog independently reported a drop in ~2.2 s. |
| Reader controls and network | In a narrow viewport the font-size selector and light mode changed the UI. Ending/interruption cleared the lines. Browser requests during the smoke test stayed on the loopback origin. |

The initial Base checkpoint dropped most of the synthetic German sentence.
The pinned multilingual Small checkpoint kept substantially more of it, at a
higher compute cost. Neither model warrants a one-second promise, and
`[unclear]` is a heuristic, not a guarantee against wrong guesses.

Not verified: a physical mic unplug, install-to-desktop, Windows build or
permissions, or a four-person conversation. The speaker accuracy target
doesn't apply to Step 1 because it does not assign speaker labels. Use
the in-room checklist in [README.md](README.md) before any next step.

## Optional German Accuracy mode

Compared the same three synthetic Standard German clips on the Linux x86-64
host with four decoder threads. The timing below is **decoder time for a
complete clip**, not speech-to-screen timing, and does not generalize to
regional accents or dialect speakers.

| Model | Word edits (33 reference words) | Observed time per clip |
|---|---:|---:|
| Small Q5_1 (Fast) | 10 | 0.9–1.4 s |
| Medium Q5_0 (Accuracy) | 0 | 3.5–4.8 s |
| Large v3 Turbo Q5_0 (evaluated, not shipped) | 11, including an abstention | 3.9–6.0 s |

Punctuation and capitalization were ignored. `[unclear]` was scored as an
abstention, not a correct word. The opt-in mode uses the Fast model for drafts
and Medium for final lines. Retest both modes using the same German speakers,
phrases, microphone and room. Keep regional Standard German, non-native
accents and dialect results separate.

## Steps 2–5: speaker labels, voice profiles, LAN reader, accessibility

- 22 automated tests passed on Linux, including anonymous grouping with
  synthetic signals, ambiguous-speaker abstention, consent, deletion, manual
  rename, in-place caption updates, invite expiration, host/reader separation,
  and the offline QR encoder. Synthetic feature tests are not person matching.
- Chromium at 390 × 780 with a simulated microphone and deterministic
  transcript/speaker fixtures verified that a prior caption updates when
  renamed, size and contrast controls work, enrollment visibly pauses
  captions, QR is displayed and a simulated mic disconnect clears the
  captions. The visual warning appeared within 0.1 s in that run.
- A separate HTTPS reader connection validated a trusted fixture certificate
  and hostname. Tested the HTTPS handler on isolated loopback, not a physical
  phone. Correct reader token worked; wrong host/origin and controller token
  failed. A reader could not write, and a stopped room invalidated the invite.
- Not verified: simultaneous or fast turn-taking with real voices, a 10-minute
  four-person room, 90% correct names, a regular Windows mic unplug, or a
  physical QR scan over a trusted private LAN. Run the README room checklist.
