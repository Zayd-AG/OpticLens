import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class GitignoreTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "Git CLI is unavailable")
    def test_generated_data_and_env_are_ignored(self):
        with tempfile.TemporaryDirectory() as root:
            worktree = Path(root)
            (worktree / ".gitignore").write_bytes(Path(".gitignore").read_bytes())
            subprocess.run(["git", "init", "-q", str(worktree)], check=True)
            for relative in ("data/operational/large/measurements.ndjson",
                             "data/restricted_truth/large/faults.json", ".env"):
                result = subprocess.run(["git", "-C", str(worktree), "check-ignore", "--no-index", relative],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, relative)
            example = subprocess.run(["git", "-C", str(worktree), "check-ignore", "--no-index", ".env.example"],
                                     capture_output=True, text=True)
            self.assertEqual(example.returncode, 1)


if __name__ == "__main__":
    unittest.main()
