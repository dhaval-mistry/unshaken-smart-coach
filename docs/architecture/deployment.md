# How a change goes live

GitHub tests and builds every change by itself. A person decides what is merged, and when it goes live.

```mermaid
flowchart LR
    subgraph CI[Test and build]
        A[Pull request] --> B[All tests] --> C{Owner merges?}
        C -->|Yes| D[Tests again, then build the images]
    end
    subgraph CD[Go live, with one button]
        E[Press the button] --> F[See what is new] --> G{Owner approves?}
        G -->|Yes| H[Update the server] --> I[Check that the app opens]
    end
    D -.->|ready, but not live| E
```

Merging never changes the live app. In the usual words: continuous integration and delivery, with a manual approval.

## The parts

| Part | What it does |
|---|---|
| GitHub Actions | Runs the tests, builds the app, and has the button |
| GitHub's image storage | Keeps each built version, marked with its commit |
| AWS | Gives GitHub access for a short time, only after the approval |
| The server | Downloads the built version and starts it. It never builds |

## What happens after the approval

```mermaid
sequenceDiagram
    actor O as Owner
    participant G as GitHub
    participant A as AWS
    participant S as Server
    O->>G: Approve
    G->>A: I am the approved update job
    A-->>G: Access for a short time
    G->>A: Let my machine reach the server
    G->>S: Start the update
    S->>S: Download the new version
    S->>S: Backup, if the database changes
    S->>S: Start the new version
    G->>S: Does the app answer?
    G->>A: Close the access
    G-->>O: Live, or stopped and why
```

## What keeps it safe

- **No AWS key or server password is in the code or in GitHub.** The app's own passwords stay on the server.
- Before the approval, GitHub can't log in to the server.
- Only a version with green tests can go live, and only from `main`.
- A failed backup, or a database change that was not shown, stops the update.
- The log is public, so it shows only short messages.

## More

| I want to | Read |
|---|---|
| Update the live app, or set up the button | [The update button](../../deploy/update-button.md) |
| See what GitHub runs | [GitHub workflows](../../.github/workflows/README.md) |
| Go back to an older version | [Go live](../../deploy/go-live.md#go-back-to-an-older-version) |
| See the server and its parts | [Hosting](../design/hosting.md) |
