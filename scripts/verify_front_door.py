"""Start the live setup with made-up data and check who can reach what."""

import json
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime, timedelta, timezone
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


# A pretend Grafana Cloud. It keeps everything Alloy sends.
CLOUD = """
import gzip, http.server
class Keep(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        with open("/tmp/seen", "ab") as seen:
            seen.write(body)
        self.send_response(200)
        self.end_headers()
    def log_message(self, *args):
        pass
http.server.ThreadingHTTPServer(("", 8080), Keep).serve_forever()
"""
# Prints the readable words it kept, and the names of the parts.
SEEN = r"""
import json, re
kept = open("/tmp/seen", "rb").read()
words = " ".join(word.decode() for word in re.findall(rb"[ -~]{4,}", kept))
def values(label):
    # Before each value comes its length.
    found = re.finditer(label + rb"\x12.\n.", kept, re.S)
    return sorted({kept[at.end():at.end() + kept[at.end() - 1]].decode() for at in found})
print(json.dumps([words, values(b"part"), values(b"mountpoint")]))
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
        self.backup_image, self.storage = f"unshaken-backup:{self.name}", f"{self.name}-storage"
        self.cloud = f"{self.name}-cloud"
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
            f"services:\n  backend:\n    image: {self.api_image}\n  caddy:\n    image: {self.web_image}\n"
            f"  backup:\n    image: {self.backup_image}\n    build: {json.dumps((ROOT / 'deploy/backup').as_posix())}\n"
            f"    environment:\n      ROUND_SECONDS: 1\n      BACKUP_EVERY: 2\n"
            f"      RCLONE_CONFIG_STORE_ENDPOINT: http://{self.storage}:8080\n"
            "      RCLONE_CONFIG_STORE_PROVIDER: Rclone\n")
        self.scratch = scratch
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(
            ("BACKEND_", "POSTGRES_", "USC_", "COMPOSE_", "GRAFANA_", "BACKUP_", "UNSHAKEN_", "WAYHALL_"))}
        self.env.update(
            UNSHAKEN_ADDRESS=ADDRESS, WAYHALL_ADDRESS=OTHER,
            USC_LOCAL_AUTH_FILE=str(settings), USC_EXERCISE_PICTURES=str(pictures),
            UNSHAKEN_VERSION="not-used-in-this-test",
            BACKUP_BUCKET="copies", BACKUP_KEY_ID="fixture", BACKUP_KEY_SECRET="synthetic-key", POSTGRES_USER="fixture", POSTGRES_PASSWORD="synthetic",
            POSTGRES_DB=self.database,
            # A pretend Grafana, so nothing leaves this computer.
            GRAFANA_CLOUD_OTLP_ENDPOINT=f"http://{self.cloud}:8080", GRAFANA_CLOUD_INSTANCE_ID="1", GRAFANA_CLOUD_TOKEN="synthetic",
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
        """Build the images from this folder, as GitHub does for the server."""
        self._compose(self.name, [ROOT / "compose.yaml", ROOT / "compose.auth.yaml", self.scratch / "app.yaml"],
                      "build", "-q", "backend", "caddy", "backup")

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
        docker("run", "-d", "--name", self.cloud, "--network", f"{self.name}_default",
               "--entrypoint", "python", self.api_image, "-c", CLOUD)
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
            lambda: docker("rm", "-f", "-v", self.other, self.storage, self.cloud, check=False),
            lambda: self.app("down", "--volumes"), lambda: self.door("down", "--volumes"),
            lambda: docker("network", "rm", self.visitors, check=False),
            lambda: docker("image", "rm", self.api_image, self.web_image, self.backup_image, check=False),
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
        left += "".join(docker("image", "ls", "-q", image).stdout
                        for image in (self.api_image, self.web_image, self.backup_image))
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
    expect(len(names) == 5, "Not all parts of UNShaken are running")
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


def check_backup(setup):
    """Back up a missed night but never an empty app, keep 14 days, restore a copy, and report its age."""
    def backup(*args, **kwargs):
        return setup.app("exec", "-T", "backup", "backup", *args, **kwargs)

    def copies():
        return backup("list").stdout.split()

    def logs():
        return setup.app("logs", "--no-color", "backup").stdout

    expect(retry_true(lambda: "backup storage does not answer" in logs()), "Missing storage went unnoticed")
    old, kept, future = (f"unshaken-{(datetime.now(timezone.utc) - timedelta(days=days)):%Y%m%dT%H%M%SZ}.dump"
                 for days in (15, 13, -100))
    docker("run", "-d", "--name", setup.storage, "--network", f"{setup.name}_default", "--entrypoint", "sh",
           setup.backup_image, "-c", f"mkdir -p /tmp/s/copies/database && cd /tmp/s/copies/database && touch {old} {kept} {future}"
           " && exec rclone serve s3 /tmp/s --addr :8080 --auth-key fixture,synthetic-key")
    expect(retry_true(lambda: "the database has no users" in logs()), "An empty app went unnoticed")
    expect(copies() == [old, kept, future], "An empty app was backed up, or a good copy was removed")
    # A copy left by a sudden stop goes away at the next start.
    setup.app("exec", "-T", "backup", "touch", "/tmp/tmp.left")
    setup.app("restart", "backup")
    setup.sql("INSERT INTO users (display_name, preferred_weight_unit, status) VALUES ('Fixture', 'kg', 'active');")
    expect(retry_true(lambda: "old backup removed" in logs()), "The missed night was not made up")
    found = copies()
    expect(len(found) == 3 and found[0] == kept and found[2] == future, "The wrong backups were kept")
    # A few more rounds must not make more copies.
    time.sleep(5)
    expect(copies() == found, "More than one backup was made for one night")

    def contents(database, part):
        """Every table rule, or every row, in a fixed order."""
        text = setup.app("exec", "-T", "postgres", "pg_dump", "-U", "fixture", "--no-owner", "--no-acl",
                         "--restrict-key=same", part, database).stdout
        # PostgreSQL moves these type marks when it restores a rule. The rule stays the same.
        return sorted(re.sub(r"::(character varying|text)(\[\])?|[()]", "", text).splitlines())

    parts = ("--schema-only", "--data-only")
    before = [contents(setup.database, part) for part in parts]
    setup.sql("DELETE FROM auth_source_windows;")
    target = re.search(r"new database (restored_\w+)", backup("restore", found[1]).stdout)
    expect(target, "The restore did not name its database")
    expect([contents(target[1], part) for part in parts] == before, "The restored database is different")
    expect(setup.sql("SELECT count(*) FROM auth_source_windows;") == "0", "The restore changed the database in use")
    expect(backup("restore", "../other", check=False).returncode == 1, "A wrong backup name was accepted")

    def reported():
        """Read Alloy's own count of the numbers it accepted."""
        page = setup.app("exec", "-T", "backup", "wget", "-qO-", "http://alloy:12345/metrics").stdout
        return re.search(r"accepted_metric_points\S*applications\S* [1-9]", page) is not None
    expect(retry_true(reported), "Alloy did not receive the backup's age")

    # A database that stops must not leave a broken copy or remove a good one.
    setup.app("stop", "postgres")
    expect(backup("now", check=False).returncode == 1, "A failed backup looked fine")
    expect(copies() == found, "A failed backup changed the copies")
    expect("" == setup.app("exec", "-T", "backup", "sh", "-c", "ls /tmp").stdout.strip(), "A copy stayed on the server")
    setup.app("up", "-d", "--wait", "postgres")


