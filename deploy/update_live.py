"""The update button: GitHub runs this to put the newest version on the live server.

`look` shows what is new. It has no access to the server.
`update` runs after the owner's approval. `close` always runs after it, also when it failed.
GitHub's log is public: never print an answer from AWS, because it holds the short key.
"""

import contextlib
import html
import http.client
import ipaddress
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ADDRESS = "https://unshaken.mahantai.com"
# This version was live before the app could tell its own version. Remove it after the first update.
FIRST = "7c6faa98ad792b370ae5bee7fa4dd5dddbdb1e38"
LIGHTSAIL_WINDOW = "lightsail-connect"
COMMIT = re.compile(r"[0-9a-f]{40}")


class Stop(Exception):
    """A reason the owner can read."""


def run(*command):
    """Run a command and return what it says. Its errors may be shown, its answer may not."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120)
    except subprocess.TimeoutExpired:
        raise Stop(f"{command[0]} {command[1]} {command[2]} did not answer.") from None
    if done.returncode:
        raise Stop(f"{command[0]} {command[1]} {command[2]} failed: {done.stderr.strip()[-500:]}")
    return done.stdout.strip()


def fetch(address):
    """Return the HTTP status and the text, or (0, "") without an answer."""
    try:
        with urllib.request.urlopen(address, timeout=10) as answer:
            return answer.status, answer.read(10_000).decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as error:
        return error.code, ""
    except (OSError, http.client.HTTPException):
        return 0, ""


def live_version():
    """Return the commit that is live, or "" when the app does not answer."""
    status, text = fetch(f"{ADDRESS}/version.txt")
    if COMMIT.fullmatch(text):
        return text
    # Before the first update, every unknown address shows the app's page.
    return FIRST if status == 200 and '<div id="root">' in text else ""


def api_answers():
    """401 means that the API works, and asks who you are."""
    return fetch(f"{ADDRESS}/api/v1/auth/session")[0] == 401


def say(text):
    """Write to the log, and to the page of this run."""
    print(text, flush=True)
    if page := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(page, "a", encoding="utf-8") as file:
            file.write(text + "\n\n")


def check_newest(version):
    """An old run must never put an old version live."""
    newest = run("gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/commits/main", "--jq", ".sha")
    if os.environ["GITHUB_REF"] != "refs/heads/main" or newest != version:
        raise Stop("This is not the newest version on main. Press Run workflow again, on main.")


def look():
    """Check that this version is ready, and show what it changes."""
    version, repository = os.environ["GITHUB_SHA"], os.environ["GITHUB_REPOSITORY"]
    check_newest(version)
    builds = json.loads(run("gh", "run", "list", "--repo", repository, "--workflow", "build.yml", "--commit", version,
                            "--event", "push", "--json", "conclusion"))
    if "success" not in [build["conclusion"] for build in builds]:
        raise Stop("The tests and build of this version are not green yet. Wait for them, then try again.")
    # Without this rule in GitHub, the update would start without asking.
    rules = json.loads(run("gh", "api", f"repos/{repository}/environments/live"))["protection_rules"]
    if not any(rule["type"] == "required_reviewers" and rule["reviewers"] for rule in rules):
        raise Stop("The approval is not turned on in GitHub. See deploy/update-button.md.")

    live, changes = live_version(), []
    say("## What you approve")
    if not live:
        say("**The live app does not answer, so I can't compare.** If this update needs a database change, it will stop. "
            "Then use the steps by hand in deploy/go-live.md.")
    elif live == version:
        say("**This version is already live.** Approve only to run the setup again.")
        if not api_answers():
            say("**But the app does not work right now.** Running the setup again may repair it.")
    else:
        try:
            run("git", "merge-base", "--is-ancestor", live, version)
        except Stop:
            raise Stop("The live version is not an older version of main. Ask the developer.") from None
        titles = run("git", "log", "--first-parent", "--format=%s%x1f%b%x1e", f"{live}..{version}")
        for entry in filter(None, (part.strip() for part in titles.split("\x1e"))):
            subject, _, body = entry.partition("\x1f")
            title = body.strip().splitlines()[0] if subject.startswith("Merge ") and body.strip() else subject
            say(f"- {html.escape(title)}")
        files = run("git", "diff", "--no-renames", "--diff-filter=A", "--name-only", live, version,
                    "--", "backend/migrations/versions")
        changes = sorted(Path(file).stem for file in files.splitlines() if file.endswith(".py"))
        if changes:
            say(f"**The database changes:** `{', '.join(changes)}`. The server makes a backup first.")
        else:
            say("**The database does not change.**")
    say("To go on, press **Review deployments**, choose **live**, then **Approve and deploy**.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
        file.write(f"live={live}\nchanges={','.join(changes)}\n")


def aws(action, *options):
    """Ask AWS about our server."""
    return run("aws", "lightsail", action, "--instance-name", os.environ["SERVER_NAME"], "--output", "json", *options)


def open_ports():
    """Return the server's open ports, in the form that AWS takes back."""
    fields = ("fromPort", "toPort", "protocol", "cidrs", "ipv6Cidrs", "cidrListAliases")
    states = json.loads(aws("get-instance-port-states"))["portStates"]
    return [{name: port[name] for name in fields if name in port} for port in states if port.get("state") != "closed"]


def is_ssh(port):
    """True when SSH goes through this rule."""
    return port["protocol"] in ("tcp", "all") and port["fromPort"] <= 22 <= port["toPort"]


def set_ports(ports):
    """Replace the server's whole list of open ports."""
    aws("put-instance-public-ports", "--port-infos", json.dumps(ports))


