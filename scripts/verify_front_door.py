"""Start the live setup with made-up data and check who can reach what."""

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

if __package__:
    from scripts.verify_auth_proxy import SOURCE_KEY, retry, source_digest
else:
    from verify_auth_proxy import SOURCE_KEY, retry, source_digest

ROOT = Path(__file__).resolve().parents[1]
# Caddy signs certificates for names ending in .internal by itself.
ADDRESS, OTHER = "unshaken.internal", "wayhall.internal"
DOOR = "10.90.9.2"
ALICE, BOB = "10.90.9.11", "10.90.9.12"
FAKE = "192.0.2.47"

# Runs in a visitor's container. Reads the certificate, then one request per line.
VISITOR = """
import http.client, json, ssl, sys
asked = json.load(sys.stdin)
context = ssl.create_default_context(cadata=asked["certificate"])
answers = []
for host, path, headers in asked["requests"]:
    if host.startswith("http://"):
        link = http.client.HTTPConnection(host[7:], timeout=5)
    else:
        link = http.client.HTTPSConnection(host, timeout=5, context=context)
    link.request("GET", path, headers=headers)
    reply = link.getresponse()
    answers.append([reply.status, dict((k.lower(), v) for k, v in reply.getheaders()),
                    reply.read().decode(errors="replace")])
print(json.dumps(answers))
"""


def docker(*args, text=None, check=True, env=None):
    """Run Docker and return its result without printing private values."""
    return subprocess.run(["docker", *args], cwd=ROOT, input=text, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=180, check=check)


def expect(condition, problem):
    """Stop with one plain sentence when a check fails."""
    if not condition:
        raise RuntimeError(problem)


class Setup:
    """One temporary front door, UNShaken and stand-in for WayHall."""

    def __init__(self, scratch):
        """Write made-up settings for this run only."""
        self.name = f"usc-door-test-{uuid4().hex[:8]}"
        self.visitors, self.other = f"{self.name}-visitors", f"{self.name}-wayhall"
        self.api_image, self.web_image = f"unshaken-backend:{self.name}", f"unshaken-web:{self.name}"
        self.database = "door_test"
        settings, pictures = scratch / "settings.json", scratch / "pictures"
        pictures.mkdir()
        settings.write_text(json.dumps({
            "origin": f"https://{ADDRESS}", "google_client_id": "synthetic",
            "google_client_secret": SOURCE_KEY, "allowed_emails": ["owner@example.com"],
        }))
        settings.chmod(0o644)
        (scratch / "empty.env").write_text("")
        (scratch / "door.yaml").write_text(
            "services:\n  caddy:\n    ports: !reset []\n    networks:\n"
            f"      visitors: {{ ipv4_address: {DOOR}, aliases: [{ADDRESS}, {OTHER}] }}\n"
            f"networks:\n  visitors: {{ name: {self.visitors}, external: true }}\n")
        (scratch / "app.yaml").write_text(
            f"services:\n  backend:\n    image: {self.api_image}\n  caddy:\n    image: {self.web_image}\n")
        self.scratch = scratch
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(
            ("BACKEND_", "POSTGRES_", "USC_", "COMPOSE_", "GRAFANA_", "UNSHAKEN_", "WAYHALL_"))}
        self.env.update(
            UNSHAKEN_ADDRESS=ADDRESS, WAYHALL_ADDRESS=OTHER,
            USC_LOCAL_AUTH_FILE=str(settings), USC_EXERCISE_PICTURES=str(pictures),
            UNSHAKEN_VERSION="not-used-in-this-test", POSTGRES_USER="fixture", POSTGRES_PASSWORD="synthetic",
            POSTGRES_DB=self.database,
            # Nothing listens there, so nothing leaves this computer.
            GRAFANA_CLOUD_OTLP_ENDPOINT="http://127.0.0.1:9", GRAFANA_CLOUD_INSTANCE_ID="1", GRAFANA_CLOUD_TOKEN="synthetic",
            BACKEND_CONTAINER_DATABASE_URL=f"postgresql://fixture:synthetic@postgres:5432/{self.database}")

    def _compose(self, project, files, *args, **kwargs):
        chosen = [part for file in files for part in ("-f", str(file))]
        return docker("compose", "-p", project, "--env-file", str(self.scratch / "empty.env"),
                      *chosen, *args, env=self.env, **kwargs)

    def door(self, *args, **kwargs):
        """Run Compose for the front door."""
        return self._compose(f"{self.name}-door", [
            ROOT / "deploy/front-door/compose.yaml", self.scratch / "door.yaml"], *args, **kwargs)

    def app(self, *args, **kwargs):
        """Run Compose for UNShaken as it runs on the live server."""
        return self._compose(self.name, [
            ROOT / "compose.yaml", ROOT / "compose.auth.yaml", ROOT / "deploy/compose.live.yaml",
            self.scratch / "app.yaml"], "--profile", "observability", *args, **kwargs)

    def build(self):
        """Build both images from this folder, as GitHub does for the server."""
        self._compose(self.name, [ROOT / "compose.yaml", ROOT / "compose.auth.yaml", self.scratch / "app.yaml"],
                      "build", "-q", "backend", "caddy")

    def start(self):
        """Start everything, with an empty temporary database."""
        docker("network", "create", "--internal", "--subnet", "10.90.9.0/24", self.visitors)
        self.door("up", "-d")
        self.build()
        self.app("up", "-d", "--wait", "postgres", "backend")
        plan = self.app("exec", "-T", "backend", "unshaken-db", "plan").stdout
        token = re.search(r"^Target confirmation token: ([0-9a-f]{20})$", plan, re.M)
        expect(token, "The temporary database gave no confirmation token")
        self.app("exec", "-T", "backend", "unshaken-db", "upgrade", "--approve-target", token[1])
        self.app("up", "-d")
        door_image = json.loads(self.door("config", "--format", "json").stdout)["services"]["caddy"]["image"]
        docker("run", "-d", "--name", self.other, "--network", "front-wayhall", "--network-alias",
               "wayhall", door_image, "caddy", "respond", "--listen", ":7860", "This is WayHall")
        self.certificate = retry(lambda: self.door(
            "exec", "-T", "caddy", "cat", "/data/caddy/pki/authorities/local/root.crt")).stdout

    def visit(self, visitor, *requests):
        """Open addresses as one visitor with their own network address."""
        result = docker("run", "--rm", "-i", "--network", self.visitors, "--ip", visitor,
                        "--entrypoint", "python", self.api_image, "-c", VISITOR,
                        text=json.dumps({"certificate": self.certificate, "requests": requests}))
        return json.loads(result.stdout)

    def sql(self, statement):
        """Use only the temporary database."""
        return self.app("exec", "-T", "postgres", "psql", "-v", "ON_ERROR_STOP=1", "-At", "-U", "fixture",
                        "-d", self.database, text=statement).stdout.strip()

    def remove(self):
        """Remove everything this run made, and report anything that stays."""
        steps = [
            lambda: docker("rm", "-f", self.other, check=False),
            lambda: self.app("down", "--volumes"), lambda: self.door("down", "--volumes"),
            lambda: docker("network", "rm", self.visitors, check=False),
            lambda: docker("image", "rm", self.api_image, self.web_image, check=False),
        ]
        for step in steps:
            try:
                step()
            except (OSError, subprocess.SubprocessError):
                pass
        kinds = (("ps", "-aq"), ("volume", "ls", "-q"), ("network", "ls", "-q"))
        # The two front networks have fixed names, so also look for this run's label.
        labels = [f"label=com.docker.compose.project={name}" for name in (self.name, f"{self.name}-door")]
        left = "".join(docker(*kind, "--filter", mark).stdout
                       for kind in kinds for mark in (f"name={self.name}", *labels))
        left += docker("image", "ls", "-q", self.api_image).stdout + docker("image", "ls", "-q", self.web_image).stdout
        expect(not left, f"Something was not removed. Look for names with {self.name}")


