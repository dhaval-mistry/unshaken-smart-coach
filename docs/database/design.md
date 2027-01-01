# Database design

A template is a plan you copy. A workout is what you did.
See [how templates and workouts work](../design/workout-and-templates.md) and
[how the exercise library works](../design/exercise-library.md).

```mermaid
erDiagram
    users ||--o{ workout_templates : owns
    users ||--o{ workout_sessions : does
    users ||--o{ user_identities : "signs in with"
    users ||--o{ body_entries : "one row per day"
    exercise_categories ||--o{ exercises : groups
    body_parts ||--o{ exercises : groups
    exercises ||--o| custom_exercises : "made by a user"
    exercises ||--o| provider_exercises : "from a shared set"
    exercises ||--o{ exercise_equipment : needs
    equipment ||--o{ exercise_equipment : "used by"
    workout_templates ||--|{ template_exercises : has
    template_exercises ||--|{ template_sets : has
    exercises ||--o{ template_exercises : "used in"
    workout_templates |o--o{ workout_sessions : "copied into"
    workout_sessions ||--o{ session_exercises : has
    session_exercises ||--|{ session_sets : has
    exercises |o--o{ session_exercises : "used in"
```

## Who checks what

| The app checks | The database checks |
|---|---|
| It is yours | Links point to real rows |
| The plan is complete | Required values are present |
| Results fit the exercise (reps, time, distance) | Numbers are in range |
| Completed work can't be changed | One active workout per person |

Saves by the same person take turns. Different people never wait for each other.

## Rules the owner approved

- Weight is optional. Zero is a real value; empty means not entered.
- The type decides what you log. Duration needs seconds. Every other type needs reps.
- Old types and body parts are hidden with `is_active`, never deleted.
- Every template exercise needs at least one set. Rest is 120 seconds unless changed.
- Deleting a template hides it (`archived_at`). Past workouts keep their link.
- Completed workouts have no edit or delete feature yet.
- Custom exercises are private to their creator. Shared templates can't use them.
- Every shared exercise lists the equipment it needs, as the free set names it.
- Body numbers are kept one row per day. Saving a day again replaces it, and deleting a day is final.
- Nothing is put under "Other" without the owner's approval.

## Still open

Each needs an owner decision first: fixing a logged set, editing custom
exercises, sample template administration, and account deletion.

## Tables

Sign-in tables are described in [authentication](../architecture/authentication.md).

### users

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | UUID | Primary key. |
| display_name | VARCHAR(150) | Required; trimmed and nonblank. |
| contact_email | VARCHAR(320) | Nullable; not a unique login key. |
| preferred_weight_unit | VARCHAR(2) | Required; kg or lb. No database default; caller supplies explicitly. |
| status | VARCHAR(20) | Required; active or disabled. |
| created_at | TIMESTAMPTZ | Required; set when created. |
| updated_at | TIMESTAMPTZ | Required; updated by the app on every change. |
| length_unit | VARCHAR(2) | Required; in or cm. Starts as in. |
| height_cm | NUMERIC(5,2) | Nullable; above 0, up to 300. |
| target_weight_kg | NUMERIC(7,3) | Nullable; above 0, up to 1000. |
| deletion_requested_at | TIMESTAMPTZ | Nullable; when the person asked to delete their account. Only on a disabled account. |

### user_identities

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | UUID | Primary key. |
| user_id | UUID | Required FK users. |
| provider | VARCHAR(20) | Required. Migration `0004` supports Google and Apple identities and preserves existing Microsoft rows. The initial FastAPI release accepts only Google. |
| issuer | TEXT | Required; validated OIDC issuer. |
| subject | TEXT | Required; validated subject within issuer. |
| email_at_login | VARCHAR(320) | Nullable; the proven email from the last sign-in. |
| email_verified | BOOLEAN | Nullable if provider does not supply it. |
| last_login_at | TIMESTAMPTZ | Nullable. |
| created_at | TIMESTAMPTZ | Required; set when created. |

