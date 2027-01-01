# UNShaken Smart Coach

A collaborative learning project building a fitness coaching application. Contributors learn by working on APIs, databases, authentication, user interfaces, observability and, in future, AI-assisted coaching.

## What works today

- **Local backend:** FastAPI in Docker, PostgreSQL, Google sign-in, private sessions and CSRF protection.
- **Workout APIs:** exercise search and custom exercises; workout templates, sessions, completed and partial workouts, history and previous performance.
- **Local testing:** HTTPS through Caddy, Swagger and a Postman workout collection.
- **Observability:** application logs, metrics and traces, shown in Grafana Cloud if you want it.
- **Exercise library:** 1,142 free exercises with steps, pictures and equipment. See [how it works](docs/design/exercise-library.md).
- **On the internet:** the app is live at https://unshaken.mahantai.com on one small server. Anyone can sign in with Google. See [hosting](docs/design/hosting.md) and [how a change goes live](docs/architecture/deployment.md).
- **App screens:** sign-in, templates, workouts, exercises, body progress, history and profile, in light and dark. See the [frontend guide](docs/frontend/README.md).

**Future work:** AI workout coaching, nutrition features and Apple sign-in.

## How the local system fits together

```mermaid
flowchart LR
    Browser[Browser or Postman] -->|Local HTTPS| Caddy[Caddy]
    Caddy --> API[FastAPI]
    API --> DB[(PostgreSQL)]
    API -->|Sign-in| Google[Google OAuth]
    Caddy -->|App screens and exercise pictures| Files[Our own files]
    API -.->|Logs, metrics, traces| Telemetry[Grafana Cloud, optional]
```

The API checks the signed-in user and owns database access. Sign-in secrets stay on the backend. The [architecture overview](docs/architecture/README.md) links to security rules, API contracts and database design.

## Get started

Follow **[Set up the project](docs/setup/README.md)**. You need Docker, Git and a free Google sign-in client. On Windows, one script does the rest.

Then:

- [Try the API](docs/setup/workout-manual-testing.md) in Swagger or Postman
- [Learn how it works](docs/learning/README.md), step by step
- [Change the code and run the tests](docs/setup/develop.md)
- [All documents](docs/README.md)

Keep passwords, tokens and private configuration out of Git. Use made-up data when you share examples.

## Contribute

Read the issue and [repository guidance](AGENTS.md), create a branch, make a focused change and open a pull request with the checks performed. Review the relevant design and setup guide before changing behavior. Contributors are responsible for understanding and testing their changes, including those made with coding agents.

GitHub issues and pull requests record work and decisions. Ask the maintainer about access to the team project or Discord.

## Intended use

This is a learning project for general fitness and nutrition guidance, not a substitute for advice from a qualified professional. A repository license has not yet been selected; public access does not grant unrestricted reuse rights.
