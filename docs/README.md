# Documentation

Start here to run the project, understand its design, or make a contribution.
Setup guides describe how to run the implementation; technical designs describe
approved rules and may also record future work or historical decisions.

Reviewing this documentation? Start with the [documentation review guide](REVIEW.md).

## Find what you need

| I want to... | Start here |
|---|---|
| Set up and run locally | [Fresh-machine setup](setup/fresh-machine.md) and [local setup reference](setup/README.md) |
| See how templates and workouts work | [One-page picture](design/workout-and-templates.md) |
| See where exercises and pictures come from | [Exercise library](design/exercise-library.md) |
| Work on the app screens | [Frontend guide](frontend/README.md) |
| Try workout APIs | [Manual workout testing](setup/workout-manual-testing.md) and [Postman collection](setup/workout-lifecycle.postman_collection.json) |
| Understand the system | [Architecture overview](architecture/README.md) |
| Review API rules | [API contracts](api/README.md), [exercises](api/exercises.md), and [workouts](api/workouts.md) |
| Understand stored data | [Database design and diagrams](database/README.md) |
| Review key decisions | [Decision records](decisions/README.md) and [API delivery decisions](architecture/api-delivery-decisions.md) |
| Learn from the code | [Contributor learning guides](learning/README.md) |

## Before changing code

1. Read the issue, its acceptance criteria, and [repository guidance](../AGENTS.md).
2. Read the relevant API, database, authentication and observability designs.
3. Check the existing implementation and tests; an approved design may contain
   historical or future work as well as current rules.
4. Keep changes within the agreed scope. Link the issue and design in the pull
   request and explain the checks performed.

Keep a single maintained home for each technical contract. Link to it rather
than copying its rules into multiple guides. Resolve contradictions explicitly
and preserve approved decisions and security boundaries.
