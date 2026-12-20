"""Pack the verified x86-64 Linux build; no model, compiler or tests bundled."""
import argparse
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from setup_engine import EXE, SEAL, license_check, verify_engine

PORTABLE = [
    "README.md", "TESTING.md", "THIRD_PARTY_LICENSES.md", "LICENSE",
    "dependency-lock.json", "roomcaptions.py", "setup_engine.py", "run-linux.sh",
    "licenses/GGML-WHISPER-CPP.txt", "licenses/OPENAI-WHISPER.txt", "licenses/NAYUKI-QR.txt",
    "speakers.py", "lan_reader.py", "qrcodegen.py",
    "web/index.html", "web/app.css", "web/app.js", "web/mic.js", "web/sw.js",
    "web/manifest.webmanifest", "web/icon.svg", "web/icon-192.png", "web/icon-512.png",
]
DIR = "RoomCaptions-Linux-x86_64"
ALLOWED_RUNTIME = re.compile(
    r"(?:linux-vdso\.so\.1|ld-linux-x86-64\.so\.2|"
    r"lib(?:c|m|pthread|dl|rt)\.so\.\d+|libstdc\+\+\.so\.6|libgcc_s\.so\.1)"
)


def runtime_versions():
    output = subprocess.check_output(["ldd", str(EXE)], text=True)
    for line in output.strip().splitlines():
        soname = Path(line.strip().split()[0]).name
        if "not found" in line or not ALLOWED_RUNTIME.fullmatch(soname):
            raise RuntimeError(f"unapproved or unavailable runtime library: {soname}")
    output = subprocess.check_output(["readelf", "--version-info", str(EXE)], text=True)
    versions = {}
    for family in ("GLIBC", "GLIBCXX", "CXXABI"):
        found = re.findall(r"Name: " + family + r"_(\d+(?:\.\d+)+)\b", output)
        if found:
            versions[family] = max(found, key=lambda x: tuple(map(int, x.split("."))))
    if "GLIBC" not in versions:
        raise RuntimeError("could not establish the minimum glibc symbol version")
    return versions


def pack(output):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise RuntimeError("run this packager on x86-64 Linux")
    license_check()
    verify_engine()
    binary, seal = EXE.relative_to(ROOT).as_posix(), SEAL.relative_to(ROOT).as_posix()
    versions = runtime_versions()
    metadata = (
        "RoomCaptions Step 1, Linux x86-64. This is a portable build, not an installer.\n"
        "Requires Python 3.11+, a recent Chrome/Chromium browser, and AVX2.\n"
        "Required system runtime symbol versions: "
        + ", ".join(f"{key} {value}" for key, value in versions.items())
        + ".\nRun ./run-linux.sh. First run downloads the pinned model once (~190 MB).\n"
    ).encode()
    import io
    with tarfile.open(output, "x:gz") as pkg:
        for name in PORTABLE + [binary, seal]:
            with (ROOT / name).open("rb") as file:
                info = tarfile.TarInfo(f"{DIR}/{name}")
                info.size = os.fstat(file.fileno()).st_size
                info.mode = 0o755 if name in (binary, "run-linux.sh") else 0o644
                pkg.addfile(info, file)
        info = tarfile.TarInfo(f"{DIR}/LINUX-BUILD.txt")
        info.size = len(metadata)
        info.mode = 0o644
        pkg.addfile(info, io.BytesIO(metadata))
    print(metadata.decode())
    print(f"Wrote {output}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    try:
        pack(cli.parse_args().output)
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError, KeyError) as e:
        cli.exit(1, f"Could not package RoomCaptions: {e}\n")