def same_ports(first, second):
    """True when both lists open the same ports to the same addresses, in any order."""
    def plain(ports):
        return sorted(json.dumps([port["fromPort"], port["toPort"], port["protocol"],
                                  *(sorted(port.get(name) or []) for name in ("cidrs", "ipv6Cidrs", "cidrListAliases"))])
                      for port in ports)
    return plain(first) == plain(second)


def let_in(*addresses):
    """Open SSH for the Lightsail window and these addresses only. Every other port stays as it is."""
    before = open_ports()
    others = [port for port in before if not is_ssh(port)]
    if any((port["fromPort"], port["toPort"]) != (22, 22) for port in before if is_ssh(port)):
        raise Stop("A firewall rule on the server opens SSH together with other ports. Ask the developer.")
    ssh = {"fromPort": 22, "toPort": 22, "protocol": "tcp", "cidrs": list(addresses), "ipv6Cidrs": [],
           "cidrListAliases": [LIGHTSAIL_WINDOW]}
    set_ports([*others, ssh])
    # Read it back: SSH must not be open to everyone, and every other port must still be there.
    for _ in range(5):
        if same_ports(open_ports(), [*others, ssh]):
            return
        time.sleep(3)
    # An address that nobody has, in case AWS reads an empty list as everyone.
    set_ports([*others, {**ssh, "cidrs": ["127.0.0.1/32"]}])
    raise Stop("AWS did not set the open ports as asked, so I closed SSH for GitHub in another way. "
               "In Lightsail, look at the server's Networking tab: 80 and 443 open, 22 only for the Lightsail browser.")


def server_login(folder):
    """Get a key that works for a short time, and return the command that connects."""
    access = json.loads(aws("get-instance-access-details", "--protocol", "ssh"))["accessDetails"]
    known = [f"{access['ipAddress']} {key['algorithm']} {key['publicKey']}" for key in access.get("hostKeys", [])]
    if not known:
        raise Stop("AWS does not know the server's own key, so I can't be sure it is our server.")
    files = {"key": access["privateKey"], "key-cert.pub": access["certKey"], "known": "\n".join(known)}
    for name, text in files.items():
        path = Path(folder, name)
        path.touch(mode=0o600)
        path.write_text(text.strip() + "\n", encoding="utf-8")
    options = {"UserKnownHostsFile": f"{folder}/known", "GlobalKnownHostsFile": "/dev/null",
               "StrictHostKeyChecking": "yes", "CertificateFile": f"{folder}/key-cert.pub", "IdentitiesOnly": "yes",
               "BatchMode": "yes", "ConnectTimeout": "10", "ServerAliveInterval": "15", "LogLevel": "ERROR"}
    return ["ssh", "-F", "none", "-i", f"{folder}/key", *(f"-o{name}={value}" for name, value in options.items()),
            f"{access['username']}@{access['ipAddress']}"]


def connect(login):
    """Wait until the server lets us in. A new firewall rule can take a moment."""
    for _ in range(12):
        with contextlib.suppress(subprocess.TimeoutExpired):
            if subprocess.run([*login, "true"], capture_output=True, timeout=30).returncode == 0:
                return
        time.sleep(5)
    raise Stop("GitHub could not connect to the server. Nothing was changed on it.")


def run_setup(login, version, changes):
    """Run the setup on the server and pass on its short messages. Return its problems."""
    step, problems, reason = "before the first step", [], ""
    command = [*login, f"bash -s -- {version} '{changes}'"]
    with (Path(__file__).with_name("update-server.sh").open("rb") as script,
          subprocess.Popen(command, stdin=script, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                           errors="replace") as setup):
        for line in map(str.rstrip, setup.stdout):
            print(line, flush=True)
            if line.startswith("== "):
                step = f"in step {line[3:]}"
            elif line.startswith("PROBLEM: "):
                problems.append(line)
            elif line.startswith("STOPPED: "):
                reason = line.removeprefix("STOPPED: ")
    if code := setup.returncode:
        lost = "The connection broke. The server may still finish by itself. Wait 10 minutes, then press the button again."
        raise Stop(f"The update failed {step}. {reason or (lost if code == 255 else 'The full log is on the server.')}")
    return problems


def update():
    """Put the approved version live. Nothing else."""
    version, changes, shown = os.environ["GITHUB_SHA"], os.environ["CHANGES"], os.environ["LIVE"]
    if not COMMIT.fullmatch(version) or not re.fullmatch(r"[a-z0-9_,]*", changes):
        raise Stop("The version or the database change has an unexpected form.")
    check_newest(version)
    if live_version() != shown:
        raise Stop("The live version changed after this was shown. Press Run workflow again.")
    try:
        address = ipaddress.IPv4Address(fetch("https://checkip.amazonaws.com")[1])
    except ValueError:
        raise Stop("GitHub's own address could not be found.") from None
    let_in(f"{address}/32")
    with tempfile.TemporaryDirectory() as folder:
        login = server_login(folder)
        connect(login)
        problems = run_setup(login, version, changes)
    for _ in range(24):
        if live_version() == version and api_answers():
            break
        time.sleep(5)
    else:
        raise Stop("The setup finished, but the new version does not answer on the internet.")
    if problems:
        raise Stop("The new version is live, but: " + " ".join(problems))
    say(f"## Live\n\n{ADDRESS} runs the new version, `{version[:7]}`.")


def close():
    """Close SSH for GitHub again."""
    let_in()
    print("SSH is closed for GitHub again.")


if __name__ == "__main__":
    try:
        {"look": look, "update": update, "close": close}[sys.argv[1]]()
    except Stop as error:
        say(f"## Stopped\n\n{error}")
        sys.exit(1)
    except Exception as error:  # The log is public, so show only what kind of error it was.
        say(f"## Stopped\n\nSomething unexpected happened: {type(error).__name__}. Ask the developer.")
        sys.exit(1)
