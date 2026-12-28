# Exercise API design

The app uses our own stored exercises. See [how the exercise library works](../design/exercise-library.md).

```mermaid
flowchart LR
    L[Search or browse] --> D[How to do it] --> P[Last times]
    N[Make your own] --> D
```

| The app wants | Call |
|---|---|
| A list, or a search | `GET /api/v1/exercises?q=barbell squat` |
| How to do one | `GET /api/v1/exercises/{id}` |
| Last times | `GET /api/v1/exercises/{id}/performances` |
| A new exercise of your own | `POST /api/v1/exercises` |

`GET /api/v1/exercises/{id}` answers `404` for someone else's custom exercise. Example:

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Barbell Bench Press",
  "type": "Barbell",
  "body_part": "Chest",
  "measurement_kind": "reps",
  "source_type": "provider",
  "picture": "/pictures/open-exercises/small/barbell-bench-press.webp",
  "moving_picture": "/pictures/open-exercises/moving/barbell-bench-press.webp",
  "steps": ["Lie on the bench.", "Lower the bar.", "Push it up."],
  "muscles": ["Chest"],
  "helper_muscles": ["Triceps"],
  "equipment": ["Barbell", "Bench"],
  "credit": {"name": "Open Exercises Dataset", "author": "Laurent Wu", "url": "https://github.com/laurentwu/open-exercises-dataset", "license": "CC BY 4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/"}
}
```

- A custom exercise has no picture, steps, equipment or credit yet.
- Lists, templates and the active workout also carry `picture`. It is `null` when there is none.
- Every word of `q` must be in the name or in the other names of the exercise.

**Old, not used by the app:** live ExerciseDB search (`/exercises/search?live=true`) and
`POST /provider-exercises`. They still work. The sections about them below are kept as a record.

## Details

**Status: #21, #22, #87 and stored library reads (#69, #67, #73) are implemented.** This is the canonical
contract for issues [#21](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/21)
and [#22](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/22).
Use the [shared HTTP/access rules](foundation.md#private-access-and-error-boundary)
and [database model](../database/design.md). The approved scope is stored search, live read-only previews and custom creation. Minimal provider references are approved subject to applicable retention rights; synthetic provider development may proceed now.

<a id="epic-1-stored-library-proposal"></a>

## Epic 1 stored library

Use `GET /api/v1/exercises` to browse the database without a required search
term. Live previews use `GET /api/v1/exercises/search`. Both reads share stored
ordering and visibility rules. Browsing requires no provider calls.

- Browse accepts optional `q`, `limit` (default 20, range 1–50) and `cursor`.
  Omitted `q` lists visible exercises; a supplied term follows current stored
  search validation. Sort by normalized name and UUID.
- `category_id` and `body_part_id` are optional. Use the existing
  lookup IDs, accept positive small integers, and apply filters together in SQL
  before pagination. A well-formed filter with no matches returns an empty
  page. Reject malformed, repeated or unknown query fields and cursors that
  do not match the normalized term and filters with the shared `422`.
- Example: `GET /api/v1/exercises?body_part_id=5&category_id=1&limit=20`
  returns `{"items":[],"next_cursor":null}` when no visible stored rows match.
  Each item uses the stored search fields including internal UUID, name,
  classification IDs, effective measurement kind and `source_type` (`custom`
  or `provider`).
- `GET /api/v1/exercises?source_type=custom` uses the stored source enum
  from [#73](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/73).
  It combines with the other filters before pagination.
  Include it in cursor validation and reject unsupported values with `422`.
  Provider source refers to stored eligible records. Live previews stay on
  their existing route and keep their existing retention rules.

Show only active rows the verified caller can use: stored provider records
and the caller's own custom exercises. Use existing safe errors and bounded
lookup telemetry. Keep search terms, cursor values and private IDs out of
telemetry. Test filters across page boundaries and two-user isolation; assert
that browse never calls a provider. For the seven concepts, a selected browse
result supplies the ID, name, source, classification and measurement kind.
Reuse it for selection. The detail endpoint was added with #87.

## Approved constraints and dependencies

A user can discover/use only their own custom exercises. Stored shared/provider
exercises and live provider matches are distinct sources. Search is on demand,
never a startup/full-catalog import. Provider outage must not hide available
stored matches or present an incomplete result as complete.

Custom creation stores nonblank name, selected active category, deliberately
selected active body part, and verified ownership. Names may repeat. None is an
explicit real body-part choice. Bodyweight offers reps or duration; other
categories retain their approved kind. Weight is not required to define an
exercise. Effective exercise kinds are implemented by migration 0003 (#30).

#14 supplies existing choices. Google authentication is implemented in merged PR #50; use its shared session identity and CSRF boundary. Client-supplied user IDs never select an owner. #21 provider persistence additionally waits for the rights
record below. No custom edit/delete, account-linking, sample administration,
bulk import or UI is added by these stories.

## Approved endpoint summary

| Method/path | Action | Result |
|---|---|---|
| `GET /api/v1/exercises/search` | Search stored records and explicitly request live search | `200` app-owned items plus explicit provider availability |
| `POST /api/v1/provider-exercises` | Select permitted minimal reference (synthetic or rights-cleared) | `201` new or `200` existing reference |
| `POST /api/v1/exercises` | Create a private custom exercise | `201` exercise identity and classification |

These are application contracts, not claimed ExerciseDB vendor endpoints.
Provider credentials and provider request construction remain backend-only.

## Search and provider selection

### Approved read-only search

Require a nonblank `q` and an explicit `live=true|false` query option.
Trim q to 1–100 characters. Stored search uses limit=20 by default, maximum 50, and a validated opaque cursor. Live previews have a separate maximum of 20. These bounds do not promise complete vendor pagination.
Unknown query fields/body are rejected with `422 invalid_request`. Do not
search all user data when a query is absent.

Filter custom ownership in the database query before serialization, not after
fetching a mixed-user result. Use bound parameters and app-controlled matching;
a search string is data, never SQL, telemetry text or an authorization scope.
Every word must be in the name or another name, ignoring capitals. Results are ordered by normalized name then UUID for stored matches. Return next_cursor plus separate stored_truncated and live_truncated flags. Bind the cursor to the normalized search and ordering. Do not imply results are exhaustive.

Response shape (synthetic example):

```json
{
  "items": [
    {
      "source": "stored",
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Synthetic squat",
      "category_id": 1,
      "body_part_id": 9,
      "measurement_kind": "reps"
    }
  ],
  "provider": {"status": "unavailable", "reason": "timeout"},
  "next_cursor": null,
  "stored_truncated": false,
  "live_truncated": false
}
```

Provider status is `not_requested`, `available` or `unavailable`; reasons use
fixed safe categories, not raw exception messages. Live items use source=live_provider and only provider, provider_id and name from the bounded validated provider response. Keep category_id, body_part_id and measurement_kind absent until a future approved mapping. Real-provider previews stay unselectable until applicable ID/name and historical snapshot rights are confirmed. Synthetic adapter results can exercise the approved selection contract below. Expose only reviewed
app-owned fields. Do not claim a vendor result has a valid application category,
body part or kind until the adapter validates that mapping. Invalid items
cannot become partially persisted exercises.

When live search fails, return stored matches with the explicit unavailable
state; an empty items array still carries that state. Approved distinction:
an unavailable provider with a working local query can return `200`;
an unavailable application database returns the shared
`503 database_unavailable` rather than pretending local matches are empty.
A malformed provider response counts as live unavailable unless individually
validated items can be reported without implying a complete result.

Approved budgets: a three-second total provider-call budget and a five-second
end-to-end search budget including the local read. Allocate remaining time
rather than adding independent full-length waits. Cancel/close requests and
connections on deadline. Final provider-specific retries/quota handling must
come from verified documentation; do not retry a whole search indefinitely.
Routine verification uses deterministic provider stubs, not paid/live calls.

### Approved minimal provider references

Use a small provider-independent adapter for search and on-demand details.
Production requests still use the selected provider's verified endpoints/terms.
Synthetic adapters are permitted for development and all routine tests; external
provider licensing does not block local/custom exercises or the workout APIs.

POST /api/v1/provider-exercises selects a provider reference. Accept provider,
provider_id and explicit application category/body-part/measurement kind.
Resolve the selected provider ID through the configured adapter outside a DB
transaction; never trust a client URL, raw payload or supplied name as verified.
Save only provider_id and name as provider-derived information. Store provider
namespace, internal UUID and validated app-owned classification. Use the unique
provider identity to return an existing accessible reference (200) or atomically
create a new reference (201). Reject classification conflicts safely with 409
rather than overwriting an existing exercise. Return the same minimal shape as
custom creation plus provider identity. Live details/media are fetched on demand;
no raw responses, descriptions, instructions or media are permanently stored.
Existing historical classification/names remain captured independently of vendor
availability, subject to confirmed rights.

Synthetic ID/name references may be retained in disposable development databases.
Real ExerciseDB ID/name retention remains disabled until the subscription's exact
permission covers permanent references and historical name snapshots. Return
409 provider_retention_not_permitted for a disallowed selection. Do not copy
restricted content into custom exercise rows. No provider cache table or bulk
import is introduced.

The existing provider_exercises and exercises tables support this minimal shape,
with optional extended payload fields left null. No rights clearance is implied
by that schema. Future provider selection cannot silently change D2 kind rules.
## Create a private custom exercise

Approved request:

```json
{
  "name": "Plank",
  "category_id": 4,
  "body_part_id": 6,
  "measurement_kind": "duration"
}
```

Approved response: `201` with the generated exercise UUID, trimmed name,
category/body-part IDs and effective kind. It does not expose another user's
ownership or provider secrets. The server supplies `source_type=custom` and
the verified creator; request fields such as `created_by_user_id` are rejected.

For Bodyweight require an explicit reps/duration choice. For other categories
derive the kind from the selected category and reject a supplied mismatch.
Validate active choices within the transaction so a concurrent deactivation
cannot produce an invalid form choice. Insert the base exercise and its custom
subtype in one transaction; failure rolls back both. The database's subtype and
owner checks are additional enforcement, not a replacement for route authorization.
No name de-duplication, provider/model request or sample insertion occurs.

Errors under the shared safe envelope:

| Status/code | Situation |
|---|---|
| `403 forbidden` | Mutation Origin or CSRF validation failed |
| `401 authentication_required` | Verified identity unavailable |
| `404 not_found` | An addressed private record is unavailable to this caller |
| `422 invalid_request` | Blank name, unknown/inactive choices, missing Bodyweight kind, incompatible kind or unsupported input |
| `503 database_unavailable` | Expected database connection/timeout failure |
| `500 internal_error` | Unexpected programming/storage failure |

## Catalog edits and historical meaning

Changing an existing exercise kind is outside #22. The owner approved D2 in the
Solution Architect follow-up on 2026-11-11: reject a kind change while any saved
live template references that exercise. Every live reference must first be
explicitly removed or replaced through a complete valid template update;
creating a new exercise is preferred. Never convert live targets or rewrite
captured session kinds or completed performance. A compatible change to an
unreferenced exercise still needs a separately authorized edit/admin workflow.
Atomic conversion of referenced templates would require a separate future
product/design approval. Assisted Bodyweight duration is not implicitly added
by the Bodyweight exception.

## Verification required

Use synthetic users A/B, disposable PostgreSQL and provider stubs. Verify
ownership both through search and direct IDs; caller-ID forgery cannot change
scope. Exercise the explicit None choice, repeated names, both Bodyweight
kinds, inactive/unknown choices and transaction rollback. Test provider success,
empty/truncated results, timeout/unavailable, malformed mapping, denied
persistence refusal and storage failure. Inspect returned fields,
safe telemetry, attribution/retention handling and OpenAPI together.

These are future acceptance checks, not results executed by this design task.
The [database design](../database/design.md#still-open) lists what is still open. The owner decision record now approves #21–#29, with actual licensing permission still needed for restricted real-provider data.

## Approved delivery boundaries

The [owner decision record](../architecture/api-delivery-decisions.md) approves
the local search, synthetic/on-demand provider adapter and minimal-selection
contracts above. Stored search uses normalized name then UUID, default 20/max 50
and cursor. Live preview is separately bounded to 20; additional provider details
and media are future on-demand requests with verified terms and safe telemetry.

For #22 use name 1–200 after trimming and reject unknown fields. The explicit
active None body-part row is required rather than omission/null. Return identity,
name, category/body-part IDs, effective kind and source_type=custom. No new schema
is expected. #21 and #22 can proceed independently, with one owner for shared
router/telemetry registration to avoid parallel conflicts.
## Request tracking, telemetry and useful comments

Reuse the implemented shared middleware and app/telemetry helpers. Add the three
canonical exercise routes to their explicit route allowlists and tracing path;
merely calling the existing helpers would otherwise classify these routes or
operations as other. Keep the one application OTLP-to-Alloy export path and
existing Grafana/Loki/Mimir/Tempo retention settings.

Each request receives the server-generated X-Request-ID and no-store response
headers, including validation and error responses. The safe error envelope
carries the same request ID. The structured completion log records canonical
route, method, status, duration, bounded failure category, request ID, and the
active trace/span IDs when available. A request ID is correlation metadata;
an auth session token is never a correlation field or authorization supplied
by the caller. Do not add a new session ID or correlation-ID store.

Extend existing HTTP request count and duration metrics, recording exactly
once per request. Keep labels to canonical route, bounded method, status and
failure category; IDs, query text and raw paths are never metric labels.
Add bounded operation names for exercise.search, exercise.create, exercise.select,
provider.search and provider.resolve to existing operation counters/duration helpers. Use fixed
provider result categories (not_requested, available, unavailable) to distinguish
a successful local fallback from a provider failure without naming raw errors.

Create an HTTP span and child operation spans for local search/creation and
the actual provider call when requested. Propagate the active trace context
into database workers through the existing execution boundary. Database spans
contain only fixed operation/table categories; use no SQL, parameters or row
values. Provider spans contain fixed provider name and safe outcome/deadline
category, excluding the name-search URL, headers, query, payload and exception
text. Trace a creation rollback/failure without exporting exception text.

Treat client validation and 401/403 responses as expected bounded outcomes.
Mark server/database/provider failures using existing safe error helpers.
A provider failure can be a failed child operation while the HTTP response is
200 with stored matches; do not count this as a failed database read. Exporter,
collector, logs or metrics failures never change HTTP status, authorization,
transaction commit/rollback or provider fallback and never cause business retries.

Extend synthetic tests to assert HTTP counters actually increase for both
routes, duration samples appear, request IDs correlate response/log/trace,
real database and stubbed provider spans have expected parents, and failure
paths emit safe categories. Inject distinctive synthetic names, queries,
caller IDs, cursor data, headers and API keys and assert they are absent from
logs, traces and metric dimensions. Test successful create/search, validation,
unauthorized/forbidden, database failure, provider timeout/fallback and failed
telemetry export. Use disposable PostgreSQL 17 and provider stubs. Report live
Grafana evidence separately from in-memory SDK assertions.

Add docstrings for the new service/adapter contracts and focused comments at
ownership filtering, explicit None selection, Bodyweight kind validation,
atomic subtype creation, search cursor ordering, provider timeout/fallback
and retention boundaries. Explain reasons or invariants rather than restating
each line. Keep example comments synthetic and credential-free.
