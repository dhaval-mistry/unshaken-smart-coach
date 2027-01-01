"""Check the update button without AWS, GitHub or a real server."""

import contextlib
import http.client
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("update_live", ROOT / "deploy/update_live.py")
button = importlib.util.module_from_spec(spec)
spec.loader.exec_module(button)

OLD, NEW = "a" * 40, "b" * 40
WEB = {"fromPort": 443, "toPort": 443, "protocol": "tcp", "cidrs": ["0.0.0.0/0"], "ipv6Cidrs": [], "cidrListAliases": []}
SSH = {"fromPort": 22, "toPort": 22, "protocol": "tcp", "cidrs": [], "ipv6Cidrs": [],
       "cidrListAliases": ["lightsail-connect"]}


class Ports:
    """A pretend AWS that keeps the server's ports."""

    def __init__(self, *ports):
        self.ports, self.history = list(ports), []

    def __call__(self, action, *options):
        if action == "put-instance-public-ports":
            self.ports = json.loads(options[1])
            self.history.append(self.ports)
            return "{}"
        return json.dumps({"portStates": [{**port, "state": "open"} for port in self.ports]})


class ButtonTests(unittest.TestCase):
    """What the button shows, and what it refuses."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.page, self.output = Path(folder.name, "page"), Path(folder.name, "output")
        settings = {"GITHUB_SHA": NEW, "GITHUB_REF": "refs/heads/main", "GITHUB_REPOSITORY": "owner/app",
                    "GITHUB_STEP_SUMMARY": str(self.page), "GITHUB_OUTPUT": str(self.output),
                    "SERVER_NAME": "server", "LIVE": OLD, "CHANGES": "0014_deletion_request"}
        self.newest, self.build, self.live = NEW, "success", OLD
        self.rules = [{"type": "required_reviewers", "reviewers": [{"type": "User"}]}]
        self.files = "backend/migrations/versions/0014_deletion_request.py"
        for patch in (mock.patch.dict(os.environ, settings), mock.patch.object(button, "run", self.run_command),
                      mock.patch.object(button, "live_version", lambda: self.live),
                      mock.patch.object(button.time, "sleep"), contextlib.redirect_stdout(io.StringIO())):
            patch.__enter__()
            self.addCleanup(patch.__exit__, None, None, None)

    def run_command(self, *command):
        """Answer like gh and git."""
        text = " ".join(command)
        if "commits/main" in text:
            return self.newest
        if "gh run list" in text:
            return json.dumps([{"conclusion": self.build}])
        if "environments/live" in text:
            return json.dumps({"protection_rules": self.rules})
        if "git log" in text:
            return "Merge pull request #1 from x\x1fA <b>new</b> screen\n\x1e\nfix: small\x1f\x1e"
        return self.files if "git diff" in text else ""

    def test_it_shows_what_is_new(self):
        button.look()
        page = self.page.read_text(encoding="utf-8")
        self.assertIn("- A &lt;b&gt;new&lt;/b&gt; screen", page)
        self.assertIn("- fix: small", page)
        self.assertIn("**The database changes:** `0014_deletion_request`", page)
        self.assertEqual(self.output.read_text(encoding="utf-8"), f"live={OLD}\nchanges=0014_deletion_request\n")

    def test_it_says_when_the_live_app_is_broken(self):
        self.live = NEW
        with mock.patch.object(button, "api_answers", lambda: False):
            button.look()
        self.assertIn("does not work right now", self.page.read_text(encoding="utf-8"))

    def test_it_says_when_the_database_stays_the_same(self):
        self.files = ""
        button.look()
        self.assertIn("The database does not change", self.page.read_text(encoding="utf-8"))

    def test_it_refuses_an_old_untested_or_unprotected_version(self):
        for name, value in (("newest", OLD), ("build", "failure"), ("build", ""), ("rules", []),
                            ("rules", [{"type": "required_reviewers", "reviewers": []}])):
            with self.subTest(name=name, value=value), mock.patch.object(self, name, value):
                self.assertRaises(button.Stop, button.look)
        with mock.patch.dict(os.environ, GITHUB_REF="refs/heads/other"):
            self.assertRaises(button.Stop, button.look)
        self.assertFalse(self.output.exists())

    def test_an_update_stops_before_aws_when_something_changed_since(self):
        with mock.patch.object(button, "aws") as aws:
            for name, value in (("newest", OLD), ("live", NEW)):
                with self.subTest(name=name), mock.patch.object(self, name, value):
                    self.assertRaises(button.Stop, button.update)
            with mock.patch.dict(os.environ, CHANGES="x'; rm"):
                self.assertRaises(button.Stop, button.update)
        aws.assert_not_called()

    def test_ssh_opens_for_one_address_and_closes_again(self):
        ports = Ports(SSH, WEB)
        with mock.patch.object(button, "aws", ports):
            button.let_in("8.8.4.4/32")
            self.assertCountEqual(ports.ports, [WEB, {**SSH, "cidrs": ["8.8.4.4/32"]}])
            button.close()
        self.assertCountEqual(ports.ports, [WEB, SSH])

    def test_ssh_open_to_everyone_is_noticed(self):
        """In case AWS reads an empty list of addresses as everyone."""
        ports = Ports(SSH, WEB)

        def generous(action, *options):
            answer = ports(action, *options)
            ports.ports = [{**port, "cidrs": port["cidrs"] or ["0.0.0.0/0"]} for port in ports.ports]
            return answer

        with mock.patch.object(button, "aws", generous):
            self.assertRaises(button.Stop, button.close)
        self.assertCountEqual(ports.ports, [WEB, {**SSH, "cidrs": ["127.0.0.1/32"]}])

    def test_a_lost_web_port_is_noticed_and_asked_for_again(self):
        ports = Ports(SSH, WEB)

        def forgetful(action, *options):
            answer = ports(action, *options)
            ports.ports = [port for port in ports.ports if len(ports.history) != 1 or port["fromPort"] == 22]
            return answer

        with mock.patch.object(button, "aws", forgetful):
            self.assertRaises(button.Stop, button.let_in, "8.8.4.4/32")
        self.assertIn(WEB, ports.ports)

    def test_a_broken_answer_is_no_answer(self):
        for error in (http.client.BadStatusLine("x"), TimeoutError()):
            with mock.patch.object(button.urllib.request, "urlopen", side_effect=error):
                self.assertEqual(button.fetch("https://app.test.example"), (0, ""))

    def test_connecting_tries_again_after_a_slow_answer(self):
        slow = subprocess.TimeoutExpired("ssh", 30)
        with mock.patch.object(button.subprocess, "run", side_effect=[slow, mock.Mock(returncode=0)]) as tries:
            button.connect(["ssh"])
        self.assertEqual(tries.call_count, 2)

    def test_a_wide_ssh_rule_is_left_alone(self):
        ports = Ports({**WEB, "fromPort": 0, "toPort": 65535})
        with mock.patch.object(button, "aws", ports):
            self.assertRaises(button.Stop, button.let_in, "8.8.4.4/32")
        self.assertEqual(ports.history, [])

    def test_the_live_version_is_read_from_the_app(self):
        """The patched live_version is skipped here."""
        real = spec.loader.get_code("update_live")
        fresh = {"__name__": "fresh", "__file__": button.__file__}
        exec(real, fresh)  # noqa: S102
        for answer, expected in (((200, NEW), NEW), ((200, '<div id="root"></div>'), button.FIRST), ((0, ""), ""),
                                 ((502, ""), "")):
            fresh["fetch"] = lambda _, answer=answer: answer
            self.assertEqual(fresh["live_version"](), expected)

    def setup_says(self, *lines, code=0):
        """Run a pretend setup in place of the connection to the server."""
        program = f"import sys; sys.stdin.read(); print({chr(10).join(lines)!r}); sys.exit({code})"
        return button.run_setup([sys.executable, "-c", program], NEW, "")

    def test_a_failure_names_the_step_and_the_reason(self):
        with self.assertRaisesRegex(button.Stop, "in step 4 of 6  Database. No backup."):
            self.setup_says("== 4 of 6  Database", "STOPPED: No backup.", code=1)
        with self.assertRaisesRegex(button.Stop, "before the first step. The connection broke"):
            self.setup_says("", code=255)
        self.assertEqual(self.setup_says("== 6 of 6  Start", "PROBLEM: backup"), ["PROBLEM: backup"])

    def test_a_migration_has_the_same_name_as_its_file(self):
        """The button shows the file's name, and the server compares it with the database's own name."""
        for file in (ROOT / "backend/migrations/versions").glob("*.py"):
            name = re.search(r"^revision\s*=\s*['\"](.+)['\"]", file.read_text(encoding="utf-8"), re.M)[1]
            self.assertEqual(name, file.stem)
            self.assertRegex(name, r"^[a-z0-9_]+$")


TOOL = r"""#!/bin/bash
# Pretends to be docker, sudo and curl.
name=$(basename "$0")
case "$name $*" in
  "sudo grep"*) shift; exec /usr/bin/grep "$@" ;;
  sudo*) exit 0 ;;
  curl*) printf 401; exit 0 ;;
  *"unshaken-db plan"*) cat "$FAKE/plan"; exit 0 ;;
  *"backup now"*) echo "private name"; echo backup >>"$FAKE/did"; exit "$(cat "$FAKE/backup")" ;;
  *"unshaken-db upgrade"*) echo upgrade >>"$FAKE/did"; exit 0 ;;
  *"count(*)"*) echo 5; exit 0 ;;
  # Like the real one, it reads all its input. Otherwise the sender can fail.
  *" psql "*) cat >/dev/null; exit 0 ;;
  *"up -d --wait") echo start >>"$FAKE/did" ;;
