"""Check the Grafana dashboard files."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = sorted((ROOT / "observability/dashboards").glob("*.json"))


class DashboardTests(unittest.TestCase):
    """The files must import into any Grafana and ask for data we really send."""

    def test_each_dashboard_can_be_imported(self):
        """Every dashboard has its own ID, and the owner picks the data sources."""
        boards = [json.loads(file.read_text(encoding="utf-8")) for file in FILES]
        self.assertEqual(len({board["uid"] for board in boards}), len(boards))
        self.assertEqual({board["title"] for board in boards},
                         {"App health", "API health", "Workout activity", "Progress tab", "Server and database"})
        for board in boards:
            choices = {"${" + item["name"] + "}" for item in board["templating"]["list"]}
            for panel in board["panels"]:
                for source in [panel["datasource"], *(target["datasource"] for target in panel["targets"])]:
                    self.assertIn(source["uid"], choices, panel["title"])

    def test_dashboards_skip_grafanas_own_sources(self):
        """Grafana Cloud lists its own sources first, which would leave a dashboard empty."""
        names = ["grafanacloud-me-alert-state-history", "grafanacloud-me-logs", "grafanacloud-me-usage-insights",
                 "grafanacloud-me-prom", "grafanacloud-usage"]
        for file in FILES:
            for item in json.loads(file.read_text(encoding="utf-8"))["templating"]["list"]:
                kept = [name for name in names if re.search(item["regex"].strip("/"), name)]
                self.assertEqual(kept, ["grafanacloud-me-logs", "grafanacloud-me-prom"])

    def test_dashboards_use_known_api_addresses(self):
        """A renamed API address would leave a dashboard empty."""
        known = set(re.findall(r'"(/[^"]+)"', (ROOT / "backend/app/telemetry.py").read_text(encoding="utf-8")))
        used = {route for file in FILES for route in re.findall(r'\\"(/api/[^"\\]+)\\"', file.read_text(encoding="utf-8"))}
        self.assertGreater(len(used), 3)
        self.assertEqual(used - known, set())


if __name__ == "__main__":
    unittest.main()
