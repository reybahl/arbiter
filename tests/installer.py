"""Exercise checkout and pipe installs without network access or real agent files."""
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "install.sh"


class Installer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="arbiter install ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = dict(os.environ, HOME=tmp.name, TMPDIR=tmp.name,
                        PATH=f"{tmp.name}:/usr/bin:/bin:/usr/sbin:/sbin")
        for key in ("PREFIX", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "CODEX_HOME", "ARBITER_HOME"):
            self.env.pop(key, None)
        self.exe = self.home / ".local/bin/arbiter"
        self.configs = [self.home / path for path in (
            ".claude/settings.json", ".codex/hooks.json", ".config/opencode/plugins/arbiter.js")]
        self.stub("gh", "exit 72")
        self.stub("curl", "exit 73")

    def stub(self, name, body):
        f = self.home / name
        f.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        f.chmod(0o755)

    def install(self, *args, piped=False, success=True):
        cmd = ["/bin/sh", "-s", "--"] if piped else [SCRIPT]
        p = subprocess.run([*cmd, *args], cwd=self.home, env=self.env,
                           input=SCRIPT.read_bytes() if piped else b"",
                           capture_output=True, timeout=30)
        self.assertEqual(p.returncode == 0, success, (p.stdout, p.stderr))
        self.assertFalse(list(self.home.glob("arbiter-install.*")))

    def archive(self):
        with tarfile.open(self.home / "source.tgz", "w:gz") as archive:
            for f in (ROOT / "Makefile", ROOT / "arbiter.c", *ROOT.glob("*.h")):
                archive.add(f, arcname="arbiter-main/" + f.name)
        # A piped install must never build from the caller's current directory.
        (self.home / "Makefile").write_text("arbiter:\n\ttouch wrong-tree\n")
        (self.home / "arbiter.c").touch()

    def test_checkout_and_opt_in(self):
        self.install()
        self.assertTrue(os.access(self.exe, os.X_OK))
        self.assertFalse(any(p.exists() for p in self.configs))
        self.install("--hooks", "codex")
        self.assertEqual([p.exists() for p in self.configs], [False, True, False])
        self.assertIn(str(self.exe.resolve()), self.configs[1].read_text())

    def test_piped_public(self):
        self.archive()
        self.stub("curl", 'while [ "$1" != -o ]; do shift; done\ncp "$HOME/source.tgz" "$2"')
        self.env["PREFIX"] = str(self.home / "tools and apps")
        self.install("--hooks", "all", piped=True)
        self.assertTrue(all(p.exists() for p in self.configs))
        self.assertTrue((self.home / "tools and apps/bin/arbiter").exists())
        self.assertFalse((self.home / "wrong-tree").exists())

    def test_piped_private(self):
        self.archive()
        self.stub("gh", 'cat "$HOME/source.tgz"')
        self.install(piped=True)
        self.assertTrue(os.access(self.exe, os.X_OK))
        self.assertFalse((self.home / "wrong-tree").exists())

    def test_failed_install_preserves_previous_binary(self):
        self.exe.parent.mkdir(parents=True)
        self.exe.write_text("previous")
        self.install("--hooks", "unknown", success=False)
        self.install(piped=True, success=False)
        self.stub("gh", "printf broken")
        self.install(piped=True, success=False)
        self.env["PREFIX"] = "relative"
        self.install(success=False)
        self.assertEqual(self.exe.read_text(), "previous")
        self.assertFalse(any(p.exists() for p in self.configs))


if __name__ == "__main__":
    unittest.main(verbosity=2)
