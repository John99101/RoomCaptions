# Third-party licenses

This is the RoomCaptions **CPU-only** build, not a license statement
for every file in the upstream example programs or every optional backend.

| Used component | Version / pin | License and copyright | Source |
|---|---|---|---|
| whisper.cpp (library only) | v1.9.0, `86c40c3bd6fc86f1187fb751d111b49e0fc18e84` | MIT, © 2023–2026 The ggml authors; [full notice](licenses/GGML-WHISPER-CPP.txt) | [Pinned source and license](https://github.com/ggml-org/whisper.cpp/blob/86c40c3bd6fc86f1187fb751d111b49e0fc18e84/LICENSE) |
| GGML CPU backend in whisper.cpp | 0.15.1, from the same pinned tree | MIT, © 2023–2026 The ggml authors; [full notice](licenses/GGML-WHISPER-CPP.txt) | [Pinned CPU source](https://github.com/ggml-org/whisper.cpp/tree/86c40c3bd6fc86f1187fb751d111b49e0fc18e84/ggml), [upstream MIT notice](https://github.com/ggml-org/ggml/blob/master/LICENSE) |
| OpenAI Whisper multilingual Small weights, converted to GGML Q5_1 | `ggml-small-q5_1.bin`, SHA-256 `ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb` | MIT, © 2022 OpenAI; [full notice](licenses/OPENAI-WHISPER.txt) | [OpenAI’s weight license](https://github.com/openai/whisper#license), [GGML artifact](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small-q5_1.bin) |
| OpenAI Whisper multilingual Medium weights, converted to GGML Q5_0 (opt-in German mode) | `ggml-medium-q5_0.bin`, SHA-256 `19fea4b380c3a618ec4723c3eef2eb785ffba0d0538cf43f8f235e7b3b34220f` | MIT, © 2022 OpenAI; [full notice](licenses/OPENAI-WHISPER.txt) | [OpenAI’s weight license](https://github.com/openai/whisper#license), [GGML artifact](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-medium-q5_0.bin) |
| Nayuki QR Code generator (optional LAN reader invites) | v1.8.0, `720f62bddb7226106071d4728c292cb1df519ceb` | MIT, Project Nayuki; [full notice](licenses/NAYUKI-QR.txt) | [Pinned Python source and notice](https://github.com/nayuki/QR-Code-generator/blob/720f62bddb7226106071d4728c292cb1df519ceb/python/qrcodegen.py) |

- No third-party browser libraries, icon packs, web fonts, analytics, Python packages,
  optional media decoders, or external speech services. The icon is original;
  font selection uses the browser/OS system stack.
- The build uses CMake, a C/C++ toolchain and Git as development tools;
  the app uses the OS/browser and Python/C++ standard runtimes. Those are
  exempt under the project brief and aren't bundled in this repo.
- The checkout of the upstream engine is a build input, not a distributable
  bundle. Examples, tests, bindings, optional GPU kernels and dependencies
  such as OpenMP, external audio decoders or BLAS are not built or used.
- `python setup_engine.py --check` verifies the known allowlist, source
  revision and checkout cleanliness, license text, model bytes, the reviewed
  build recipe and Python imports. The build always runs this check first.
  Updating the lock is not permission to add a dependency; first review the
  actual code, transitive licenses, notices and model weights.

No third-party speaker encoder or speaker model weights are used.
