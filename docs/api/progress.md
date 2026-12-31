# Progress API

Body numbers by day. See the [shared rules](foundation.md).

```mermaid
flowchart LR
    G[Open: my body and all days] --> S[Save a day] --> G
    G --> B[Save units, height, target] --> G
```

| Action | Call | Success |
|---|---|---|
| Open | `GET /api/v1/progress` | `200` |
| Save units, height and target | `PUT /api/v1/progress/my-body` | `200` |
| Save a day | `PUT /api/v1/progress/entries/2026-12-30` | `200` |
| Delete a day | `DELETE /api/v1/progress/entries/2026-12-30` | `204`, or `404` if there is none |

```json
{ "weight_kg": 82.554, "waist_cm": 91.44 }
```

- Numbers are always in kg, cm and percent. The app converts them to each person's units.
- Saving a day replaces all of it. Leave out what was not measured, but send at least one number.
- My body needs all four fields. `null` means "not set".
- A future day, or a number outside 1 to 700 kg, 300 cm or 100%, gets `422`.