esac
exit 0
"""


@unittest.skipUnless(sys.platform == "linux" and shutil.which("flock") and shutil.which("git"), "Needs Linux")
class ServerTests(unittest.TestCase):
    """The real server scripts, with pretend Docker."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = self.home = Path(folder.name)
        source, self.app, self.fake = home / "source", home / "unshaken", home / "fake"
        shutil.copytree(ROOT / "deploy", source / "deploy")
        (source / "deploy/firewall/check.sh").write_text("exit 0\n", encoding="utf-8")
        (source / "scripts").mkdir()
        shutil.copy(ROOT / "scripts/app-login.sql", source / "scripts")
        (source / ".gitignore").write_text(".env\n", encoding="utf-8")
        self.git(source, "init", "-q", "-b", "main")
        self.git(source, "add", ".")
        self.git(source, "commit", "-qm", "old")
        self.git(home, "clone", "-q", str(source), str(self.app))
        (source / "new").touch()
        self.git(source, "add", ".")
        self.git(source, "commit", "-qm", "new")
        self.source, self.version = source, self.git(source, "rev-parse", "HEAD")

        (home / ".unshaken/pictures").mkdir(parents=True)
        (home / ".unshaken/pictures/open-exercises.json").touch()
        (home / ".unshaken/authentication.live.json").write_text('{"origin": "https://app.test.example"}', encoding="utf-8")
        (self.app / "deploy/front-door/.env").write_text("UNSHAKEN_ADDRESS='app.test.example'\n", encoding="utf-8")
        names = ("BACKUP_BUCKET", "BACKUP_KEY_ID", "BACKUP_KEY_SECRET", "GRAFANA_CLOUD_OTLP_ENDPOINT",
                 "GRAFANA_CLOUD_INSTANCE_ID", "GRAFANA_CLOUD_TOKEN", "POSTGRES_PASSWORD", "APP_PASSWORD", "POSTGRES_DB")
        (self.app / ".env").write_text("".join(f"{name}='private'\n" for name in names), encoding="utf-8")
        self.fake.mkdir()
        (self.fake / "backup").write_text("0", encoding="utf-8")
        self.plan("0014_deletion_request")
        for name in ("docker", "sudo", "curl"):
            (self.fake / name).write_text(TOOL, encoding="utf-8")
            (self.fake / name).chmod(0o755)

    def git(self, folder, *command):
        """Run git as a made-up person."""
        return subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *command], cwd=folder,
                              check=True, capture_output=True, text=True).stdout.strip()

    def plan(self, *changes):
        """Set the database changes that the server needs, as unshaken-db prints them."""
        details = {"host": "postgres", "current_revision": "0013_body_progress", "planned_migrations": list(changes)}
        text = json.dumps(details, indent=2) + "\nTarget confirmation token: abc\n"
        (self.fake / "plan").write_text(text, encoding="utf-8")

    def update(self, approved="0014_deletion_request"):
        """Run the script the way SSH does. Return the exit code, the public log, and what happened."""
        with (ROOT / "deploy/update-server.sh").open("rb") as script:
            done = subprocess.run(
                ["bash", "-c", f"bash -s -- {self.version} '{approved}'"], stdin=script, capture_output=True, text=True,
                timeout=60, env={"HOME": str(self.home), "FAKE": str(self.fake), "PATH": f"{self.fake}:{os.environ['PATH']}"})
        did = self.fake / "did"
        return done.returncode, done.stdout + done.stderr, did.read_text(encoding="utf-8").split() if did.exists() else []

    def running(self):
        """Return the version that the server would start."""
        return re.findall(r"UNSHAKEN_VERSION='(.*)'", (self.app / ".env").read_text(encoding="utf-8"))

    def test_an_approved_update(self):
        code, log, did = self.update()
        self.assertEqual((code, did), (0, ["backup", "upgrade", "start"]), log)
        self.assertEqual(self.running(), [self.version])
        self.assertIn("== 6 of 6  Start", log)
        self.assertNotIn("private", log)
        self.assertNotIn("app.test.example", log)
        # The containers' own users must be able to read new files.
        self.assertEqual((self.app / "new").stat().st_mode & 0o044, 0o044)
        self.assertEqual((self.home / ".unshaken/last-update.log").stat().st_mode & 0o077, 0)

    def test_an_update_without_a_database_change(self):
        self.plan()
        code, log, did = self.update("")
        self.assertEqual((code, did), (0, ["start"]), log)

    def test_a_change_that_was_not_shown_stops_everything(self):
        self.plan("0014_deletion_request", "0015_surprise")
        code, log, did = self.update()
        self.assertEqual((code, did, self.running()), (1, [], []))
        self.assertIn("STOPPED: The database needs 0015_surprise", log)

    def test_a_failed_backup_stops_before_the_database_change(self):
        (self.fake / "backup").write_text("1", encoding="utf-8")
        code, log, did = self.update()
        self.assertEqual((code, did, self.running()), (1, ["backup"], []), log)

    def test_a_missing_setting_is_named_and_never_waits(self):
        settings = self.app / ".env"
        settings.write_text(settings.read_text(encoding="utf-8").replace("BACKUP_KEY_ID='private'\n", ""), encoding="utf-8")
        code, log, did = self.update()
        self.assertEqual((code, did), (1, []))
        self.assertIn("STOPPED: A setting is missing on the server: Backup storage: access key ID", log)

    def test_changed_files_or_a_second_update_stop_it(self):
        with (self.app / "deploy/setup.sh").open("a", encoding="utf-8") as file:
            file.write("# by hand\n")
        code, log, _ = self.update()
        self.assertEqual(code, 1)
        self.assertIn("STOPPED: Somebody changed the app's files", log)
        lock = subprocess.Popen(["flock", str(self.home / ".unshaken/update.lock"), "sh", "-c", "echo ready; sleep 30"],
                                stdout=subprocess.PIPE, text=True, start_new_session=True)
        try:
            lock.stdout.readline()
            self.assertIn("STOPPED: Another update is still running", self.update()[1])
        finally:
            os.killpg(lock.pid, 9)
            lock.wait()
            lock.stdout.close()


if __name__ == "__main__":
    unittest.main()
