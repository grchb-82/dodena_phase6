# DODENA phase6

DODENA phase6 brings the learning activity of children in a phase6 family into Home Assistant. It connects through the phase6 web service with the parent account.

## Install

1. Copy the `custom_components/dodena_phase6` directory into your Home Assistant configuration directory under `custom_components`.
2. Restart Home Assistant and add **DODENA phase6** under **Settings → Devices & services → Add integration**.
3. Enter the credentials for the phase6 parent account in Home Assistant. The account must be able to view the children's reports. Home Assistant stores the credentials in its config entry.

Home Assistant Core 2026.1.3 or later is required. The integration uses the same phase6 web service as the browser and depends on its sign-in flow and endpoints.

## Learning data

Each confirmed child has a device in Home Assistant. Its collection sensors provide cards due, cards still open, today's and tomorrow's recommendations, cards reviewed, practice time and the date last practiced. The forecast sensor lists the recommended and overdue cards for each forecast date in its attributes.

The integration checks phase6 once an hour. A report that the account cannot view leaves the relevant report values unknown.

## Weekly screen-time allocation

The calculation uses the last completed Monday–Sunday week in Home Assistant's local time zone. Each child earns one point per day with at least one regular review, test exercise or new card across all collections. The weekly learning sensors also report total practice time and regular, test and new card counts.

Each child's screen-time share is their points divided by the combined family points. The shares add to 100.0% when a distribution is available. If a family report is incomplete or there are no practice days, the allocation remains unknown.

Set a shared weekly minute budget in **Configure** to get whole-minute allocations that add up to the exact budget. An empty field provides percentage shares. Equal rounding remainders are assigned in a stable order. Use the resulting minute sensors as inputs to a phone-management automation.
