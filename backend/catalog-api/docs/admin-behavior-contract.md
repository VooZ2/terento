# Admin behavior

This document says what each Admin page must show and do. Routes are in the
[API](api.md), and the meaning of the numbers is in the
[statistics contract](../../../contracts/STATISTICS_CONTRACT.md). Exact sizes and
styles are in `static/admin/admin.css` and its tests.

A person who opens a failure must see within seconds what failed, on which model, when,
for which map, and what to do next. Technical details are available but closed.

## Rules for all pages

**Data**

- A page never guesses a model, a cause, a result or a missing report. It shows
  reported facts, reviewed facts and unknown values as different things.
- `0` is measured. `—` is unknown. A failed query shows `Unavailable` with Retry in its
  own card, and the rest of the page works. HTML routes never answer with raw JSON.
- Two views of the same population show the same number. The totals come from the whole
  history, not from the loaded page.
- A review action changes only the review. The original result, the counts and the
  permission stay.
- Every action needs a session and a CSRF token, writes an audit record, and can be
  repeated without a second effect.

**Design**

- All pages use one set of parts: number row, section card, table, state, disclosure and
  empty state. The model page has its own earlier layout.
- A number row has a short label, the value and at most one second line. Danger color
  marks only a failure count above zero.
- A card has a title of one or two words. Pages have no explanatory paragraphs, help
  icons or glossary.
- A state has an icon and text. Only a warning or a failure gets a filled pill. Color is
  never the only signal.
- Every data table can be sorted by its labelled columns, and `—` sorts last. On a phone
  a table becomes a list of records, and no field without another place is dropped.
- Icons are unchanged Lucide outline icons. Brand logos come from Font Awesome Free or
  Simple Icons. Colors, corners and focus rings come from the brand tokens.
- Pages have no horizontal overflow, work at 200 % zoom and with the keyboard, and have
  touch targets of 44 px on phones. Cards in one row have equal height.

**Filters and periods**

- A single choice is a group of buttons. Clear appears only when a filter differs from
  its default. A normal visit starts with the default filter; only a link or the current
  address selects another one.
- Dashboard, Web visits, Web installer and First run share one period, kept in a cookie.
  The page heading names it once. Maps has its own period, All time by default.
- While another period loads, Dashboard, Web installer and First run fade the last numbers
  and run a bar along the top of the page. Web visits shows its loading blocks.
- The source switch has All, App, App Store and Web. All is the default. The choice also
  changes the headline numbers.

**Freshness**

- A visible page checks for new data every two minutes and when the tab becomes visible.
  It shows one notice with Refresh when a displayed value changed. Observation times and
  the moving edge of a period do not count as changes.
- Refresh asks before it discards unsaved edits.

## Navigation

Dashboard, Web visits, Installations, Web installer, Devices, Maps, Providers. Tools has
Health, Model sources, Test data and First run. The user menu has Account, the time zone
and Sign out. A page opened from another page starts with a back link.

## Dashboard

The Dashboard answers: is something wrong, what happened, and what to look at next.

1. Numbers: Map downloads, Installs and App downloads. Each shows the successful count
   and the change against the previous period. The first two also show failures and the
   rate. App downloads shows its parts.
2. Needs attention, Activity and the App downloads chart.
3. The Map downloads chart and the Installs chart.

**Needs attention** covers all dates. It lists only rows with a count above zero or an
unavailable count, in this order: Open problems, Planned fixes, GitHub issues, Identity
review, Publication review, Missing reports, Failed updates, Support reports, System checks,
Providers. Each row opens a list with the same total. With no work it says "Nothing to
review."

**Activity** lists the newest results of the period from the app and the web installer.
Downloads that have not finished are not listed. A model appears only when its exact
identity is known. An update that stopped before writing appears as "Update not started"
with its reason.

**Charts** share one time axis. Bars are stacked and true to scale; a very small part
gets a minimum height. The current bucket has a dashed outline. A missing bucket is
empty, not zero. Every bar can be reached with the keyboard and shows all its values
without hover. Healthy series are pale, failures are strong, and updates are hatched.

## Installations

