# Go live

```mermaid
flowchart LR
    A[1. AWS: server and storage] --> B[2. GoDaddy: address] --> C[3. Google: sign-in] --> D[4. Run one script] --> E[5. Check]
```

The owner types all passwords and keys, and only on the server. Never in a chat, an issue or Git.

## 1. AWS Lightsail, region Oregon (us-west-2)

| Create | Choose | A month |
|---|---|---|
| Server | Linux, Ubuntu 24.04, 2 GB memory, public IPv4 | $12 |
| Fixed address | Attach it to the server | $0 while attached |
| Backup storage (bucket) | 5 GB, private, **versioning on** | $1 |

- **Firewall of the server:** 80 and 443 open to everyone. 22 only for the Lightsail browser window. Nothing else. IPv6 off.
- **Never attach the bucket to the server.**
- The owner makes the bucket's access key: open the bucket, then **Permissions > Access keys > Create access key**. Keep the page open for step 4.

## 2. GoDaddy

Add one record: type **A**, name `unshaken`, value = the server's fixed address. No AAAA record.

## 3. Google

In Google Cloud Console, open **Google Auth Platform > Clients > Create client** and choose **Web application**.

| Field | Value |
|---|---|
| Authorized redirect URI | `https://unshaken.mahantai.com/api/v1/auth/google/callback` |

Keep the client ID and secret for step 4. Don't reuse the client from your computer.

## 4. On the server

In Lightsail, open the server and choose **Connect using SSH**. Then:

```bash
git clone https://github.com/dhaval-mistry/unshaken-smart-coach.git unshaken
cd unshaken
bash deploy/setup.sh
```

The first run installs Docker. Close the window, open it again, and run it once more:

```bash
cd unshaken
bash deploy/setup.sh
```

It asks for your values, shows the database plan, and takes about 5 minutes. If you typed something wrong, remove that line from `.env` and run it again. For the Google values, use `sudo rm ~/.unshaken/authentication.live.json`.

## 5. Check before you use it

- [ ] You can sign in. Another Google account sees "isn't invited yet".
- [ ] `docker compose exec backup backup now`, then `docker compose exec backup backup restore` works.
- [ ] A deleted copy can be brought back from the bucket's versions.
- [ ] After `sudo reboot`, the app opens again by itself.
- [ ] Grafana shows the server. Add the [dashboard](../docs/setup/grafana-dashboards.md) and the [email alerts](../docs/setup/grafana-alerts.md).
- [ ] The app on your own computer no longer sends to Grafana, so the numbers don't mix: remove `COMPOSE_PROFILES` from its `.env`.

## Update to a newer version

Wait until the GitHub run on `main` is green. Then, on the server:

```bash
cd unshaken
git pull
bash deploy/setup.sh
```

It makes a backup before it changes the database, and asks you first.
