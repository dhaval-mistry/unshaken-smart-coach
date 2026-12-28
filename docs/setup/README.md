# Set up the project on your computer

One guide, from an empty computer to a running app. You need about 3 GB of free disk space.

```mermaid
flowchart LR
    A[1. Install Docker and Git] --> B[2. Fork and clone] --> C[3. Make a Google sign-in client]
    C --> D[4. Run the setup script] --> E[5. Open the app] -.-> F[6. Grafana Cloud, optional]
```

## 1. Install

- [Docker Desktop](https://www.docker.com/products/docker-desktop/). Start it and wait until it is ready.
- [Git](https://git-scm.com/downloads)

You do not need Python, Node or PostgreSQL. They run inside Docker.

## 2. Fork and clone

Press **Fork** on [the project page](https://github.com/dhaval-mistry/unshaken-smart-coach). Then, in PowerShell:

```powershell
git clone https://github.com/YOUR-NAME/unshaken-smart-coach.git
cd unshaken-smart-coach
```

## 3. Make a Google sign-in client

Everyone makes their own. It is free.

1. Open the [Google Cloud console](https://console.cloud.google.com/auth/clients) and create a project.
2. If Google asks, fill in the app name and your email, and choose **External** users.
3. Under **Audience**, add your own Google account as a **test user**.
4. Under **Clients**, choose **Create client**, then **Web application**.
5. Under **Authorized redirect URIs**, add exactly:

   ```text
   https://localhost:8443/api/v1/auth/google/callback
   ```

6. Keep the **Client ID** and **Client secret** open for the next step. Never share the secret.

## 4. Run the setup script

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

It asks for the two Google values and does the rest:

```mermaid
flowchart TB
    S1[Private settings with new passwords] --> S2[Build the app] --> S3[Database: all tables, types and body parts]
    S3 --> S4[A limited login for the app] --> S5[1,142 exercises with pictures, and 3 basic templates] --> S6[Start the app] --> S7[Ask to trust the local certificate]
```

If it stops, read the last line, fix that, and run it again. It continues where it stopped.

| It makes | Where |
|---|---|
| Your settings and database passwords | `.env` in the project. Git ignores it |
| Your Google values | `.unshaken` in your user folder |
| Exercise pictures, about 160 MB | `.unshaken\exercise-pictures` |
| Your database | A Docker volume on your computer |

## 5. Open the app

Open [https://localhost:8443](https://localhost:8443) and sign in with Google. Start with a basic template.

| I want to | Command |
|---|---|
| Stop the app | `docker compose stop` |
| Start it again | `docker compose up -d` |
| See what went wrong | `docker compose logs backend caddy` |
| Restart it | `docker compose up -d --force-recreate backend caddy`. Not `restart`, which breaks the connection |
| Get the newest version | `git pull`, then run the setup script again |

**Keep it safe**

- Never use `docker compose down -v`. It deletes your database.
- Never share `.env`, the `.unshaken` folder, or the Docker volumes. One volume holds the private key of your certificate.
- If a password, secret or token leaks, make a new one right away.

## 6. Grafana Cloud (optional)

The app works without it. To see logs, metrics and traces, follow [Grafana Cloud](grafana-cloud.md),
then add the [three dashboards](grafana-dashboards.md).

## If something goes wrong

| You see | Do this |
|---|---|
| Another program uses port 5432 | You may have PostgreSQL installed. Stop it, then run the script again |
| Another program uses port 8443 | Close that program. The app needs this port, because Google knows it |
| A container or database already exists | You set this up before. Put your old `.env` back, and see [older setups](#you-set-it-up-before-this-guide). Delete the old database only if you are sure you don't need it |
| The browser warns about the certificate | Run the script again and answer `y`, then restart the browser. Firefox: import `.unshaken\local-certificate.crt` in its settings |
| Google says `redirect_uri_mismatch` | Check the address in step 3. It must match exactly |
| Google says access is blocked | Add your account as a test user in step 3 |
| Wrong Google values | Delete `.unshaken\authentication.local.json`, run the script again, then `docker compose up -d --force-recreate backend caddy` |

## You set it up before this guide

The script stops, because it did not make your `.env`. Your setup keeps working. Do this once:

1. Add these lines to `.env`, if they are missing. Use your own paths.

   ```dotenv
   COMPOSE_FILE=compose.yaml;compose.auth.yaml
   USC_LOCAL_AUTH_FILE="C:/Users/you/.unshaken/authentication.local.json"
   USC_EXERCISE_PICTURES="C:/Users/you/.unshaken/exercise-pictures"
   ```

   `BACKEND_CONTAINER_DATABASE_URL` must have your app login. If you use your own extra Compose file, add it to the first line.
2. If you use Grafana Cloud, also do step 3 of [its guide](grafana-cloud.md#set-it-up).
3. For each database update, make a [backup](develop.md#change-the-database) first. Then run this in PowerShell,
   with your own names and passwords from `.env` in place of the capital words:

   ```powershell
   $env:DATABASE_URL = "postgresql://ADMIN:PASSWORD@postgres:5432/DATABASE"
   docker compose run --rm --no-deps -e DATABASE_URL backend unshaken-db plan
   docker compose run --rm --no-deps -e DATABASE_URL backend unshaken-db upgrade --approve-target TOKEN
   Remove-Item Env:DATABASE_URL
   Get-Content scripts/app-login.sql -Raw | docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U ADMIN -d DATABASE
   ```

   The last line gives the app login its rights to new tables. The file is for a login named `usc_runtime`.
   If yours has another name, change it in a copy of the file.

## Mac and Linux

> These steps do the same by hand. They are not tested on a real Mac or Linux computer yet. Please report problems.

Do steps 1 to 3 above. Then:

```bash
# Settings. Safe to repeat
mkdir -p ~/.unshaken/exercise-pictures
chmod 700 ~/.unshaken
test -e ~/.unshaken/authentication.local.json || cp docs/setup/authentication.local.example.json ~/.unshaken/authentication.local.json
test -e .env || cp .env.example .env   # never replaces your own
chmod 600 .env ~/.unshaken/authentication.local.json
openssl rand -hex 24   # run it twice: one password for the administrator, one for the app
```

Put your Google values in `~/.unshaken/authentication.local.json`. Then fill in `.env`:

```dotenv
COMPOSE_FILE=compose.yaml:compose.auth.yaml
POSTGRES_PASSWORD=<administrator password>
BACKEND_CONTAINER_DATABASE_URL=postgresql://usc_runtime:<app password>@postgres:5432/unshaken_smart_coach
USC_LOCAL_AUTH_FILE=/full/path/to/.unshaken/authentication.local.json
USC_EXERCISE_PICTURES=/full/path/to/.unshaken/exercise-pictures
```

On Linux, also add `USC_AUTH_BACKEND_USER=1000:1000`, with the numbers from `id -u` and `id -g`.

```bash
# Database. The administrator address is only for this terminal.
docker compose build
docker compose up -d --wait postgres
export DATABASE_URL="postgresql://unshaken:<administrator password>@postgres:5432/unshaken_smart_coach"
docker compose run --rm --no-deps -e DATABASE_URL backend unshaken-db plan
docker compose run --rm --no-deps -e DATABASE_URL backend unshaken-db upgrade --approve-target <token from the plan>

# The app login
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U unshaken -d unshaken_smart_coach < scripts/app-login.sql
docker compose exec postgres psql -U unshaken -d unshaken_smart_coach -c '\password usc_runtime'   # type the app password

# Exercises and pictures
docker run --rm -v "$PWD/backend/scripts:/code:ro" -v "$HOME/.unshaken/exercise-pictures:/out" python:3.12-slim \
  sh -c 'pip install -q "pillow==12.*" && python /code/convert_open_exercises.py /out'
docker compose run --rm --no-deps -e DATABASE_URL -v "$HOME/.unshaken/exercise-pictures:/pictures:ro" \
  backend python -m app.exercise_import /pictures/open-exercises.json --save
unset DATABASE_URL

# Start, and get the certificate
docker compose up -d --wait
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ~/.unshaken/local-certificate.crt
```

Trust the certificate:

- **Mac:** `security add-trusted-cert -k ~/Library/Keychains/login.keychain-db ~/.unshaken/local-certificate.crt`
- **Ubuntu or Debian:** `sudo cp ~/.unshaken/local-certificate.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates`.
  Chrome and Firefox on Linux may need it imported in their own settings.

## Next

- [Change the code and run the tests](develop.md)
- [Try the API in Swagger or Postman](workout-manual-testing.md)
- [Learn how it works](../learning/README.md)
- [Use Codex or Claude Code on this project](development-agents.md)
