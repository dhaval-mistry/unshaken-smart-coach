# Hosting: one server for UNShaken and WayHall

Approved by the owner on 2026-12-29. **Both apps are live on this server:** UNShaken since 2026-12-29, WayHall since 2026-12-30.

| Part | Now |
|---|---|
| UNShaken | Live. Anyone can sign in with Google |
| WayHall | Live. Its logs, metrics and traces do not go to Grafana |
| Backups | Every night. A full restore worked, and so did bringing back a deleted file |
| Dashboard | In Grafana Cloud |
| Email alerts | Later, the owner's choice |
| WayHall's old server | Deleted on 2026-12-30 |

```mermaid
flowchart TB
    V["Phone or web"] -->|HTTPS| F
    subgraph S["One Lightsail server in Ohio: 2 GB, Docker"]
        F["Front door: Caddy"] -->|WayHall address| W["WayHall"]
        F -->|unshaken.mahantai.com| U["UNShaken web"]
        U --> A["UNShaken API"]
        A --> D[("PostgreSQL")]
        L["Alloy: collects logs, metrics, traces"]
    end
    W -->|limited AWS key| B["Bedrock and web search"]
    L ==> G["Grafana Cloud"]
    D -->|every night| K[("Backup storage")]
```

## Cost

| Item | A month |
|---|---|
| Server: 2 GB memory, 60 GB disk, 3 TB traffic, fixed address | $12 |
| Backup storage: 5 GB | $1 |
| HTTPS, Grafana Cloud free plan, building the apps on GitHub | $0 |
| **Both apps** | **$13, plus Bedrock use** |

WayHall's old server cost about $21 a month. It is deleted.

## Memory (2,048 MB)

This was the plan. With both apps live, a full Stock Lens run used 54% of the server's memory at most.

| Part | Expected at its busiest | Hard limit |
|---|---|---|
| Linux and Docker | 300 (estimate) | none |
| WayHall | 600 (measured in a Stock Lens run) | 800 |
| UNShaken API | 100 (76 measured when quiet) | 256 |
| PostgreSQL | 120 (52 measured when quiet) | 256 |
| Alloy, with the new server and database data | 200 (59 measured today) | 256 |
| Front door and UNShaken web | 40 (14 measured for one) | 128 |
| Backup, busy for a moment at night | under 64 | 64 |
| **Total** | **about 1,420, so about 630 free** | **2,060 with Linux. The swap file covers the last 12** |

- A 2 GB swap file is the reserve. One app that reaches its limit restarts without stopping the other.
- **Move to 4 GB ($24)** if memory stays above 85% for 10 minutes, or an app is stopped for using too much.
- The processor is shared: 20% all the time, more in short bursts. So GitHub builds the apps, not the server.

## Safety

| Risk | What we do |
|---|---|
| WayHall is public and has no login | It gets its own network. It can't reach UNShaken, the database or the backups |
| **Any Google account could join UNShaken.** Google's test-user list does not block apps that only ask for name and email | A list of allowed emails in our API. The owner can open it to everyone with one command |
| The stored AWS key leaks | It can only do what WayHall's server role does today: its Bedrock models, the Digital Twin chat and web search. Replaced every 90 days |
| Open ports | Only 80 and 443 are open to everyone. Port 22 is open only to the Lightsail console, and during an update to GitHub's one machine. The database is never open |
| Someone takes over the owner's GitHub account | They could approve an update and reach the server, so two-step sign-in must be on. GitHub keeps no AWS key. See [the update button](../../deploy/update-button.md) |
| Someone breaks into an app | Two firewall rules keep every app away from the server's own SSH and AWS sign-in |
| Fake visitor addresses get around the sign-in limit | The API trusts only our front door. Checked on the live server on 2026-12-30. |

## What you see in Grafana

| Part | Logs | Metrics | Traces |
|---|---|---|---|
| UNShaken web and API | Today | Today | Today |
| WayHall | No | Only its memory and processor, as a part of the server | No |
| Database | New: errors, slow queries | New: size, connections | Shown as steps in API traces |
| Server and containers | New | New: processor, memory, disk | A server has none |

- Logs never hold names, emails, workout values, or WayHall questions and answers.
- Later, you get an email when a site is down, memory or disk is nearly full, or a backup is missing.

## Backups

Every night, a copy of the database goes to private storage outside the server. We keep 14 days. The storage keeps old versions, so a deleted copy can be brought back: this worked with a test file on 2026-12-30. A full restore worked on 2026-12-29. We test it again every 3 months. If the server is lost, you lose one day at most, as long as the last backup worked. Until the email alerts exist, look at the backup's age in Grafana.

## Steps

All steps are done. The owner chose to delete the old server on 2026-12-30, without waiting the 7 days.

```mermaid
flowchart TD
    A["1. Code and tests on your computer"] --> B{"Your yes"}
    B --> C["2. Create the server and backups"]
    C --> D["3. UNShaken live, only for you"]
    D --> E["4. Test WayHall on a temporary address"]
    E --> F{"Your yes"}
    F --> G["5. You switch the WayHall record"]
    G --> H["6. WayHall fine for 7 days"]
    H --> I{"Your yes"}
    I --> J["7. Delete the old servers"]
```

- **Going back** to the old server is no longer possible. WayHall's repository still has the code to build it again.
- **Before step 7**, the saved Stock Lens reports were copied. The old QueryQuest site was already gone.

**Later, as separate work:** the UNShaken door in the WayHall hall. A license, on hold by the owner.

## What must change in the code

| UNShaken | WayHall |
|---|---|
| Settings for the live address | Work in its own Docker network |
| Allowed emails | Use the AWS key from a private file |
| Front door, backups, alerts | |
| Database and server data in Alloy | Drop the CloudFront check |

## What we need from you

| When | You do |
|---|---|
| Step 2 | Sign in to AWS. Create the limited key and enter all passwords and keys on the server |
| Step 3 | Add the `unshaken` record. Create a Google sign-in client with `https://unshaken.mahantai.com/api/v1/auth/google/callback` |
| Step 4 | Add a GoDaddy record for the temporary address |
| Step 5 | Change the WayHall record in GoDaddy |
| Step 7 | Say yes to each deletion |
