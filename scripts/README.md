# Scripts

| File | What it does |
|---|---|
| `setup.ps1` | Sets up the project on a new Windows computer. See the [setup guide](../docs/setup/README.md) |
| `app-login.sql` | What the app's own database login may do |
| `verify_front_door.py` | Checks the live server setup in a temporary copy: addresses, sign-in limit, separation, backup and restore |
| `verify_firewall.py` | Checks on a temporary server that apps can't reach its SSH or AWS sign-in |
| `verify_auth_proxy.py` | Checks HTTPS and the sign-in limit with a temporary database |
| `sync_agents.py` | Copies the agent roles for Codex and Claude Code |