def check_pages(setup):
    """Each address opens its own app, over HTTPS, without developer pages."""
    page, plain, docs, schema, session, telemetry, other = setup.visit(
        ALICE, [ADDRESS, "/", {}], ["http://" + ADDRESS, "/", {}], [ADDRESS, "/docs", {}],
        [ADDRESS, "/openapi.json", {}], [ADDRESS, "/api/v1/auth/session", {}],
        [ADDRESS, "/telemetry/metrics", {}], [OTHER, "/", {}])
    expect(page[0] == 200 and "<div id=\"root\"" in page[2], "The UNShaken page did not open")
    expect("max-age" in page[1].get("strict-transport-security", ""), "HTTPS is not remembered")
    expect("default-src 'self'" in page[1].get("content-security-policy", ""), "The page rules are missing")
    expect(plain[0] in (301, 308) and plain[1]["location"].startswith("https://"), "HTTP did not move to HTTPS")
    expect(docs[0] == schema[0] == 404, "The developer pages are open")
    expect(session[0] == 401, "The API did not answer through the front door")
    expect(telemetry[0] == 404, "Alloy answers more than it should")
    expect(other[2].strip() == "This is WayHall", "The second app did not open")


def check_sign_in_limit(setup):
    """Count each visitor by their real address, whatever they claim."""
    start = "/api/v1/auth/google/start"
    windows = "SELECT encode(source_hash, 'hex') || ':' || attempts FROM auth_source_windows ORDER BY 1;"
    claims = [{}, {"X-Forwarded-For": FAKE}, {"X-Forwarded-For": f"{FAKE}, 10.90.1.2"},
              {"X-Forwarded-For": "10.90.1.2"}, {"X-Real-IP": FAKE, "Forwarded": f"for={FAKE}"}]
    replies = setup.visit(ALICE, *([ADDRESS, start, claim] for claim in claims))
    expect([reply[0] for reply in replies] == [303] * 5, "Sign-in did not start")
    callback = f"redirect_uri=https%3A%2F%2F{ADDRESS}%2Fapi%2Fv1%2Fauth%2Fgoogle%2Fcallback"
    expect(callback in replies[0][1]["location"], "Google would return to the wrong address")
    expect(setup.sql(windows) == f"{source_digest(ALICE)}:5", "A visitor changed how they are counted")
    replies = setup.visit(ALICE, *([ADDRESS, start, {"X-Forwarded-For": f"192.0.2.{n}"}] for n in range(6)))
    expect([reply[0] for reply in replies] == [303] * 5 + [429], "Fake addresses got around the limit")
    expect(setup.visit(BOB, [ADDRESS, start, {}])[0][0] == 303, "One visitor blocked another")


