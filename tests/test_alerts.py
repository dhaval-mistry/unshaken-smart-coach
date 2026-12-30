"""Check that the email alerts fire when they should, and stay quiet when all is well."""

import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALERTS = ROOT / "observability/alerts"


@unittest.skipUnless(shutil.which("docker"), "Docker is unavailable")
class AlertTests(unittest.TestCase):
    """The rules run against made-up numbers in Prometheus' own test tool."""

    def test_alerts_fire_only_when_something_is_wrong(self):
        """See observability/alerts/alerts.test.yaml for the numbers."""
        result = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "-v", f"{ALERTS}:/alerts:ro", "-w", "/alerts",
             "--entrypoint", "promtool", "prom/prometheus:v3.5.0", "test", "rules", "alerts.test.yaml"],
            capture_output=True, text=True, encoding="utf-8", timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_alerts_ask_for_numbers_we_send(self):
        """A renamed number would keep an alert quiet, or make it cry wolf."""
        rules = (ALERTS / "alerts.yaml").read_text(encoding="utf-8")
        alloy = (ROOT / "observability/alloy/server.alloy").read_text(encoding="utf-8")
        backup = (ROOT / "deploy/backup/backup.sh").read_text(encoding="utf-8")
        kept = re.search(r'regex +?= "(node_.*)"', alloy)[1]
        for name in set(re.findall(r"\bnode_\w+", rules)):
            self.assertRegex(name, f"^(?:{kept})$")
        units = {"s": "_seconds", "By": "_bytes", "''": ""}
        sent = {name.replace(".", "_") + units[unit] for name, unit in re.findall(r"report (unshaken\S+) (\S+)", backup)}
        self.assertEqual(set(re.findall(r"\bunshaken_\w+", rules)) - sent, set())

    def test_slow_queries_can_name_every_table(self):
        """Only known table names pass, so a new table must be added to the list."""
        schema = (ROOT / "backend/app/db/schema.py").read_text(encoding="utf-8")
        alloy = (ROOT / "observability/alloy/server.alloy").read_text(encoding="utf-8")
        listed = re.search(r"\?P<table>([a-z_|]+)\)", alloy)[1].split("|")
        self.assertEqual(set(listed), set(re.findall(r'sa\.Table\(\s*"(\w+)"', schema)))


if __name__ == "__main__":
    unittest.main()
