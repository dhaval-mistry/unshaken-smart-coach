# What GitHub does for us

```mermaid
flowchart LR
    A[Pull request] --> B[Run all tests]
    C[Merge to main] --> D[Run all tests] --> E[Build the API, web and backup images] --> F[The server can download them]
```

- [build.yml](build.yml) does all of this. If a test fails, no image is built.
- Each image is marked with its commit. To go back, the server uses an older commit.
- No password is stored here, and none goes into an image.
- It never changes the server.
- [update-live.yml](update-live.yml) is [the update button](../../deploy/update-button.md). Only the owner can put a new version live.
