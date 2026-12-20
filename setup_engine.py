"""Fetch the pinned MIT-only decoder inputs, verify, then build locally."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parent
REPO = "https://github.com/ggml-org/whisper.cpp.git"
SHA = "86c40c3bd6fc86f1187fb751d111b49e0fc18e84"
MODEL_NAME = "ggml-small-q5_1.bin"
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + MODEL_NAME
MODEL_HASH = "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"
ACCURACY_NAME = "ggml-medium-q5_0.bin"
ACCURACY_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + ACCURACY_NAME
QR_REV = "720f62bddb7226106071d4728c292cb1df519ceb"
QR_SHA = "b089855caf16185c61421ea4927c1b213cf9468940d71fa8ab11ef83662dcc84"
QR_NOTICE_SHA = "40fe014f888288d8fa0a51071c885094d88825791aa45231c0dfda014445fc4c"
ACCURACY_HASH = "19fea4b380c3a618ec4723c3eef2eb785ffba0d0538cf43f8f235e7b3b34220f"
WHISPER_NOTICE_HASH = "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d"
MODEL_NOTICE_HASH = "b5d65a59060e68c4ff940e1eddfa6f94b2d68fdf58ed7f4dd57721c997e35e9d"
VENDOR = ROOT / "vendor" / "whisper.cpp"
MODEL = ROOT / "models" / MODEL_NAME
ACCURACY_MODEL = ROOT / "models" / ACCURACY_NAME
EXE = ROOT / "build" / "bin" / ("roomcaptions-decoder.exe" if os.name == "nt" else "roomcaptions-decoder")
SEAL = ROOT / "build" / "engine-seal.json"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def file_error(path):
    try:
        display = path.relative_to(ROOT).as_posix()
    except ValueError:
        display = path.name
    return RuntimeError(f"unverified or missing file: {display}")


def verify_file(path, expected):
    if not path.is_file() or digest(path) != expected:
        raise file_error(path)


def verify_text_file(path, expected):
    """Allow Git's CRLF checkout conversion for known text inputs only."""
    if not path.is_file():
        raise file_error(path)
    normalized = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(normalized).hexdigest() != expected:
        raise file_error(path)


def require_git():
    executable = shutil.which("git")
    if executable:
        return executable
    raise RuntimeError("Git was not found on PATH. Install Git, then open a new terminal.")


def find_cmake(requested):
    executable = shutil.which(requested)
    if executable:
        return executable
    if requested == "cmake" and sys.platform == "win32":
        program_files = os.environ.get("ProgramFiles")
        if program_files:
            standalone = Path(program_files) / "CMake" / "bin" / "cmake.exe"
            if standalone.is_file():
                return str(standalone)
    raise RuntimeError(
        f"CMake executable not found: {requested}. Install CMake 3.24+ and add it "
        "to PATH, or pass its full path with --cmake. On Windows, run from "
        "the x64 Native Tools Command Prompt for Visual Studio."
    )


def git(*args):
    return subprocess.check_output([require_git(), "-C", str(VENDOR), *args], text=True).strip()


def verify_inventory():
    lock = json.loads((ROOT / "dependency-lock.json").read_text(encoding="utf-8"))
    expected = {"whisper.cpp": SHA, "GGML": SHA, "OpenAI Whisper Small Q5_1": MODEL_HASH,
                "OpenAI Whisper Medium Q5_0": ACCURACY_HASH, "Nayuki QR Code generator": QR_REV}
    if lock["components"] != {name: {"pin": pin, "license": "MIT"} for name, pin in expected.items()}:
        raise RuntimeError("unapproved dependency, license, or version in dependency-lock.json")
    return lock


def verify_qr_source():
    verify_inventory()
    verify_text_file(ROOT / "qrcodegen.py", QR_SHA)
    verify_text_file(ROOT / "licenses" / "NAYUKI-QR.txt", QR_NOTICE_SHA)


