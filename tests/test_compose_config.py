"""Check the safe Compose contract without starting Docker services."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
VALID_BACKEND_URL = (
    "postgresql://compose_test:synthetic@postgres:5432/compose_test"
)
_UNSET = object()


@unittest.skipUnless(shutil.which("docker"), "Docker Compose CLI is unavailable")
class ComposeConfigurationTests(unittest.TestCase):
    """Render configuration privately; the database itself is never started."""

    def render(self, password=None, backend_database_url=_UNSET, *, auth=False, live=False):
        """Ignore private settings and return only synthetic configuration."""
        environment = {key: value for key, value in os.environ.items() if not key.startswith("POSTGRES_")}
        environment = {
            key: value
            for key, value in environment.items()
            if not key.startswith(("BACKEND_", "EXERCISE_DB_"))
        }
        if backend_database_url is not _UNSET:
            environment["BACKEND_CONTAINER_DATABASE_URL"] = backend_database_url
        environment["BACKEND_SOURCE_COMMIT"] = "test-commit"
        if password is not None:
            environment["POSTGRES_PASSWORD"] = password
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / "empty.env"
            env_file.write_text("")
            files = ["-f", str(ROOT / "compose.yaml")]
            if live:
                environment["USC_EXERCISE_PICTURES"] = directory
                environment["UNSHAKEN_VERSION"] = "test-version"
                environment.update(BACKUP_BUCKET="test", BACKUP_KEY_ID="test-key", BACKUP_KEY_SECRET="test-secret")
            if auth or live:
                files += ["-f", str(ROOT / "compose.auth.yaml")]
                environment["USC_LOCAL_AUTH_FILE"] = str(Path(directory) / "private.json")
                environment["USC_AUTH_BACKEND_USER"] = "10001:10001"
            if live:
                files += ["-f", str(ROOT / "deploy" / "compose.live.yaml")]
            result = subprocess.run(
                [
                    "docker", "compose", "--env-file", str(env_file),
                    *files, "--profile", "observability",
                    "config", "--format", "json",
                ],
                capture_output=True, text=True, env=environment, timeout=30,
            )
        self.assertEqual(result.returncode, 0, "Compose configuration could not be rendered")
        return json.loads(result.stdout)["services"]

    def test_loopback_and_no_default_password(self):
        """An unset password stays empty and the port is limited to loopback."""
        postgres = self.render()["postgres"]
        self.assertEqual(postgres["environment"]["POSTGRES_PASSWORD"], "")
        self.assertEqual(postgres["ports"][0]["host_ip"], "127.0.0.1")

    def test_explicit_password_is_preserved(self):
        """A contributor's private setting is passed through unchanged."""
        postgres = self.render("test-only-value")["postgres"]
        self.assertEqual(postgres["environment"]["POSTGRES_PASSWORD"], "test-only-value")

    def test_backend_has_only_approved_runtime_environment(self):
        """Only database, telemetry and approved preview settings enter the API."""
        backend = self.render(backend_database_url=VALID_BACKEND_URL)["backend"]
        self.assertEqual(
            set(backend["environment"]),
            {"DATABASE_URL", "OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_SDK_DISABLED",
             "EXERCISE_DB_API_KEY", "EXERCISE_DB_BASE_URL", "EXERCISE_DB_HOST"},
        )
        self.assertEqual(backend['environment']['EXERCISE_DB_API_KEY'], '')
        self.assertEqual(backend['environment']['EXERCISE_DB_BASE_URL'], 'https://exercisedb.p.rapidapi.com')
        self.assertEqual(backend['environment']['EXERCISE_DB_HOST'], 'exercisedb.p.rapidapi.com')
        self.assertIn("@postgres:5432/", backend["environment"]["DATABASE_URL"])
        self.assertEqual(backend["environment"]["OTEL_SDK_DISABLED"], "true")
        self.assertEqual(
            backend["environment"]["OTEL_EXPORTER_OTLP_ENDPOINT"],
            "http://alloy:4318",
        )

    def test_backend_is_loopback_only_and_waits_for_healthy_postgres(self):
        """Compose ordering and exposure match the approved local boundary."""
        backend = self.render(backend_database_url=VALID_BACKEND_URL)["backend"]
        self.assertEqual(backend["ports"][0]["host_ip"], "127.0.0.1")
        self.assertEqual(
            backend["depends_on"]["postgres"]["condition"], "service_healthy"
        )
        self.assertNotIn("alloy", backend["depends_on"])
        health = " ".join(backend["healthcheck"]["test"])
        self.assertIn("/health/live", health)
        self.assertIn("'status': 'alive'", health)

    def test_backend_runtime_is_hardened_and_has_no_mounts(self):
        """The baseline is non-root, immutable and narrowly writable."""
        backend = self.render(backend_database_url=VALID_BACKEND_URL)["backend"]
        self.assertEqual(backend["user"], "10001:10001")
        self.assertTrue(backend["read_only"])
        self.assertEqual(backend["cap_drop"], ["ALL"])
        self.assertEqual(backend["security_opt"], ["no-new-privileges:true"])
        self.assertEqual(backend["pids_limit"], 128)
        self.assertEqual(backend["mem_limit"], "536870912")
        self.assertEqual(backend["cpus"], 1.0)
        self.assertNotIn("volumes", backend)
        self.assertEqual(len(backend["tmpfs"]), 1)
        self.assertIn("size=64m", backend["tmpfs"][0])
        self.assertIn("noexec", backend["tmpfs"][0])

    def test_backend_build_uses_narrow_context_and_commit_tag(self):
        """Image provenance and build input stay local to the backend allowlist."""
        backend = self.render(backend_database_url=VALID_BACKEND_URL)["backend"]
        self.assertEqual(Path(backend["build"]["context"]), ROOT / "backend")
        libraries = {name: Path(path) for name, path in backend["build"]["additional_contexts"].items()}
        self.assertEqual(libraries, {"telemetry": ROOT / "libs" / "telemetry-python"})
        self.assertEqual(backend["build"]["args"]["SOURCE_COMMIT"], "test-commit")
        self.assertEqual(backend["image"], "unshaken-backend:test-commit")

    def test_backend_image_runs_the_copied_folders(self):
        """A copy inside the venv breaks `unshaken-db` and can keep old library code."""
        dockerfile = (ROOT / "backend" / "Dockerfile").read_text()
        self.assertNotIn("--no-editable", dockerfile)
        self.assertIn("COPY --from=builder --chown=10001:10001 /libs /libs", dockerfile)

    def test_backend_context_is_deny_by_default(self):
        """Only reviewed source/resource extensions are explicitly admitted."""
        rules = (ROOT / "backend" / ".dockerignore").read_text().splitlines()
        active = [line for line in rules if line and not line.startswith("#")]
        self.assertEqual(active[0], "**")
        for required in (
            "!Dockerfile",
            "!app/*.py",
            "!app/api/*.py",
            "!app/db/*.py",
            "!migrations/*.py",
            "!migrations/*.mako",
            "!migrations/versions/*.py",
            "!migrations/versions/*.sql",
        ):
            self.assertIn(required, active)
        self.assertNotIn("!app/**/", active)
        self.assertNotIn("!migrations/**/", active)
        # Dockerignore uses last-match-wins. Host/private exclusions must stay
        # after all directory traversal and source/resource allowances.
        last_allowance = max(i for i, rule in enumerate(active) if rule.startswith("!"))
        for exclusion in ("**/__pycache__/", "**/*.py[cod]", "**/.env.*", "**/*.key"):
            self.assertGreater(active.index(exclusion), last_allowance)

    def test_backend_context_excludes_nested_host_artifacts(self):
        """BuildKit receives source/resources but no synthetic host-private files."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            context = root / "context"
            output = root / "output"
            context.mkdir()
            output.mkdir()
            shutil.copyfile(ROOT / "backend" / ".dockerignore", context / ".dockerignore")

            allowed = {
                "Dockerfile": "FROM scratch\nCOPY . /\n",
                "pyproject.toml": "[project]\nname='synthetic'\nversion='0'\n",
                "uv.lock": "synthetic lock\n",
                "alembic.ini": "[alembic]\n",
                "app/main.py": "VALUE = 'synthetic'\n",
                "app/container_entrypoint.py": "VALUE = 'synthetic'\n",
                "app/api/health.py": "VALUE = 'synthetic'\n",
                "app/db/config.py": "VALUE = 'synthetic'\n",
                "migrations/env.py": "# synthetic migration environment\n",
                "migrations/script.py.mako": "synthetic template\n",
                "migrations/versions/0001.py": "# synthetic revision\n",
                "migrations/versions/guard.sql": "SELECT 1;\n",
            }
            excluded = {
                "app/__pycache__/main.cpython-312.pyc": b"synthetic bytecode",
                "app/nested/.env": b"SYNTHETIC_PRIVATE_VALUE=not-a-secret",
                "app/nested/private.key": b"synthetic private key marker",
                "app/nested/debug.log": b"synthetic log marker",
                "app/nested/temp.tmp": b"synthetic temp marker",
                "app/nested/opaque.json": b'{"synthetic": true}',
                "app/nested/notes.txt": b"synthetic notes marker",
                "app/nested/token.txt": b"synthetic token marker",
                "app/.venv/lib/tool.py": b"SYNTHETIC = True\n",
                "app/venv/lib/tool.py": b"SYNTHETIC = True\n",
                "migrations/versions/__pycache__/0001.cpython-312.pyc": b"synthetic bytecode",
                "migrations/versions/credentials.json": b'{"synthetic": true}',
                "migrations/nested/opaque.json": b'{"synthetic": true}',
                "migrations/.venv/lib/tool.py": b"SYNTHETIC = True\n",
            }

            for relative, content in allowed.items():
                target = context / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content)
            for relative, content in excluded.items():
                target = context / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)

            result = subprocess.run(
                [
                    "docker", "build", "--no-cache", "--quiet",
                    "--output", f"type=local,dest={output}", str(context),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            for relative in allowed:
                self.assertTrue((output / relative).is_file(), relative)
            for relative in excluded:
                self.assertFalse((output / relative).exists(), relative)

    def test_unrelated_model_works_with_backend_url_absent_or_empty(self):
        """PostgreSQL and observability configuration never requires backend setup."""
        for value in (_UNSET, ""):
            services = self.render(backend_database_url=value)
            self.assertIn("postgres", services)
            self.assertIn("alloy", services)
            self.assertEqual(services["backend"]["environment"]["DATABASE_URL"], "")

    def test_alloy_is_optional_and_gets_only_its_own_settings(self):
        """The app runs without Grafana, and the token goes to Alloy alone."""
        services = self.render()
        self.assertEqual(set(services), {"backend", "postgres", "alloy"})
        alloy = services["alloy"]
        self.assertEqual(alloy["profiles"], ["observability"])
        self.assertEqual(
            set(alloy["environment"]),
            {"GRAFANA_CLOUD_OTLP_ENDPOINT", "GRAFANA_CLOUD_INSTANCE_ID", "GRAFANA_CLOUD_TOKEN"},
        )
        self.assertEqual([(p["host_ip"], p["target"]) for p in alloy["ports"]], [("127.0.0.1", 4318)])

    def test_dockerfile_pins_inputs_and_starts_only_uvicorn(self):
        """The image is locked, explicitly copied, and never migrates on startup."""
        dockerfile = (ROOT / "backend" / "Dockerfile").read_text()
        self.assertEqual(dockerfile.count("python:3.12.12-slim-bookworm@sha256:"), 2)
        self.assertIn("ghcr.io/astral-sh/uv:0.13.7@sha256:", dockerfile)
        self.assertNotIn("COPY .", dockerfile)
        self.assertNotIn("ADD ", dockerfile)
        self.assertIn(
            'ENTRYPOINT ["python", "-m", "app.container_entrypoint"]',
            dockerfile,
        )
        self.assertIn('CMD ["uvicorn", "app.main:app"', dockerfile)
        command = dockerfile.rsplit("CMD ", 1)[1]
        self.assertNotIn("alembic", command)
        self.assertNotIn("unshaken-db", command)

    def test_auth_overlay_limits_exposure_and_keeps_settings_private(self):
        """The TLS proxy is opt-in, and only FastAPI receives the private mount."""
        base = self.render(backend_database_url=VALID_BACKEND_URL)
        services = self.render(backend_database_url=VALID_BACKEND_URL, auth=True)
        self.assertNotIn("caddy", base)
        for name in ("postgres", "alloy"):
            self.assertEqual(services[name], base[name])
        backend = services["backend"]
        self.assertEqual(
            {(p["host_ip"], p["published"], p["target"]) for p in backend["ports"]},
            {("127.0.0.1", "8443", 8443), ("::1", "8443", 8443)},
        )
        self.assertEqual(backend["environment"]["USC_AUTH_SETTINGS_FILE"],
                         "/run/secrets/unshaken-authentication.json")
        private_mount, = backend["volumes"]
        self.assertEqual(private_mount["target"], "/run/secrets/unshaken-authentication.json")
        self.assertTrue(private_mount["read_only"])
        self.assertFalse(private_mount["bind"]["create_host_path"])
        self.assertEqual(backend["command"][backend["command"].index("--host") + 1], "127.0.0.1")
        self.assertIn("--no-access-log", backend["command"])
        caddy = services["caddy"]
        self.assertEqual(caddy["network_mode"], "service:backend")
        self.assertNotIn("ports", caddy)
        self.assertNotIn("environment", caddy)
        self.assertNotIn(private_mount["source"], {v["source"] for v in caddy["volumes"]})
        self.assertEqual(Path(caddy["build"]["context"]), ROOT / "frontend")
        self.assertNotIn("/srv", {v["target"] for v in caddy["volumes"]})

    def test_live_server_opens_no_port_and_limits_memory(self):
        """Visitors come only through the front door, and all parts fit in 2 GB."""
        services = self.render(backend_database_url=VALID_BACKEND_URL, live=True)
        limits = {"backend": 256, "postgres": 256, "alloy": 256, "caddy": 64, "backup": 64}
        self.assertEqual(set(services), set(limits))
        for name, megabytes in limits.items():
            self.assertNotIn("ports", services[name])
            self.assertEqual(services[name]["mem_limit"], str(megabytes * 1024 * 1024))
            self.assertEqual("front" in services[name]["networks"], name == "caddy")
        self.assertNotIn("container_name", services["postgres"])
        # The server downloads the images of one commit and builds nothing.
        for name, image in (("backend", "unshaken-api"), ("caddy", "unshaken-web"), ("backup", "unshaken-backup")):
            self.assertEqual(services[name]["image"], f"ghcr.io/dhaval-mistry/{image}:test-version")
            self.assertNotIn("build", services[name])

    def test_live_server_trusts_only_the_addresses_it_gives_out(self):
        """A changed address in one file must not open or break the visitor check."""
        services = self.render(backend_database_url=VALID_BACKEND_URL, live=True)
        command = services["backend"]["command"]
        self.assertEqual(command[command.index("--forwarded-allow-ips") + 1],
                         services["caddy"]["networks"]["default"]["ipv4_address"])
        door = (ROOT / "deploy/front-door/compose.yaml").read_text(encoding="utf-8")
        web = (ROOT / "deploy/web.Caddyfile").read_text(encoding="utf-8")
        address = door.split("ipv4_address: ")[1].split()[0]
        self.assertIn(f"trusted_proxies static {address}/32\n", web)

    def test_only_the_backup_part_gets_the_storage_key(self):
        """A break-in elsewhere must not reach the backups. At home there is no backup part."""
        services = self.render(backend_database_url=VALID_BACKEND_URL, live=True)
        holders = [name for name, service in services.items() if "test-secret" in json.dumps(service)]
        self.assertEqual(holders, ["backup"])
        self.assertNotIn("ports", services["backup"])
        self.assertNotIn("backup", self.render(backend_database_url=VALID_BACKEND_URL, auth=True))

    def test_every_part_comes_back_after_docker_restarts(self):
        """Without this, the API runs but the app does not open."""
        for options in ({}, {"auth": True}, {"live": True}):
            for name, service in self.render(backend_database_url=VALID_BACKEND_URL, **options).items():
                self.assertEqual(service.get("restart"), "unless-stopped", name)
