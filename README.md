# UNShaken Smart Coach

A collaborative learning project building a fitness coaching application. Contributors learn by working on APIs, databases, authentication, observability and, in future, user interfaces and AI-assisted coaching.

## What works today

- **Local backend:** FastAPI in Docker, PostgreSQL, Google sign-in, private sessions and CSRF protection.
- **Workout APIs:** exercise search and custom exercises; workout templates, sessions, completed and partial workouts, history and previous performance.
- **Local testing:** HTTPS through Caddy, Swagger and a Postman workout collection.
- **Observability:** application logs, metrics and traces, with an optional local Grafana stack.

ExerciseDB search is on demand. Storing real provider references remains disabled until the subscription permits the required retention; custom exercises and synthetic provider data support local testing. See the [approved provider direction](docs/architecture/api-delivery-decisions.md#local-provider-direction).

- **App screens:** sign-in and menu. Other screens are being built; see the [frontend guide](docs/frontend/README.md).

**Future work:** AI workout coaching, nutrition features, Apple sign-in and cloud deployment. The backend APIs are available for local development; this does not mean those future features are complete.

## How the local system fits together

```mermaid
flowchart LR
    Browser[Browser or Postman] -->|Local HTTPS| Caddy[Caddy]
    Caddy --> API[FastAPI]
    API --> DB[(PostgreSQL)]
    API -->|Sign-in| Google[Google OAuth]
    API -->|Optional on-demand search| Provider[Exercise provider]
    API -.->|Logs, metrics, traces| Telemetry[Optional Grafana stack]
```

The API checks the signed-in user and owns database access. Provider credentials stay on the backend. The [architecture overview](docs/architecture/README.md) links to security rules, API contracts and database design.

## Get started

1. Clone the repository: `git clone https://github.com/dhaval-mistry/unshaken-smart-coach.git`.
2. Follow the [fresh-machine setup guide](docs/setup/fresh-machine.md) for prerequisites, private configuration and starting the application.
3. Open [local Swagger](https://localhost:8443/docs) after setup, or import the [Postman collection](docs/setup/workout-lifecycle.postman_collection.json). See the [manual workout guide](docs/setup/workout-manual-testing.md) for the session and CSRF steps.
4. Explore the [documentation home](docs/README.md) and [learning guides](docs/learning/README.md) for architecture, technical contracts and code walkthroughs.

Keep passwords, tokens and private configuration out of Git. Use synthetic data when developing or sharing examples.

## Contribute

Read the issue and [repository guidance](AGENTS.md), create a branch, make a focused change and open a pull request with the checks performed. Review the relevant design and setup guide before changing behavior. Contributors are responsible for understanding and testing their changes, including those made with coding agents.

GitHub issues and pull requests record work and decisions. Ask the maintainer about access to the team project or Discord.

## Intended use

This is a learning project for general fitness and nutrition guidance, not a substitute for advice from a qualified professional. A repository license has not yet been selected; public access does not grant unrestricted reuse rights.