def check_monitoring(setup):
    """Grafana gets the server, its parts and the database, but no private value."""
    secret = "Private-Value-47"
    setup.sql(f"SELECT pg_sleep(0.6), '{secret}' FROM users;")
    setup.sql(f"SELECT pg_sleep(0.6), 'mail from {secret.lower()}';")
    setup.app("exec", "-T", "postgres", "psql", "-U", "fixture", "-d", setup.database, "-c",
              f"SELECT '{secret}'::int;", check=False)
    wanted = ["node_load1", "node_memory_MemAvailable_bytes", "node_filesystem_avail_bytes", "node_cpu_seconds_total",
              "container_memory_working_set_bytes", "container_cpu_usage_seconds_total", "unshaken.database.size",
              "unshaken.database.connections", "unshaken.backup.age", "unshaken-database", "ms SELECT users", "ms SELECT other",
              "ERROR: code 22P02", "database system is ready"]
    everyone = ["alloy", "api", "backup", "database", "door", "web"]
    # Alloy reads the server's numbers once a minute.
    deadline = time.monotonic() + 80
    while True:
        words, parts, disks = json.loads(docker("exec", setup.cloud, "python", "-c", SEEN).stdout)
        missing = [word for word in wanted if word not in words]
        if not missing and parts == everyone:
            break
        expect(time.monotonic() < deadline, f"Grafana did not get {missing or 'all parts'}, only {parts}")
        time.sleep(2)
    expect(disks == ["/var/lib/alloy"], f"Not only the server's disk is counted: {disks}")
    for private in (secret, secret.lower(), "private", "synthetic", "pg_sleep", "owner@example.com"):
        expect(private not in words, "A private value went to Grafana")
    limit = json.loads(docker("inspect", f"{setup.name}-alloy-1").stdout)[0]
    expect(not limit["State"]["OOMKilled"] and limit["RestartCount"] == 0, "Alloy needs more memory than it may use")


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
            for check in (check_pages, check_sign_in_limit, check_separation, check_backup, check_monitoring, check_restart):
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
