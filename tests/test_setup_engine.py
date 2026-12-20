"""Regression coverage for Windows Git checkout line endings."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from setup_engine import verify_file, verify_text_file


class SetupIntegrityTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "CMakeLists.txt"
        self.lf = b"project(RoomCaptions)\n# Reviewed build recipe.\n"
        self.crlf = self.lf.replace(b"\n", b"\r\n")
        self.expected = hashlib.sha256(self.lf).hexdigest()

    def test_text_check_accepts_lf_and_windows_crlf(self):
        for contents in (self.lf, self.crlf):
            self.path.write_bytes(contents)
            verify_text_file(self.path, self.expected)

    def test_text_check_does_not_accept_other_changes(self):
        for contents in (self.crlf + b"\r\n", self.crlf.rstrip(),
                         self.crlf.replace(b"Reviewed", b"Tampered")):
            self.path.write_bytes(contents)
            with self.assertRaisesRegex(RuntimeError, "CMakeLists.txt"):
                verify_text_file(self.path, self.expected)

    def test_binary_check_still_requires_exact_bytes(self):
        self.path.write_bytes(self.crlf)
        with self.assertRaises(RuntimeError):
            verify_file(self.path, self.expected)
        self.path.write_bytes(self.lf)
        verify_file(self.path, self.expected)


class ToolDiscoveryTests(unittest.TestCase):
    def test_missing_cmake_and_git_have_actionable_errors(self):
        from unittest.mock import patch
        from setup_engine import find_cmake, require_git

        with patch("setup_engine.shutil.which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "CMake executable not found"):
                find_cmake("missing-custom-cmake")
            with self.assertRaisesRegex(RuntimeError, "Git was not found"):
                require_git()

    def test_default_windows_cmake_can_be_found_without_path(self):
        from unittest.mock import patch
        from setup_engine import find_cmake

        with TemporaryDirectory() as work:
            cmake = Path(work) / "CMake" / "bin" / "cmake.exe"
            cmake.parent.mkdir(parents=True)
            cmake.touch()
            with (patch("setup_engine.shutil.which", return_value=None),
                  patch("setup_engine.sys.platform", "win32"),
                  patch.dict("setup_engine.os.environ", {"ProgramFiles": work})):
                self.assertEqual(find_cmake("cmake"), str(cmake))
