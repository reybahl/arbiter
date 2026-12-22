"""Exercise checkout and pipe installs without network access or real agent files."""
import errno
import os
import pty
import select
import signal
import time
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

    def terminal(self, command, answers):
        # Give the shell a controlling terminal separate from the script pipe.
        pid, fd = pty.fork()
        if not pid:
            os.chdir(self.home)
            os.execve("/bin/sh", ["sh", "-c", command, "sh", str(SCRIPT)], self.env)
        transcript = b""
        sent = 0
        deadline = time.monotonic() + 30
        try:
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([fd], [], [], left)[0]:
                    self.fail(f"installer did not exit: {transcript!r}")
                try:
                    chunk = os.read(fd, 8192)
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                transcript += chunk
                if transcript.count(b"q to cancel") > sent:
                    self.assertLess(sent, len(answers), transcript)
                    os.write(fd, (answers[sent] + "\n").encode())
                    sent += 1
            _, status = os.waitpid(pid, 0)
            pid = None
            self.assertEqual(status, 0, transcript)
            self.assertEqual(sent, len(answers), transcript)
        finally:
            if pid:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            os.close(fd)
        return transcript.decode()

    def test_picker_in_pipeline(self):
        self.archive()
        self.stub("curl", 'while [ "$1" != -o ]; do shift; done\ncp "$HOME/source.tgz" "$2"')
        text = self.terminal('cat "$1" | sh', ["1,9", "1, 3"])
        for name in ("Claude Code", "Codex", "OpenCode"):
            self.assertIn(name, text)
        self.assertEqual([p.exists() for p in self.configs], [True, False, True])
        self.assertFalse((self.home / "wrong-tree").exists())

    def test_picker_cancel_skip_and_all(self):
        self.terminal('sh "$1"', ["q"])
        self.assertFalse(self.exe.exists())
        self.terminal('sh "$1"', [""])
        self.assertTrue(self.exe.exists())
        self.assertFalse(any(p.exists() for p in self.configs))
        self.terminal('sh "$1"', ["4"])
        self.assertTrue(all(p.exists() for p in self.configs))

    def test_flags_skip_picker(self):
        self.terminal('sh "$1" --no-hooks', [])
        self.assertFalse(any(p.exists() for p in self.configs))
        self.terminal('sh "$1" --hooks codex,opencode,codex', [])
        self.assertEqual([p.exists() for p in self.configs], [False, True, True])

    def test_conflicting_selection_preserves_other_configs(self):
        self.configs[1].parent.mkdir()
        self.configs[1].write_text("invalid json")
        self.install("--hooks", "claude,codex", success=False)
        self.assertFalse(self.configs[0].exists())
        self.assertEqual(self.configs[1].read_text(), "invalid json")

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
