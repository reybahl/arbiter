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
        for key in ("PREFIX", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "CODEX_HOME",
                    "CURSOR_CONFIG_DIR", "GEMINI_CONFIG_DIR", "ARBITER_HOME", "ARBITER_VERSION"):
            self.env.pop(key, None)
        self.exe = self.home / ".local/bin/arbiter"
        self.configs = [self.home / path for path in (
            ".claude/settings.json", ".codex/hooks.json", ".config/opencode/plugins/arbiter.js",
            ".cursor/hooks.json", ".gemini/config/hooks.json")]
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
        self.assertEqual([p.exists() for p in self.configs], [False, True, False, False, False])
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
        self.stub("gh", 'printf "%s\\n" "$*" > "$HOME/download.log"\n'
                  'while [ "$1" != --output ]; do shift; done\ncp "$HOME/source.tgz" "$2"')
        self.install(piped=True)
        self.assertTrue(os.access(self.exe, os.X_OK))
        self.assertFalse((self.home / "wrong-tree").exists())
        self.assertIn("release download", (self.home / "download.log").read_text())

    def test_release_and_development_sources(self):
        self.archive()
        self.stub("curl", 'printf "%s\\n" "$*" > "$HOME/download.log"\n'
                  'while [ "$1" != -o ]; do shift; done\ncp "$HOME/source.tgz" "$2"')
        for ref, path in (("latest", "/releases/latest/download/arbiter-source.tar.gz"),
                          ("v0.3.0", "/releases/download/v0.3.0/arbiter-source.tar.gz"),
                          ("main", "/tar.gz/refs/heads/main")):
            with self.subTest(ref=ref):
                self.env["ARBITER_VERSION"] = ref
                self.install(piped=True)
                self.assertIn(path, (self.home / "download.log").read_text())
        before = self.exe.read_bytes()
        for ref in ("../main", "v9.9.9"):
            self.env["ARBITER_VERSION"] = ref
            self.install(piped=True, success=False)
            self.assertEqual(self.exe.read_bytes(), before)

    def terminal(self, command, answers):
        # Give the shell a controlling terminal separate from the script pipe.
        pid, fd = pty.fork()
        if not pid:
            os.chdir(self.home)
            os.execve("/bin/sh", ["sh", "-c", command, "sh", str(SCRIPT)], self.env)
        transcript = b""
        sent = 0
        deadline = time.monotonic() + 12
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
                if sent < len(answers) and b"esc cancel" in transcript:
                    os.write(fd, answers[sent])
                    sent += 1
            _, status = os.waitpid(pid, 0)
            pid = None
            self.assertEqual(status, 0, transcript)
            self.assertEqual(sent, len(answers), transcript)
        finally:
            if pid:
                os.killpg(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            os.close(fd)
        return transcript.decode()

    def test_picker_in_pipeline(self):
        self.archive()
        self.stub("curl", 'while [ "$1" != -o ]; do shift; done\ncp "$HOME/source.tgz" "$2"')
        text = self.terminal('cat "$1" | sh', [b" \x1b[B\x1b[B \r"])
        for name in ("Claude Code", "Codex", "OpenCode", "Cursor", "Antigravity"):
            self.assertIn(name, text)
        self.assertIn("↑↓ move", text)
        self.assertIn("\x1b[?25h", text)
        self.assertEqual([p.exists() for p in self.configs], [True, False, True, False, False])
        self.assertFalse((self.home / "wrong-tree").exists())

    def test_picker_cancel_skip_and_all(self):
        self.terminal('sh "$1"', [b"q"])
        self.assertFalse(self.exe.exists())
        self.terminal('sh "$1"', [b"\r"])
        self.assertTrue(self.exe.exists())
        self.assertFalse(any(p.exists() for p in self.configs))
        self.terminal('sh "$1"', [b"a\r"])
        self.assertTrue(all(p.exists() for p in self.configs))

    def test_detected_and_escape(self):
        self.stub("codex","exit 0")
        text = self.terminal('sh "$1"', [b"\x1b"])
        self.assertIn("Cancelled",text)
        self.assertFalse(self.exe.exists())
        text = self.terminal('sh "$1"', [b"\r"])
        self.assertIn("detected",text)
        self.assertEqual([p.exists() for p in self.configs],[False,True,False,False,False])
        self.assertIn("already configured",self.terminal('sh "$1"',[b"q"]))

    def test_update_preserves_state_and_recovers(self):
        self.env["PREFIX"]=str(self.home/"custom prefix")
        self.install("--hooks","codex")
        binary=self.home/"custom prefix/bin/arbiter"
        original=binary.read_bytes()
        config=self.configs[1].read_bytes()
        self.env["PREFIX"]=str(self.home/"unrelated")
        profile=self.home/".local/run/profiles.tsv"
        profile.parent.mkdir(parents=True,exist_ok=True)
        profile.write_text("untouched")
        def update(*args,success=True):
            p=subprocess.run([binary,"update",*args],cwd=self.home,env=self.env,
                             capture_output=True,text=True,timeout=30)
            self.assertEqual(p.returncode==0,success,p.stderr)
            self.assertFalse(list(self.home.glob("arbiter-update.*")))
            return p.stdout
        update(success=False)
        self.assertEqual(binary.read_bytes(),original)
        self.archive()
        self.stub("curl", 'while [ "$1" != -o ]; do shift; done\ncp "$HOME/source.tgz" "$2"')
        self.assertIn("Already up to date",update())
        self.env["ARBITER_VERSION"]="v0.3.0"
        self.assertIn("Already up to date",update())
        self.env["ARBITER_VERSION"]="../main"
        update(success=False)
        self.assertEqual(binary.read_bytes(),original)
        self.env.pop("ARBITER_VERSION")
        with tarfile.open(self.home/"source.tgz","w:gz") as tar:
            for f in (ROOT/"Makefile",*ROOT.glob("*.h")):
                tar.add(f,arcname="new/"+f.name)
            (self.home/"arbiter.c").write_text((ROOT/"arbiter.c").read_text().replace(
                'puts("arbiter 0.', 'puts("arbiter 999.'))
            tar.add(self.home/"arbiter.c",arcname="new/arbiter.c")
        self.assertIn("available",update("--check"))
        self.assertEqual(binary.read_bytes(),original)
        self.assertIn("Updated",update())
        self.assertIn("999.",subprocess.check_output([binary,"--version"],text=True))
        self.assertEqual(self.configs[1].read_bytes(),config)
        self.assertEqual(profile.read_text(),"untouched")
        self.assertFalse((self.home/"unrelated").exists())
        self.assertFalse((self.home/"wrong-tree").exists())

    def test_flags_skip_picker(self):
        self.terminal('sh "$1" --no-hooks', [])
        self.assertFalse(any(p.exists() for p in self.configs))
        self.terminal('sh "$1" --hooks codex,opencode,cursor,antigravity,codex', [])
        self.assertEqual([p.exists() for p in self.configs], [False, True, True, True, True])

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
