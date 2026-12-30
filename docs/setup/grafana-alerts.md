# Email alerts for the live server

**Not added yet.** The owner chose to do this later, so no emails are sent today.

```mermaid
flowchart LR
    S[Live server] -->|numbers every minute| G[Grafana Cloud] -->|something is wrong| E[Email to you]
    P[Grafana's own check from outside] -->|opens the site every 5 minutes| G
```

| You get an email when | After |
|---|---|
| The site does not open | 10 minutes |
| The server sends nothing | 10 minutes |
| Memory is above 85% | 10 minutes |
| The disk is above 80% | 10 minutes |
| The database does not answer | 10 minutes |
| The newest backup is older than 26 hours | At once |
| Nobody can see the backups, or none was made yet | 1 hour |

## Add them once, when the server is live

1. **Check the site from outside:** in Grafana Cloud, open **Testing & synthetics > Synthetics** and add an **HTTP** check. Job name `UNShaken`, the live address, one place in the US, every 5 minutes.
2. **Add the alerts:** open **Alerting > Alert rules > More > Import alert rules**. Upload `observability/alerts/alerts.yaml` and choose the source that ends with `-prom`.
3. **Say where the email goes:** open **Alerting > Contact points**, put your email in the default one, and press **Test**.

Don't add them earlier. Without a server, the "silent" alerts fire all the time.

To change an alert for good, change the file too, then run `uv run --no-project python -m unittest tests.test_alerts`.
