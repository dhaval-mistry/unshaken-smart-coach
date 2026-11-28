# Exercise API design

**Status: owner-approved #21 search/preview and #22 custom creation; not implemented.** This is the canonical
contract for issues [#21](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/21)
and [#22](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/22).
Use the [shared HTTP/access rules](foundation.md#private-access-and-error-boundary)
and [database model](../database/design.md). The approved scope is stored search, live read-only previews and custom creation. Provider persistence is outside this approval.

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
Use case-insensitive substring matching ordered by normalized name then UUID for stored matches. Return next_cursor plus separate stored_truncated and live_truncated flags. Bind the cursor to the normalized search and ordering. Do not imply results are exhaustive.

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
fixed safe categories, not raw exception messages. Live items use source=live_provider and only provider, provider_id and name from the bounded validated provider response. Keep category_id, body_part_id and measurement_kind absent until a future approved mapping. These previews cannot be selected into a template or persisted. Expose only reviewed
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

### Future provider selection outside approved #21 scope

Record the selected provider/version, official terms URL/date, permitted
fields and uses, attribution, media handling, retention/cache duration,
deletion obligations and whether historical snapshots may retain names or
measurements. Permission to display a result is not permission to save its
raw payload, media, or workout snapshots permanently.

If persistence is allowed, the selection operation resolves/revalidates the
backend selection reference, maps it to allowed fields and writes
`exercises` plus `provider_exercises` atomically. Never trust a client-supplied
URL/payload/category as already verified. Use the existing unique
(provider_name, provider_exercise_id) identity and return the existing row on
a valid repeated selection, without duplication or unauthorized overwrite.
Do not hold a database transaction/connection open while waiting for the vendor.
Retention expiry must not erase retained workout performance or silently break
template/history links; any conflict between provider deletion obligations and
approved historical retention requires owner/legal-term resolution before storage.

If terms prohibit retention, do not write restricted fields. Whether a selected
live result can be used without persistence is an unresolved product behavior,
not a reason to invent transient exercise rows or a new cache table. Block that
selection path with a documented safe outcome until D7 is resolved; stored
search can remain independently implementable.

Use the existing provider tables only where the approved fields fit. A need for
a retention/audit field discovered from verified terms requires a separately
reviewed schema change; #21 does not silently expand #30's migration.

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
The [owner decision table](workouts.md#owner-decisions-and-approval-checklist)
records approved D2 and remaining later-work decisions. This approval resolves search bounds and custom creation only; provider persistence and #23–#29 decisions remain separate.

## Approved delivery boundaries

ExerciseDB through RapidAPI at exercisedb.p.rapidapi.com is the owner's selected
provider. Configuration presence does not establish retention rights. The
[published API terms](https://exercisedb.notion.site/ExerciseDB-API-Terms-of-Use-226983b728ca8090bf7be79564e4b356),
reviewed 2026-11-28, prohibit persistent metadata and media and limit operational
caching to one hour. Confirm any different terms attached to the actual
subscription before retaining provider data. The downloadable ExerciseDB.io
product license must not be substituted for this API's terms.

The approved first #21 delivery is stored search plus explicitly requested live
read-only previews, with provider selection/persistence blocked. This releases
search without storing provider content in templates, snapshots or logs.
Preview responses use no-store and omit media in the first scope. Do not enable
the proposed provider selection POST until permitted retention and snapshot
rights are recorded. A user-created exercise must be independently authored;
copying provider content to a custom row is not a retention workaround.

Stored search uses case-insensitive substring matching, sorted by
normalized name then stable UUID. Use a cursor and limit default 20, maximum 50.
Return a separately bounded live preview list (maximum 20), an explicit provider
status, and independent truncation flags. Fetch live name search only when
live=true, with no automatic retry or bulk import and the budgets above.
Do not claim live results are a complete vendor catalog. Provider categories
and measurement kinds are unresolved for live previews and must not be guessed.
Future selection must require an explicit reviewed equipment/category/body-part
mapping; unknown mappings stay unselectable.

Implement #22 independently using the create request and safe errors above.
Bound trimmed names to 1–200 characters, matching the existing schema; reject
unknown input fields. body_part_id identifies the explicit active None row
when appropriate, rather than omission or null. Return only identity, name,
category/body-part IDs, effective kind and source_type=custom. Use existing
session authorization and exact-origin/CSRF rules. No new migration is expected
for #22. Search and create may use separate modules/branches against the same
existing schema and shared identity boundary.
## Request tracking, telemetry and useful comments

Reuse the implemented shared middleware and app/telemetry helpers. Add the two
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
Add bounded operation names for exercise.search, exercise.create and
provider.search to existing operation counters/duration helpers. Use fixed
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