All-time evidence per model: Attempts, Successful, Failed, Success rate and Open
problems, then one row per model with Evidence and the last success and failure.

- Each operation belongs to one row, so the rows add up to the totals.
- Open problems uses the definition in the statistics contract, the same as Dashboard.
- Evidence, Open problems and Identity review are about app results. Web results have
  their own part of the counts.
- "Watch not reported" is one row for map installs without a device report.
- "Model not identified" lists reported names that only stopped before writing. It adds
  nothing to the totals.

## Identity review

The queue holds every result that still needs a model, newest first, grouped by the
reported name. Web installs without a model are in the same queue. Each result has the
reason, a link to the details, the suggested model and Confirm.

- The [identification rules](../README.md#model-identification) assign clear cases
  automatically. Those never enter the queue.
- **Reviewed codes are hard facts.** An assignment that contradicts an approved Garmin
  part number or USB code is refused (`identity_code_conflict`). Only a review of the code
  itself can change that.
- Any other contradiction needs a manual assignment with a written reason.
- If the remaining candidates have the same name and the same reviewed code, the result
  is marked "variant unknown" and leaves the queue.
- An assignment covers one result, or one operation when it is chosen. There is no action
  for a whole group.
- "Conflicts" lists assigned results that the current catalog contradicts.
- A web install can be unassigned from the model page. The scheduler never changes a
  result that a person decided.

## Installation and update details

Both kinds of report have the same order:

1. Map, model, date, provider, result and app version
2. What happened, in one sentence from the stored facts, and the next action
3. Safety facts, for example whether writing started and whether the old map stayed
4. GitHub issue: prepare, copy, link or unlink
5. Review: plan the fix, resolve with a reason, or reopen
6. Technical details, closed
7. Device identity

A failure that Terento can fix has one review state:

| State | Meaning |
| --- | --- |
| Open | Waits for a decision |
| Planned · X.Y.Z | The fix is planned for that app version, with a note that says what it fixes |
| In progress | Followed in its linked GitHub issue |
| Resolved | Closed as Fixed, Not a Terento issue or Other |

- An operation with several results is Open while one failed result waits for a decision,
  then Planned, then In progress.
- A failure from the device side and a result that never started have no review state.
- Only an active failure can be planned. A linked issue keeps the plan. Resolve and the
  closing of the issue clear it, and the audit keeps the version.
- Planned fixes lists the planned work with its version and note. Results of one operation
  can have different plans: every plan is shown, the form is empty, and saving sets one
  plan for all of them.
- Older records keep the reason they were closed with. A stored `UNDER_REVIEW` reads In
  progress with a linked issue, otherwise Open.
- "Not started" means that nothing was written. It is not a failure and has its own
  filter. It always names the cause.
- When the specific reason was not received, the page says so. It does not guess.
- For a failed cleanup the page shows both the cleanup and the original failure. For
  failed contours it shows the contours and keeps the main map successful.
- Prepare GitHub issue opens a filled form on GitHub. A person reviews and sends it.
  Nothing is posted automatically.
- Linking an issue moves the task to GitHub issues. Closing the issue on GitHub resolves
  the report.

**Update reports** (from Maps) lists the reports of map updates. These counts are reports
and can differ from the update totals on Maps.

## Devices

Three facts are always separate:

- **Maps**: the stored catalog value Yes, No or Unknown.
- **Install policy**: Approved, Blocked or Pending, from the Maps value and `active`.
- **Evidence**: what happened on real devices.

The list shows model, variant, install policy, evidence and last success. It opens with
Maps: Yes. "Covered" is the share of models with Maps = Yes that have a verified
install.

The model page shows installs and updates by source, the full history of both, the
catalog facts and Administration. **Public compatibility** has Approve and publish, or
Remove. A model needs at least one successful app or web install. Publishing never
changes a permission.

The state of a catalog row is `Current retail`, `Retired from retail` (still active),
`Historical` (a reviewed row) or `Inactive` (withdrawn).

## Model sources

The list shows which Garmin code belongs to which model, and whether the link is
reviewed: Needs review, Approved, Rejected or No source. The operator agent reviews links
with a written reason. A person can change any decision. A review does not reassign old
installations. A link cannot be approved while a real report with that code contradicts
the model.

## Maps

Order: filters; Downloads, Installs and Updates; the two charts; Countries with the world
map; Providers and Top maps; Events, closed.

- Provider, map, region and dates change all numbers. Event type, outcome and page change
  only Events.
- Providers shows one stream at a time: Installs, Updates or Downloads, each with its own
  last date.
- Countries adds up to Installs. Installs without one country have their own rows.
  Russia is hatched, because maps for it are not offered.
- Top maps ranks installs of known catalog packages. Contours that belong to a map do not
  rank.
- Events lists app reports only.

## Providers

The list shows state, health, packages, issues and last sync. An issue count shows the
affected packages and the broken sources.

The provider page has these actions:

| Action | What it does |
| --- | --- |
| Check provider health | Samples the website, the catalog and the downloads |
| Refresh catalog | Collects the catalog |
| Recheck | Validates failed files again, for one package or for all |
| Disable or enable downloads | Blocks one map with an internal reason. A catalog refresh does not undo it |
| Pause or activate | Changes the state of the provider |
| Turn previews on or off | Controls its layers on the Map styles page |
| Retire | Removes the provider from the catalogs and keeps its history |

- Check provider health is the only primary button.
- A check never says that a whole download or an installation was verified.
- A failed optional contour file does not make the main map unavailable.
- `429` from the provider stops all actions until its waiting time ends.
- The next health check is every 1, 6 or 24 hours. History keeps 30 days, and always the
  latest check.

A provider has a problem when it is active and its health is Degraded or Failed, its
collection failed or is late, or it has broken packages. Dashboard, Providers and Health
use this definition.

## Web installer

This page shows only web installer records, by the
[web installer contract](../../../contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md):

1. Visits, Maps installed, Maps updated, Failed after write start, and the median writing
   and checking time
2. Problems by step
3. Watches and systems
4. Server jobs
5. Recent results, closed
6. The number of test records

Problems, server requests and recent results show the installer version of the record, and
so does a web result in the Installation history of a model page.

Download CSV exports the records of the period.

## Web visits

Three tabs with separate sources: Website (Umami), Google Search and App Store. They are
never mixed with each other or with installs. Google Search and App Store have their own
period, 30 days by default.

- **Website:** visitors, visits, views, bounce rate, duration, download clicks, Mac
  conversion, key events, countries, referrers, entry pages, events, Map styles use, page
  errors and Web Vitals.
- **Google Search:** clicks, impressions, CTR and position from final days, the trend,
  top queries and top pages.
- **App Store:** impressions, page views, first downloads, repeated downloads, updates
  and conversion, the trend and sources.

A change is green when it is better and red when it is worse. For bounce rate, errors
and position, lower is better. When a source fails, its last result stays with a mark
and its time.

## First run

This page shows how far app sessions get before the first installation, by the
[first-run contract](../../../contracts/APP_FUNNEL_CONTRACT.md): Opened app, Watch
connected, Install allowed, Never connected and Not allowed, sessions over time, and one
table per step. One session can be in several rows, so rows do not add up to a number of
failures. App versions compares the same steps per version.

## Support reports

A list of open or handled reports and one page per report with the problem, the
description and links to the reports of the same operation. Actions: Mark handled,
Reopen, link an issue. A support report is never a statistic. Reports from local builds
are only in Test data.

## Health

Failed, Degraded, No data and Healthy checks, then Issues with a reason, the next step and
the time, then all checks by group: Service, Releases, Catalogs, Weekly results.
All provider catalogs are one check. The time is when the check really happened.

## Operator agent

The agent reads the same pages as text and can resolve, reopen its own decisions and
review code links ([API](api.md#operator-agent)). Admin marks its decisions with "Claude
agent". All other actions need a signed-in person.

## Changing Admin

- Test a change from the received report through storage and queries to the page and its
  actions, not only the page.
- Cover failures before and after writing, partly finished operations, resolved and
  reopened reports, unknown identity, late reports, local test data, pages and time zones.
- Use fixtures. Do not create real issues or production records.
- After deployment, open the changed page and compare its numbers. A green deployment
  does not prove that the page works.
