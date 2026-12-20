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