def check_separation(setup):
    """The second app can't reach any part of UNShaken, and no port is open."""
    names = setup.app("ps", "--format", "{{.Name}}").stdout.split()
    expect(len(names) == 4, "Not all parts of UNShaken are running")
    parts = {}
    for found in json.loads(docker("inspect", *names, f"{setup.name}-door-caddy-1").stdout):
        host = found["HostConfig"]
        service = found["Config"]["Labels"]["com.docker.compose.service"]
        expect(host["Memory"] > 0, f"{service} has no memory limit")
        expect(host["RestartPolicy"]["Name"] == "unless-stopped", f"{service} does not come back by itself")
        expect(host["LogConfig"]["Config"].get("max-size"), f"{service} can fill the disk with logs")
        if found["Name"].strip("/") in names:
            expect(not host["PortBindings"], f"{service} opens a port")
            parts[service] = [net["IPAddress"] for net in found["NetworkSettings"]["Networks"].values()]
    ports = {"backend": 8000, "postgres": 5432, "alloy": 12345, "caddy": 8080}

    def reaches(run, address, port):
        """Try one connection and tell a refusal from a broken test tool."""
        code = run("sh", "-c", f"nc -z -w 2 {address} {port}; echo code=$?").stdout
        expect("code=" in code, "The connection check did not run")
        return "code=0" in code

    def inside(*command):
        return setup.app("exec", "-T", "caddy", *command)

    def outside(*command):
        return docker("exec", setup.other, *command)

    for service, port in ports.items():
        for address in parts[service]:
            expect(retry_true(lambda: reaches(inside, address, port)), f"The check can't see {service} at all")
            expect(not reaches(outside, address, port), f"The second app can reach {service}")
    door = json.loads(docker("inspect", f"{setup.name}-door-caddy-1").stdout)[0]["NetworkSettings"]["Networks"]
    expect(not reaches(outside, door["front-unshaken"]["IPAddress"], 443), "The second app is on the wrong network")
    expect(reaches(outside, door["front-wayhall"]["IPAddress"], 443), "The front door is not on the second network")


def retry_true(check):
    """Give a part that is still starting a few more seconds."""
    def attempt():
        if not check():
            raise OSError
        return True
    try:
        return retry(attempt)
    except OSError:
        return False


def check_restart(setup):
    """Everything answers again after all parts restart."""
    names = [f"{setup.name}-door-caddy-1", *setup.app("ps", "--format", "{{.Name}}").stdout.split()]
    docker("restart", *names)

    def answers():
        """Ask for the page and the API once."""
        try:
            page, session = setup.visit(BOB, [ADDRESS, "/", {}], [ADDRESS, "/api/v1/auth/session", {}])
        except subprocess.CalledProcessError:
            return False
        return (page[0], session[0]) == (200, 401)
    expect(retry_true(answers), "The app did not come back after a restart")


def main():
    """Run every check, then always remove the temporary setup."""
    problem = None
    with tempfile.TemporaryDirectory(prefix="usc-door-test-") as scratch:
        setup = Setup(Path(scratch))
        try:
            setup.start()
            for check in (check_pages, check_sign_in_limit, check_separation, check_restart):
                check(setup)
                print(f"PASS: {check.__doc__}")
        except (OSError, RuntimeError, subprocess.SubprocessError, json.JSONDecodeError) as error:
            # Command output may hold settings, so name only the failed step.
            problem = str(error) if type(error) is RuntimeError else (
                f"{type(error).__name__}: {' '.join(getattr(error, 'cmd', [])[-3:])[:80]}")
        finally:
            try:
                setup.remove()
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                problem = f"{problem or ''} {error}".strip()
    print(f"Front door check failed: {problem}." if problem else "PASS: The temporary setup is removed.")
    return 1 if problem else 0


if __name__ == "__main__":
    raise SystemExit(main())
