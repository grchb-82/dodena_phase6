# DODENA phase6

DODENA phase6 brings the learning activity of children in a phase6 family into Home Assistant. It connects through the phase6 web service with the parent account.

## Install

1. Copy the `custom_components/dodena_phase6` directory into your Home Assistant configuration directory under `custom_components`.
2. Restart Home Assistant and add **DODENA phase6** under **Settings → Devices & services → Add integration**.
3. Enter the credentials for the phase6 parent account in Home Assistant. The account must be able to view the children's reports. Home Assistant stores the credentials in its config entry.

Home Assistant Core 2026.1.3 or later is required. The integration uses the same phase6 web service as the browser and depends on its sign-in flow and endpoints.

For an update from 0.1.3, copy the changed files over the existing integration files before restarting Home Assistant.

## Branding

Starting with Home Assistant 2026.3, the integration overview uses the circular DODENA phase6 icon. Device detail pages use the wider DODENA wordmark, with a variant for dark mode. Home Assistant loads these files from the integration's local `brand/` directory.

## Learning data

Each confirmed child has a device in Home Assistant. Its collection sensors provide cards due, cards still open, today's and tomorrow's recommendations, cards reviewed, practice time and the date last practiced. The forecast sensor lists the recommended and overdue cards for each forecast date in its attributes.

The integration checks phase6 once an hour. A report that the account cannot view leaves the relevant report values unknown.

## Daily practice limits

In **Configure**, select a vocabulary collection and enter its maximum cards per day. Today's, tomorrow's and forecast recommendations use the lower of this maximum and the number returned by phase6. A zero limit sets recommendations to zero. Clear the field to use the phase6 recommendations. The due and open counters report the actual card counts.

## Daily learning progress

Each collection reports today's completion percentage. The target is the smaller of the due card count and the configured daily limit. Collections without a limit use the due card count. The percentage counts regularly reviewed cards up to the target. A zero target leaves the percentage unknown.

The sensor's `days` attribute includes the date, target, regularly reviewed cards and percentage for each available activity date. Historical percentages use the collection's current limit.

## Weekly learning progress

Each child's **Share learned last week** sensor summarizes the preceding Monday through Sunday in Home Assistant's local time zone. Its percentage divides credited reviews by the sum of the child's daily collection targets. Reviews beyond an individual collection's daily target contribute up to that target. Missing activity for the child or an empty weekly target leaves the percentage unknown.

Use this weekly sensor for the Monday Family Link automation. The `week_start` attribute distinguishes the weekly sensor from daily collection sensors.

## Local learning data interface

Other Home Assistant integrations can import `async_get_learning_snapshot` from
`custom_components.dodena_phase6.learning_api` and call it on the HA event loop
with `hass` and the explicitly selected phase6 config entry ID. It returns a
read-only, detached JSON-compatible snapshot (schema version `1`), or `None` if
the entry is not loaded, the last refresh failed, or the data is older than two
hours or from another local day. Reading does not make an additional request to
phase6, and no credentials, cookies or session tokens are included.

The snapshot contains `entry_id`, `date`, `observed_at` (time the refresh began),
`week_start`, `week_end` and `learners`. Each learner has a stable `learner_id`,
`name`, a `previous_week` summary and a list of `collections`. Collections are
identified by `collection_id` and `owner_id`, contain current recommendations and
`daily_limit`, and provide dated `activity` and `forecast` rows. Each activity row
includes `due_cards`, `open_cards`, `regular_cards`, `test_cards`, `new_cards`,
`learning_seconds`, `target_cards`, `credited_cards` and `percent`. A missing
activity date means no evidence was received, not zero activity. The previous
week has `coverage_complete` and `percent`; a missing target leaves the
percentage null. Historical targets use the current collection limit.

Consumers should map profile and collection IDs explicitly and reconcile daily
cumulative activity by date and collection, rather than adding repeated reads.
The interface neither adjusts screen time nor decides whether vocabulary study
matches a particular school examination. It is not a public HTTP endpoint.
