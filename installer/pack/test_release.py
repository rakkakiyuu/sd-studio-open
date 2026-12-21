"""Release boundaries that must also hold in a dirty working directory."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "client"))
import release_files as release


class ReleaseFilesTest(unittest.TestCase):
    def test_strict_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            extra = ["data/detected.json", "dist/release/old.zip", "dist/android/sd-shell-1.apk",
                     "web/cookies.json", "web/test.js", "debug.keystore", "assets/cover.jpg"]
            for name in (*release.RUNTIME_FILES, *extra, "dist/android/sd-shell-2.apk"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            latest = root / "dist/android/latest.json"
            for invalid in ("{", "null", '{"version":2,"file":"../x.apk"}'):
                latest.write_text(invalid)
                with self.assertRaises(ValueError):
                    release.included_files(root, strict=True)
                self.assertFalse(any(p.suffix == ".apk" for p in release.included_files(root)))
            latest.write_text(json.dumps({"version": 2, "file": "sd-shell-2.apk"}))
            actual = {p.as_posix() for p in release.included_files(root, strict=True)}
            self.assertEqual(actual, {*release.RUNTIME_FILES, "dist/android/latest.json",
                                      "dist/android/sd-shell-2.apk"})
            (root / "negative_prompts.py").unlink()
            with self.assertRaises(ValueError):
                release.included_files(root, strict=True)

    def test_runtime_coverage(self):
        client = ROOT / "client"
        for pattern in ("*.py", "web/*", "tools/*.py", "tools/*.ps1"):
            for path in client.glob(pattern):
                if path.is_file():
                    self.assertIn(path.relative_to(client).as_posix(), release.RUNTIME_FILES)


if __name__ == "__main__":
    unittest.main()