def license_check():
    verify_qr_source()
    lock = verify_inventory()
    verify_text_file(ROOT / "native" / "CMakeLists.txt", lock["native_recipe_sha256"])
    if any((ROOT / name).exists() for name in
           ("package.json", "package-lock.json", "requirements.txt", "pyproject.toml", "Pipfile")):
        raise RuntimeError("unexpected external package manifest; review licenses first")
    for py in ROOT.glob("*.py"):
        imported = set()
        for node in ast.walk(ast.parse(py.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported.update(n.name.split(".")[0] for n in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        if imported - sys.stdlib_module_names - {"setup_engine", "roomcaptions", "speakers", "lan_reader", "qrcodegen"}:
            raise RuntimeError(f"unreviewed Python dependency in {py.name}")
    if git("rev-parse", "HEAD") != SHA or git("status", "--porcelain", "--untracked-files=all", "--ignored"):
        raise RuntimeError("the engine source must be the exact clean audited checkout")
    verify_text_file(VENDOR / "LICENSE", WHISPER_NOTICE_HASH)
    verify_text_file(ROOT / "licenses" / "OPENAI-WHISPER.txt", MODEL_NOTICE_HASH)
    verify_file(MODEL, MODEL_HASH)
    if ACCURACY_MODEL.exists():
        verify_file(ACCURACY_MODEL, ACCURACY_HASH)


def verify_decoder():
    if not SEAL.is_file():
        raise RuntimeError("local decoder has not been built")
    seal = json.loads(SEAL.read_text(encoding="utf-8"))
    if seal["source"] != SHA or seal["model"] != MODEL_HASH:
        raise RuntimeError("local decoder pin mismatch")
    verify_file(EXE, seal["binary"])


def verify_engine():
    verify_decoder()
    verify_file(MODEL, MODEL_HASH)
    return EXE, MODEL


def verify_accuracy_model():
    verify_inventory()
    verify_text_file(ROOT / "licenses" / "OPENAI-WHISPER.txt", MODEL_NOTICE_HASH)
    verify_file(ACCURACY_MODEL, ACCURACY_HASH)
    return ACCURACY_MODEL


def download_model(path=MODEL, url=MODEL_URL, expected=MODEL_HASH):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        verify_file(path, expected)
        return
    temp = path.with_suffix(".download")
    try:
        with urllib.request.urlopen(url, timeout=30) as response, temp.open("wb") as file:
            shutil.copyfileobj(response, file)
        verify_file(temp, expected)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def setup(cmake):
    git_executable = require_git()
    cmake = find_cmake(cmake)
    if not VENDOR.exists():
        VENDOR.mkdir(parents=True)
        subprocess.run([git_executable, "init", str(VENDOR)], check=True)
    try:
        git("rev-parse", "--verify", "HEAD")
    except subprocess.CalledProcessError:
        subprocess.run([git_executable, "-C", str(VENDOR), "fetch", "--depth=1", REPO, SHA], check=True)
        subprocess.run([git_executable, "-C", str(VENDOR), "checkout", "--detach", "FETCH_HEAD"], check=True)
    download_model()
    license_check()
    with_recipe = ROOT / "native"
    build = ROOT / "build"
    SEAL.unlink(missing_ok=True)
    # A fresh configure prevents cached feature and linker flags from being reused.
    subprocess.run([cmake, "--fresh", "-S", str(with_recipe), "-B", str(build),
                    "-DCMAKE_BUILD_TYPE=Release"], check=True)
    subprocess.run([cmake, "--build", str(build), "--config", "Release", "--parallel",
                    str(min(4, os.cpu_count() or 1)), "--target", "roomcaptions-decoder"], check=True)
    SEAL.write_text(json.dumps({"source": SHA, "model": MODEL_HASH, "binary": digest(EXE)}),
                    encoding="utf-8")
    print("Approved MIT components verified; local decoder built.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="verify the inputs without building")
    mode.add_argument("--download-model", action="store_true",
                      help="prepare the verified model for a prebuilt portable package")
    mode.add_argument("--download-german-accuracy", action="store_true",
                      help="download and verify the optional German Accuracy model")
    parser.add_argument("--cmake", default="cmake")
    args = parser.parse_args()
    try:
        if args.check:
            license_check()
            print("MIT-only component check passed.")
        elif args.download_model:
            verify_decoder()
            if not MODEL.exists():
                print(f"Downloading pinned Whisper model (~190 MB) to {MODEL.parent} ...", flush=True)
            download_model()
        elif args.download_german_accuracy:
            verify_decoder()
            verify_inventory()
            verify_text_file(ROOT / "licenses" / "OPENAI-WHISPER.txt", MODEL_NOTICE_HASH)
            if not ACCURACY_MODEL.exists():
                print("Downloading optional Whisper Medium model (~539 MB) ...", flush=True)
            download_model(ACCURACY_MODEL, ACCURACY_URL, ACCURACY_HASH)
            verify_accuracy_model()
            print("German Accuracy model verified. Start with: python roomcaptions.py --german-accuracy")
        else:
            setup(args.cmake)
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError, KeyError) as error:
        parser.exit(1, f"RoomCaptions setup failed: {error}\n")