### body_entries

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| user_id | UUID | Required FK users; primary key together with the day. |
| measured_on | DATE | Required; one row per person per day. |
| weight_kg | NUMERIC(7,3) | Nullable; above 0, up to 1000. |
| body_fat_percent | NUMERIC(5,2) | Nullable; above 0, up to 100. |
| muscle_percent | NUMERIC(5,2) | Nullable; above 0, up to 100. |
| neck_cm | NUMERIC(5,2) | Nullable; above 0, up to 300. |
| chest_cm | NUMERIC(5,2) | Nullable; above 0, up to 300. |
| bicep_cm | NUMERIC(5,2) | Nullable; above 0, up to 300. |
| forearm_cm | NUMERIC(5,2) | Nullable; above 0, up to 300. |
| waist_cm | NUMERIC(5,2) | Nullable; above 0, up to 300. |
| hips_cm | NUMERIC(5,2) | Nullable; above 0, up to 300. |
| thigh_cm | NUMERIC(5,2) | Nullable; above 0, up to 300. |
| calf_cm | NUMERIC(5,2) | Nullable; above 0, up to 300. |
| created_at | TIMESTAMPTZ | Required; set when created. |
| updated_at | TIMESTAMPTZ | Required; updated by the app on every change. |

A row needs at least one number. Everything is in kg and cm; the app shows each person's own units.

### exercise_categories

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | SMALLINT | Stable seed identifier. |
| name | VARCHAR(50) | Required; unique. |
| sort_order | SMALLINT | Required; unique within this table. |
| measurement_kind | VARCHAR(20) | Required; reps, duration, or duration_distance. Kind for exercises in this category. |
| is_active | BOOLEAN | Required; default true. |

### body_parts

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | SMALLINT | Stable seed identifier. |
| name | VARCHAR(50) | Required; unique. |
| sort_order | SMALLINT | Required; unique within this table. |
| is_active | BOOLEAN | Required; default true. |

### exercises

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | UUID | Primary key. |
| name | VARCHAR(200) | Required; trimmed, nonblank; duplicates allowed. |
| category_id | SMALLINT | Required FK exercise_categories. |
| body_part_id | SMALLINT | Required FK body_parts. |
| measurement_kind | VARCHAR(20) | Required; reps, duration or duration_distance. Follows the category for new exercises. Older ones, and any a template uses, keep their own kind. |
| source_type | VARCHAR(20) | Required; provider or custom. |
| description | TEXT | Nullable. |
| is_active | BOOLEAN | Required; default true. |
| created_at | TIMESTAMPTZ | Required; set when created. |
| updated_at | TIMESTAMPTZ | Required; updated by the app on every change. |

### provider_exercises

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| exercise_id | UUID | Primary key and required FK exercises; matching provider subtype. |
| provider_name | VARCHAR(50) | Required; the vendor, such as open-exercises. |
| provider_exercise_id | TEXT | Required; stable provider identifier. |
| provider_body_part | TEXT | Nullable; original provider label, separate from equipment. |
| provider_equipment | TEXT | Nullable; not used. See exercise_equipment. |
| instructions | JSONB | Nullable; ordered array of steps. |
| target_muscles | JSONB | Nullable; array of primary muscle labels. |
| secondary_muscles | JSONB | Nullable; separate array of secondary muscle labels. |
| media_references | JSONB | Nullable; array with one object: the small and moving picture files. |
| raw_payload | JSONB | Nullable; other names, tips, and labels for the AI coach. |
| last_synced_at | TIMESTAMPTZ | Required; last import. |
| provider_updated_at | TIMESTAMPTZ | Nullable; only when supplied by provider. |

### equipment

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | SMALLINT | Primary key. |
| name | VARCHAR(50) | Required; unique, such as Barbell or Leg Press Machine. The import adds new ones. |

### exercise_equipment

One row for each thing an exercise needs. No rows means nothing is needed, or it is a custom exercise.

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| exercise_id | UUID | Primary key with equipment_id; required FK exercises. |
| equipment_id | SMALLINT | Primary key with exercise_id; required FK equipment. |

### custom_exercises

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| exercise_id | UUID | Primary key and required FK exercises; matching custom subtype. |
| created_by_user_id | UUID | Required FK users; private creator ownership. |

### workout_templates

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | UUID | Primary key. |
| owner_user_id | UUID | Nullable FK users; required for personal, NULL for sample. |
| template_type | VARCHAR(20) | Required; sample or personal. |
| name | VARCHAR(150) | Required; trimmed and nonblank. |
| notes | TEXT | Nullable. |
| version | INTEGER | Required; default 1; positive. Increment on relevant approved edits. |
| position | INTEGER | Required; default 0. The owner's own order, from 1. Basic templates stay at 0. |
| archived_at | TIMESTAMPTZ | Nullable; set when the owner deletes the template, which hides it. |
| created_at | TIMESTAMPTZ | Required; set when created. |
| updated_at | TIMESTAMPTZ | Required; updated by the app on every change. |

