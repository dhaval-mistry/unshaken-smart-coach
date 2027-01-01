# Go live

```mermaid
flowchart LR
    A[1. AWS: server and storage] --> B[2. GoDaddy: address] --> C[3. Google: sign-in] --> D[4. Run one script] --> E[5. Check]
```

The owner types all passwords and keys, and only on the server. Never in a chat, an issue or Git.

## 1. AWS Lightsail, region Ohio (us-east-2)

| Create | Choose | A month |
|---|---|---|
| Server | Linux, Ubuntu 24.04, 2 GB memory, public IPv4 | $12 |
| Fixed address | Attach it to the server | $0 while attached |
| Backup storage (bucket) | 5 GB, private, **versioning on** | $1 |

- **Firewall of the server** (the **Networking** tab): add HTTPS 443, which is closed at first. Keep HTTP 80. For SSH 22, allow only the Lightsail browser. Nothing else. IPv6 off.
- **Never attach the bucket to the server.**
- The owner makes the bucket's access key: open the bucket, then **Permissions > Access keys > Create access key**. Keep the page open for step 4.

## 2. GoDaddy

For the domain `mahantai.com`, add one record: type **A**, name `unshaken`, value = the server's fixed address. No AAAA record.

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

It asks for your values, shows the database plan, and takes about 5 minutes.

**Typed something wrong?** Do this, then run the script again. It asks only for what is missing.

| Wrong | Do |
|---|---|
| Web address | Remove the `UNSHAKEN_ADDRESS` line with `nano deploy/front-door/.env` |
| Google ID, secret or email | `sudo rm ~/.unshaken/authentication.live.json` |
| Backup or Grafana value | Remove its line with `nano .env`. Leave the other lines alone |

## 5. Check before you use it

- [ ] You can sign in. Another Google account sees "isn't invited yet".
- [ ] `docker compose exec backup backup now`, then `docker compose exec backup backup restore` works.
- [ ] A deleted file can be brought back: put a test file in the storage, delete it, and [bring it back](README.md#backups).
- [ ] The sign-in limit counts each visitor's own address: open `/api/v1/auth/google/start` 11 times within 5 minutes on the computer, until it says "Try again later". A phone on mobile data can still open Google's page. The computer can sign in again after 5 minutes.
- [ ] An app can't reach the server's own SSH or AWS sign-in: `sh deploy/firewall/check.sh` says `OK` for every network.
- [ ] After `sudo reboot`, the app opens again by itself.
- [ ] Grafana shows the server. Add the [dashboard](../docs/setup/grafana-dashboards.md) and the [email alerts](../docs/setup/grafana-alerts.md), and see that a test email arrives.
- [ ] The app on your own computer no longer sends to Grafana, so the numbers don't mix: run `docker compose stop alloy` there, then remove `COMPOSE_PROFILES` from its `.env`.

## Update to a newer version

Use [the button in GitHub](update-button.md). If it doesn't work, wait until the GitHub run on `main` is green. Then, on the server:

```bash
cd unshaken
git pull
bash deploy/setup.sh
```

It makes a backup before it changes the database, and asks you first. If you say no, the old version keeps running.

## Go back to an older version

If sign-in is open to everyone and the older version has no `deploy/sign-in.sh`, first run `bash deploy/sign-in.sh closed`. The older version doesn't know that setting, so nobody could sign in.

Use the commit that worked before. `git reflog` shows the versions this server had:

```bash
git checkout OLD_COMMIT
bash deploy/setup.sh
```

If the update also changed the database, the older version can't read it. Then first bring back the copy that was made before the update:

1. `docker compose exec backup backup list`, then `docker compose exec backup backup restore NAME`
2. In `.env`, change the line to `POSTGRES_DB='restored_X'`, with the name it told you.
3. Run the two commands above. What was saved after the update is only in the newer database.

Later, `git checkout main`, `git pull` and `bash deploy/setup.sh` bring you to the newest version again.
