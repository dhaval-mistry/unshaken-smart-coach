# The update button

Puts the newest version live, without typing commands on the server. Merging code never changes the live app.

```mermaid
flowchart LR
    A[Press Run workflow] --> B[See what is new] --> C{Approve?}
    C -->|No| X[Nothing changes]
    C -->|Yes| D[Backup, if the database changes] --> E[Update] --> F[Check that the app opens]
```

## Update the live app

1. In GitHub, open **Actions > Update the live app > Run workflow**. Keep `main`, and press **Run workflow**.
2. Open the run. Under **What you approve** you see what is new, and if the database changes.
3. Press **Review deployments**, choose **live**, then **Approve and deploy**. To stop, press **Reject**.
4. Wait until the page says **Live**. The app can be away for a moment while it restarts.

| You see | Do |
|---|---|
| Not green yet | Wait for the tests of `main`, then start again |
| Not the newest version | Cancel this run and press **Run workflow** again |
| Stopped, with a reason | Read the reason. It says at which step it stopped |
| The connection broke, or you cancelled the run | The server may still finish the update. Wait 10 minutes, then start again |
| Another update is still running, also after 30 minutes | Restart the server in Lightsail, then start again. WayHall is away for a few minutes too |

It is safe to press the button again. [The steps by hand](go-live.md#update-to-a-newer-version) still work, but not while the button runs.

## Set it up once

**First:** turn on two-step sign-in for your GitHub account. Whoever controls it can approve an update.

**1. Mark the server.** In Lightsail, open the server, then **Tags**. Add a key-value tag: key `update-button`, value `unshaken`. Note the server's name.

**2. Add the AWS permission.** Download [update-button.yaml](aws/update-button.yaml). In the AWS console, choose the region **Ohio (us-east-2)** and open **CloudFormation > Create stack**.

- Upload the file, and name the stack `unshaken-update-button`.
- Tick the box that says it makes IAM resources, and create it.
- If it says the provider already exists, delete the stack and make it again with **yes** for GitHubIsAlreadyInThisAccount.
- At the end, open **Outputs** and copy the value of **Role**.

**3. Turn on the approval.** In the GitHub repository, open **Settings > Environments > New environment**, and name it `live`.

- **Required reviewers:** you. Leave **Prevent self-review** off.
- Turn off **Allow administrators to bypass**.
- **Deployment branches:** only `main`.
- **Environment secrets:** `AWS_ROLE` is the value from step 2, and `SERVER_NAME` is the server's name.
- Press **Save protection rules**, then look again that all of this is set.

**4. After the first update,** open the server's **Networking** tab in Lightsail. Ports 80 and 443 must be open to everyone, and 22 only to the Lightsail browser.

## What keeps it safe

- GitHub keeps no AWS key. For each approved update, AWS gives access for one hour at most.
- The AWS permission covers only the server with the tag: get a short key for it, and set its open ports. It can also read which ports your other Lightsail servers have open, because AWS can't limit that.
- **That short key can do everything on the server,** and WayHall runs there too. So only you approve.
- SSH opens for GitHub's one machine, and closes again, also after a failure. The Lightsail window keeps working.
- If GitHub's machine dies in the middle, its address can stay open. The next update removes it.
- GitHub checks the server's own key before it connects.
- The log is public. It shows only our own short messages. The full log is on the server: `~/.unshaken/last-update.log`.
- A database change that you did not see stops the update.

**To remove it:** delete the stack in CloudFormation. Then GitHub can't reach the server.