### template_exercises

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | UUID | Primary key. |
| template_id | UUID | Required FK workout_templates. |
| exercise_id | UUID | Required FK exercises. |
| position | INTEGER | Required; positive; unique per template. |
| notes | TEXT | Nullable. |

### template_sets

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | UUID | Primary key. |
| template_exercise_id | UUID | Required FK template_exercises. |
| set_number | INTEGER | Required; positive; unique per template exercise. |
| target_reps | INTEGER | Nullable while editing; positive when supplied; reps kind only. |
| target_duration_seconds | INTEGER | Nullable while editing; positive whole seconds when supplied; duration/duration_distance kinds. |
| target_distance_meters | NUMERIC(12,3) | Nullable while editing; positive meters when supplied; duration_distance kind only. |
| suggested_weight | NUMERIC(10,3) | Nullable; nonnegative; allowed for every kind. |
| weight_unit | VARCHAR(2) | Nullable; kg/lb iff suggested_weight is supplied. |
| rest_seconds | INTEGER | Required; default 120; nonnegative. |

### workout_sessions

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | UUID | Primary key. |
| user_id | UUID | Required FK users. |
| source_template_id | UUID | Nullable FK workout_templates. The one link to the template; NULL for a workout started without one. |
| source_template_version | INTEGER | Nullable; positive. The template version that was copied. |
| name_snapshot | VARCHAR(150) | Required; the workout name copied at start. |
| status | VARCHAR(20) | Required; in_progress, completed, or cancelled (saved partly done). |
| started_at | TIMESTAMPTZ | Required; server event timestamp. |
| finished_at | TIMESTAMPTZ | Required for completed/cancelled; NULL while in_progress; >= started_at. |
| notes | TEXT | Nullable. |
| template_update_status | VARCHAR(20) | Required; default not_applicable. Then declined, applied, or conflict (workout saved, template not updated). |
| created_at | TIMESTAMPTZ | Required; set when created. |
| updated_at | TIMESTAMPTZ | Required; updated by the app on every change. |

### session_exercises

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | UUID | Primary key. |
| session_id | UUID | Required FK workout_sessions. |
| exercise_id | UUID | Nullable FK exercises. Used to find "last time". |
| exercise_source_type_snapshot | VARCHAR(20) | Required; provider or custom. |
| name_snapshot | VARCHAR(200) | Required; exercise name at start, so a rename does not change history. |
| category_snapshot | VARCHAR(50) | Required; category name at start. |
| body_part_snapshot | VARCHAR(50) | Required; body part name at start. |
| measurement_kind_snapshot | VARCHAR(20) | Required; decides which results a set needs. |
| position | INTEGER | Required; positive; unique per session. |
| notes | TEXT | Nullable. |

### session_sets

| Column | PostgreSQL type | Rules and meaning |
|---|---|---|
| id | UUID | Primary key. |
| session_exercise_id | UUID | Required FK session_exercises. |
| set_number | INTEGER | Required; positive; unique per session exercise. |
| target_reps_snapshot | INTEGER | Nullable; planned reps; positive. |
| target_duration_seconds_snapshot | INTEGER | Nullable; planned seconds; positive. |
| target_distance_meters_snapshot | NUMERIC(12,3) | Nullable; planned meters; positive. |
| suggested_weight_snapshot | NUMERIC(10,3) | Nullable; planned weight; zero or more. |
| suggested_weight_unit_snapshot | VARCHAR(2) | Nullable; kg/lb only with a planned weight. |
| actual_reps | INTEGER | Nullable until completion; positive when supplied; required for completed reps kind only. |
| actual_duration_seconds | INTEGER | Nullable until completion; positive whole seconds; required for completed duration/duration_distance kinds. |
| actual_distance_meters | NUMERIC(12,3) | Nullable until completion; positive meters; required for completed duration_distance kind only. |
| actual_weight | NUMERIC(10,3) | Nullable; nonnegative; optional for every category. |
| weight_unit | VARCHAR(2) | Nullable; kg/lb iff actual_weight is supplied. |
| status | VARCHAR(20) | Required; pending, completed, skipped (not used), or cancelled (not done when saved partly done). |
| completed_at | TIMESTAMPTZ | Required when completed. |
| rest_seconds | INTEGER | Required; default 120; nonnegative. |
| rest_started_at | TIMESTAMPTZ | Required when completed; same as completed_at. |
| rest_ended_at | TIMESTAMPTZ | Nullable; not before rest_started_at. |
| created_at | TIMESTAMPTZ | Required; set when created. |
| updated_at | TIMESTAMPTZ | Required; updated by the app on every change. |
