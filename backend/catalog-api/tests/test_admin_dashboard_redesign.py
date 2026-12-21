"""Dashboard redesign: period tiles, fixed Needs attention rows, First run and resilience."""

from __future__ import annotations

import re
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

from api_test_fixtures import FakeProviderDatabase
from datetime import datetime, timedelta, timezone

from terento_catalog.admin import (
    ADMIN_STYLES, _map_statistics_summary, _sparkline, _overview_period_script, _provider_problem_state,
    _chart_axis_labels, _funnel_display, _nice_tick_step, _overview_downloads_chart, _overview_trend_chart,
    first_run_page, map_statistics_page, overview_page,
)
from terento_catalog.http_api import CatalogService, make_handler


COOKIE = "terento_admin_session=session; terento_admin_csrf=csrf"
REVIEW = {
    "available": True, "installationIssues": 2, "githubIssuesInProgress": 1,
    "identityPending": 3, "readyToPublish": 0, "missingDiagnostics": 57,
}


def _funnel(**counts):
    return {
        "sessionCount": counts.get("sessions", 0),
        "neverConnectedSessionCount": counts.get("never_connected", 0),
        "stages": [
            {"stage": "DEVICE_CONNECT", "outcomes": [
                {"outcome": "CONNECTED", "sessionCount": counts.get("connected", 0)},
                {"outcome": "TIMEOUT_NO_USB", "sessionCount": counts.get("no_usb", 0)},
                {"outcome": "NOT_MTP_MODE", "sessionCount": counts.get("not_mtp", 0)},
                {"outcome": "BUSY", "sessionCount": counts.get("busy", 0)},
            ]},
            {"stage": "AUTHORIZATION", "outcomes": [
                {"outcome": "APPROVED", "sessionCount": counts.get("approved", 0)},
                {"outcome": "PENDING", "sessionCount": counts.get("pending", 0)},
                {"outcome": "UPDATE_REQUIRED", "sessionCount": counts.get("auth_update", 0)},
            ]},
            {"stage": "CATALOG", "outcomes": [
                {"outcome": "REMOTE", "sessionCount": counts.get("remote", 0)},
                {"outcome": "BUNDLED_FALLBACK", "sessionCount": counts.get("bundled", 0)},
                {"outcome": "UPDATE_REQUIRED", "sessionCount": counts.get("catalog_update", 0)},
            ]},
            {"stage": "INSTALL_BLOCKED", "outcomes": [
                {"outcome": "AUTHORIZATION", "sessionCount": counts.get("blocked_authorization", 0)},
                {"outcome": "DEVICE_STORAGE", "sessionCount": counts.get("device_storage", 0)},
                {"outcome": "LOCAL_CAPABILITY", "sessionCount": counts.get("local_capability", 0)},
            ]},
            {"stage": "RECONNECT_WAIT", "outcomes": [
                {"outcome": "SHOWN", "sessionCount": counts.get("reconnect_shown", 0)},
                {"outcome": "RESUMED", "sessionCount": counts.get("reconnect_resumed", 0)},
                {"outcome": "TIMED_OUT", "sessionCount": counts.get("reconnect_timed_out", 0)},
            ]},
        ],
        "modelsNeedingReview": counts.get("models", []),
        **({"journey": {"sessionCount": counts.get("sessions", 0),
                        "connectedSessionCount": counts.get("connected", 0),
                        "approvedSessionCount": counts["journey_approved"]}}
           if "journey_approved" in counts else {}),
        **({"neverConnected": counts["never"]} if "never" in counts else {}),
        **({"previous": counts["previous"]} if "previous" in counts else {}),
        **({"trend": counts["trend"], "bucket": counts.get("bucket", "hour")} if "trend" in counts else {}),
        **({"versions": counts["versions"]} if "versions" in counts else {}),
        **({"measurements": counts["measurements"]} if "measurements" in counts else {}),
    }


class DashboardPresentationTests(unittest.TestCase):
    def render(self, review=REVIEW, **overview):
        payload = {
            "period": "7d",
            "data": {
                "hasData": True, "completedInstallCount": 12, "failedInstallCount": 2,
                "installSuccessRate": 85.7, "completedMapUpdateCount": 4, "failedMapUpdateCount": 1,
                "mapUpdateCount": 5, "completedDownloadCount": 30, "failedDownloadCount": 3,
                "downloadSuccessRate": 90.9,
                "downloadPurposes": {
                    "install": {"succeeded": 20, "failed": 2},
                    "update": {"succeeded": 6, "failed": 0},
                    "unknown": {"succeeded": 4, "failed": 1},
                },
                "allTimeSuccessCount": 900, "allTimeFailedCount": 40, "allTimeInstallSuccessRate": 95.7,
                "allTimeMapUpdateSuccessCount": 80, "allTimeMapUpdateFailedCount": 2,
                "allTimeCompletedDownloadCount": 2000, "allTimeFailedDownloadCount": 50,
                "allTimeDownloadSuccessRate": 97.6,
                "recentActivity": [], "trend": [{
                    "bucket": "2026-10-01T00:00:00Z", "success_count": 10, "custom_count": 2,
                    "failed_count": 2, "map_update_success_count": 4, "map_update_failed_count": 1,
                    "download_success_count": 30, "download_failed_count": 3,
                }], "bucket": "day",
            },
            "compatibility": {}, "providers": [], "system": {},
            "funnel": _funnel(sessions=5, connected=4, never_connected=1, no_usb=1, approved=3, pending=1,
                              remote=4, catalog_update=1, device_storage=1,
                              models=[{"baseModel": "fenix 8", "outcome": "PENDING", "sessionCount": 1}]),
        }
        payload.update(overview)
        return overview_page(payload, {"username": "operator", "admin_review_summary": review}, "csrf").decode()

    def test_all_time_dashboard_passes_the_map_start_to_app_downloads(self):
        months = ["2026-08-01T00:00:00Z", "2026-09-01T00:00:00Z"]
        page = self.render(
            period="all",
            all={"bucket": "month", "trend": [{"bucket": month, "success_count": 1} for month in months]},
            downloads={"hasData": True, "dmgTotal": 3, "zipTotal": 1, "bucket": "month",
                       "trend": [{"bucket": months[1], "dmg_count": 3, "zip_count": 1}]},
        )
        card = page[page.index("id='overview-downloads'"):]
        self.assertIn(">Aug 2026</text>", card[:card.index("</svg>")])

    def test_card_headers_carry_period_totals_and_the_legend_names_series(self):
        body = self.render()
        self.assertNotIn("Dashboard summary", body)
        self.assertNotIn("overview-tiles", body)
        installs = body.split("id='overview-trend-title'", 1)[1].split("</section>", 1)[0]
        head = installs.split("</header>", 1)[0]
        # The period lives in the picker; cards repeat no period chip.
        self.assertNotIn("data-scope='period'", head)
        # Owner 2026-11-03: the period totals live once, in the headline
        # tiles (successful, rate, failed in the danger tone); the chart card
        # header holds only its title.
        self.assertNotIn("data-stat=", head)
        strip = body.split("class='admin-card overview-kpi-strip'", 1)[1].split("</section>", 1)[0]
        installs_cell = next(cell for cell in strip.split("<div class='overview-kpi-cell'>") if "<span>Installs</span>" in cell)
        installs_tile = installs_cell.split("data-source-panel='app'", 1)[1].split("data-source-panel='appstore'", 1)[0]
        for fragment in ("<span>Installs</span>", "<strong data-stat='installSuccessRate'>85.7%</strong>",
                         "data-stat='completedInstallCount'>12</strong>",
                         "<span class='overview-kpi-sub is-danger'><strong data-stat='failedInstallCount'>2</strong> failed"):
            self.assertIn(fragment, installs_tile)
        self.assertNotIn("admin-icon", head)
        # One All/App/App Store/Web icon switch beside the period picker swaps
        # both chart cards; All is shown first (owner decisions 2026-10-11 and
        # 2026-10-30).
        self.assertNotIn("data-source-switch", head)
        form = body.split("id='overview-period-form'", 1)[1].split("</form>", 1)[0]
        self.assertEqual(form.count("data-source-switch="), 4)
        self.assertIn("<button type='button' data-source-switch='appstore' aria-pressed='false' aria-label='App Store'>"
                      "<svg class='admin-icon admin-icon-source-appstore'", form)
        self.assertIn("<button type='button' class='active' data-source-switch='all' aria-pressed='true' aria-label='All'>"
                      "<svg class='admin-icon admin-icon-source-all'", form)
        self.assertIn("<button type='button' data-source-switch='app' aria-pressed='false' aria-label='App'>", form)
        # The header totals cover installs only, so the legend names the
        # series and counts the custom .img split and both update series.
        legend = installs.split("<ul class='overview-chart-legend", 1)[1].split("</ul>", 1)[0]
        for name in ("Install successful", "Custom .img install", "Install failed", "Update successful", "Update failed"):
            self.assertIn(f"<span>{name}</span></li>", legend)
        downloads = body.split("id='overview-download-trend-title'", 1)[1].split("</section>", 1)[0]
        for card in (installs, downloads):
            # Header totals, the chart and a count-free legend; nothing else.
            legend = card.split("<ul class='overview-chart-legend", 1)[1].split("</ul>", 1)[0]
            self.assertNotIn("<strong>", legend)
            self.assertNotIn("class='overview-all-time'", card)
            self.assertNotIn("Downloads by purpose", card)
            # After the App chart only the hidden App Store and Web panels follow.
            rest = card.split("</ul>", 1)[1].replace("</div>", "").strip()
            self.assertTrue(rest.startswith("<div data-source-panel='appstore' hidden>"), rest[:80])

    def test_sparkline_scales_to_its_own_peak_and_skips_single_points(self):
        self.assertEqual(_sparkline([]), "")
        self.assertEqual(_sparkline([5]), "")
        line = _sparkline([0, 10, 5])
        # x spans 0..100; the peak touches y=2, zero sits on y=28.
        self.assertIn("points='0.0,28.0 50.0,2.0 100.0,15.0'", line)
        self.assertIn("aria-hidden='true'", line)

    def test_needs_attention_lists_only_nonzero_rows_and_a_total(self):
        body = self.render(supportReports={"openCount": 2}, mapsUnknown={"modelCount": 4})
        attention = body.split("id='overview-attention-title'", 1)[1].split("</section>", 1)[0]
        labels = ["Open problems", "GitHub issues", "Identity review", "Missing reports", "Support reports"]
        self.assertEqual(attention.count("class='overview-attention-row'"), len(labels))
        positions = [attention.index(f"<span class='overview-attention-label'>{label}</span>") for label in labels]
        self.assertEqual(positions, sorted(positions))
        # A measured zero (Publication review) renders no row; Maps unknown and
        # Provider problems are not Needs attention rows, and System checks
        # appears only with failed or degraded Health checks (none here).
        for label in ("Publication review", "Maps unknown", "Provider problems", "System checks"):
            self.assertNotIn(f">{label}<", attention)
        self.assertNotIn("data-state='zero'", attention)
        self.assertIn("aria-label='Missing reports: 57'", attention)
        self.assertIn("href='/admin/review/missing-reports'", attention)
        self.assertIn("href='/admin/review/identity'", attention)
        import re
        rows = [int(value) for value in re.findall(r"aria-label='[A-Za-z ]+: (\d+)'><svg", attention)]
        self.assertEqual(len(rows), len(labels))
        self.assertIn("aria-label='Support reports: 2'", attention)
        self.assertIn("href='/admin/support-reports'", attention)
        head = attention.split("</header>", 1)[0]
        # The header total is exactly the sum of the rendered category rows.
        # The total is the Needs attention headline tile (owner 2026-11-03).
        self.assertNotIn("attentionTotal", head)
        self.assertIn(f"data-stat='attentionTotal'>{sum(rows)}</strong>", body)

    def test_needs_attention_with_nothing_open_says_so_in_the_middle(self):
        # Owner 2026-10-10: cards in a Dashboard row share one height, so an
        # empty Needs attention keeps its row height and centres its state.
        zero_review = {"available": True, "installationIssues": 0, "githubIssuesInProgress": 0,
                       "identityPending": 0, "readyToPublish": 0, "missingDiagnostics": 0}
        body = self.render(review=zero_review, supportReports={"openCount": 0})
        attention = body.split("id='overview-attention-title'", 1)[1].split("</section>", 1)[0]
        self.assertNotIn("overview-attention-row", attention)
        self.assertIn("data-stat='attentionTotal'>0</strong>", body)
        self.assertTrue(attention.endswith(
            "</header><p class='admin-empty overview-empty-state' data-state='empty'><span>Nothing to review.</span></p>"))
        self.assertIn("overview-panel overview-attention-panel overview-attention-empty", body)
        self.assertIn(".overview-attention-empty>.overview-empty-state{flex:1;display:flex;align-items:center;"
                      "justify-content:center;", ADMIN_STYLES)
        self.assertNotIn(".overview-attention-empty{align-self:start}", ADMIN_STYLES)

    def test_dashboard_rows_pair_cards_of_similar_height(self):
        # Owner 2026-11-03: Needs attention beside First run, then the charts,
        # then Activity beside App downloads; cards in a row stretch to one height.
        body = self.render(funnel=_funnel(**self.FIRST_RUN), downloads={
            "hasData": True, "dmgTotal": 3, "zipTotal": 1, "bucket": "day", "trend": [
                {"bucket": "2026-10-01T00:00:00Z", "observed_at": "2026-10-01T00:00:00Z",
                 "state": "observed_increase", "dmg_count": 1, "zip_count": 0}]})
        grid = body.split("<div class='overview-composition-grid overview-review-grid'>", 1)[1].split("</main>", 1)[0]
        order = [grid.index(f"id='{card}-title'") for card in
                 ("overview-attention", "overview-funnel", "overview-download-trend", "overview-trend",
                  "overview-activity", "overview-downloads")]
        self.assertEqual(order, sorted(order))
        self.assertIn(".overview-composition-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));"
                      "align-items:stretch;", ADMIN_STYLES)

    def test_period_totals_are_not_repeated_outside_the_tiles(self):
        # Owner 2026-11-03: totals appear once, in the tiles. The App downloads
        # legend only names .dmg and .zip; Maps chart cards carry the title only.
        body = self.render(downloads={
            "hasData": True, "dmgTotal": 3, "zipTotal": 1, "bucket": "day", "trend": [
                {"bucket": "2026-10-01T00:00:00Z", "observed_at": "2026-10-01T00:00:00Z",
                 "state": "observed_increase", "dmg_count": 5, "zip_count": 2}]})
        card = body.split("id='overview-downloads-title'", 1)[1].split("</section>", 1)[0]
        legend = card.split("<ul class='overview-chart-legend", 1)[1].split("</ul>", 1)[0]
        self.assertIn("<span>.dmg</span></li>", legend)
        self.assertNotIn("<strong>", legend)
        self.assertNotIn("overview-card-totals", body)
        tile = next(cell for cell in body.split("<div class='overview-kpi-cell'>") if "<span>App downloads</span>" in cell)
        self.assertIn("<span class='overview-kpi-aside'></span>", tile)
        self.assertIn("<span class='overview-kpi-sub'>.dmg 5 · .zip 2</span>", tile)
        row = {"provider_id": "p", "event_type": "INSTALL_SUCCEEDED", "outcome": "SUCCEEDED", "operation_count": 3}
        maps = map_statistics_page({"rows": [row], "summary": _map_statistics_summary([row])},
                                   [{"id": "p", "name": "Provider"}], {"username": "operator"}, "csrf").decode()
        self.assertIn("data-stat='completedInstalls'>3</strong>", maps)
        trends = maps.split("class='overview-primary-grid map-statistics-trends'", 1)[1].split("</section>\n", 1)[0]
        self.assertNotIn("data-stat=", trends)

    def test_headline_tiles_follow_their_number_and_say_when_unavailable(self):
        body = self.render(data={
            "hasData": True, "completedInstallCount": 0, "failedInstallCount": 2, "installSuccessRate": 0.0,
            "completedDownloadCount": 4, "failedDownloadCount": 0, "downloadSuccessRate": 100.0,
            "recentActivity": [], "bucket": "day", "trend": [
                {"bucket": "2026-10-01T00:00:00Z", "success_count": 0, "failed_count": 2,
                 "download_success_count": 4, "download_failed_count": 0},
                {"bucket": "2026-10-02T00:00:00Z", "success_count": 0, "failed_count": 0,
                 "download_success_count": 1, "download_failed_count": 9}],
        }, funnel={"available": False})
        strip = body.split("class='admin-card overview-kpi-strip'", 1)[1].split("</section>", 1)[0]
        cell = lambda label: next(c for c in strip.split("<div class='overview-kpi-cell'>") if f"<span>{label}</span>" in c)
        # 0 successful of 2 still shows its 0% rate.
        self.assertIn("<strong data-stat='installSuccessRate'>0%</strong>", cell("Installs"))
        # The sparkline follows the successful number, not failures (4 then 1).
        downloads = cell("Map downloads").split("data-source-panel='app'", 1)[1].split("data-source-panel=", 1)[0]
        self.assertIn(_sparkline([4, 1]), downloads)
        self.assertIn("<strong class='overview-kpi-value'>—</strong><span class='overview-kpi-sub'>Unavailable</span>",
                      cell("First run"))
        self.assertIn('@media(max-width:900px){.overview-kpi-head{flex-direction:column;gap:2px}', ADMIN_STYLES)

    FIRST_RUN = dict(
        sessions=5, connected=4, never_connected=1, no_usb=1, approved=3, pending=1, remote=4,
        catalog_update=1, device_storage=1, journey_approved=3, reconnect_shown=2, reconnect_resumed=1,
        models=[{"baseModel": "fenix 8", "outcome": "PENDING", "sessionCount": 1,
                 "catalogStatus": "NOT_IN_CATALOG"}],
        never={"sessionCount": 1, "withoutConnectionSignalCount": 0,
               "outcomes": [{"outcome": "TIMEOUT_NO_USB", "sessionCount": 1}]},
        previous={"sessionCount": 3, "connectedSessionCount": 4, "approvedSessionCount": 3},
    )

    def test_dashboard_first_run_shows_totals_and_what_was_lost(self):
        # Owner 2026-10-10 (second pass): the card says whether First run is
        # worth opening: journey totals in the header, one Needs attention
        # style row per loss with its most common reason, each linking to its
        # card on First run, and the previous period in one muted line.
        body = self.render(funnel=_funnel(**self.FIRST_RUN))
        card = body.split("id='overview-funnel-title'", 1)[1].split("</section>", 1)[0]
        head = card.split("</header>", 1)[0]
        self.assertIn("<a class='admin-card-action section-link' href='/admin/first-run?period=7d'>View all", head)
        # The journey totals moved to the First run headline tile (owner 2026-11-03).
        strip = body.split("class='admin-card overview-kpi-strip'", 1)[1].split("</section>", 1)[0]
        for fragment in ("<span>First run</span>", "60% allowed", ">5</strong>", "4 connected"):
            self.assertIn(fragment, strip)
        self.assertIn("<a href='/admin/first-run?period=7d#first-run-not-connected' "
                      "aria-label='Never connected: 1. Mostly: No watch plugged in (1)'>", card)
        self.assertIn("<span class='overview-attention-label'>Never connected"
                      "<small class='funnel-hint'>Mostly: No watch plugged in (1)</small></span><strong>1</strong>", card)
        self.assertIn("<span class='overview-attention-label'>Connected but not allowed"
                      "<small class='funnel-hint'>Mostly: Pending (1)</small></span><strong>1</strong>", card)
        self.assertIn("href='/admin/first-run?period=7d#first-run-models'", card)
        self.assertIn("<span class='overview-attention-label'>Waiting models"
                      "<small class='funnel-hint'>fenix 8</small></span><strong>1</strong>", card)
        self.assertIn("<p class='admin-card-note muted-value'>Previous 7 days: 3 opened · 4 connected · 3 allowed</p>", card)
        for detail in ("Sessions over time", "Connection problems", "admin-metric", "<table"):
            self.assertNotIn(detail, card)
        self.assertIn('<a href="/admin/first-run">First run</a>', body)

    def test_dashboard_first_run_names_at_most_three_waiting_models(self):
        models = [{"baseModel": f"model {index}", "outcome": "PENDING", "sessionCount": index}
                  for index in range(1, 6)]
        body = self.render(funnel=_funnel(**{**self.FIRST_RUN, "models": models}))
        card = body.split("id='overview-funnel-title'", 1)[1].split("</section>", 1)[0]
        self.assertIn("Waiting models<small class='funnel-hint'>model 5, model 4, model 3 +2 more</small></span>"
                      "<strong>5</strong>", card)

    def test_dashboard_first_run_without_losses_says_so(self):
        body = self.render(funnel=_funnel(sessions=3, connected=3, never_connected=0, approved=3,
                                          journey_approved=3, remote=3))
        card = body.split("id='overview-funnel-title'", 1)[1].split("</section>", 1)[0]
        self.assertIn("Every session connected and was allowed to install.", card)
        self.assertNotIn("overview-attention-row", card)
        self.assertNotIn("Previous", card)  # no previous window reported

    def test_first_run_page_has_the_period_picker_and_active_nav(self):
        body = first_run_page(_funnel(**self.FIRST_RUN), {"username": "operator"}, "csrf", period="nope").decode()
        self.assertIn("<h1>First run</h1>", body)
        self.assertIn("id='overview-period-form' method='get' action='/admin/first-run'", body)
        self.assertIn("<option value='24h' selected>", body)  # unknown period falls back to 24 h
        self.assertIn('<a class=\'active\' href="/admin/first-run">First run</a>', body)
        self.assertIn("getAttribute('action') || '/admin'", body)
        self.assertIn("data-admin-revisions=", body)
        unavailable = first_run_page({"available": False}, {"username": "operator"}, "csrf", period="7d").decode()
        self.assertIn("id='overview-funnel'", unavailable)
        self.assertIn("Could not load this section.", unavailable)
        self.assertIn("href='/admin/first-run?period=7d'>Retry", unavailable)
        empty = first_run_page(_funnel(), {"username": "operator"}, "csrf", period="7d").decode()
        self.assertIn("No first-run sessions in this period.", empty)
        self.assertNotIn("admin-metric-row", empty)

    def test_first_run_page_follows_the_admin_page_structure(self):
        # Owner 2026-10-10: the page reads like the other Admin pages: journey
        # tiles, Sessions over time, then the cards (Admin tables) in journey
        # order in one two-column grid; card titles are the only headings.
        body = first_run_page(_funnel(**self.FIRST_RUN), {"username": "operator"}, "csrf", period="7d").decode()
        main = body.split("<main", 1)[1].split("</main>", 1)[0]
        tiles = main.split("<div class='admin-metric-row' role='group' aria-label='First run journey'>", 1)[1].split(
            "<div class='web-installer-grid'>", 1)[0]
        self.assertEqual(tiles.count("class='admin-metric'"), 5)
        for label in ("Opened app", "Watch connected", "Install allowed", "Never connected", "Not allowed"):
            self.assertIn(f"<span class='admin-metric-label'>{label}</span>", tiles)
        self.assertIn("80% of opened · <span class='funnel-delta'", tiles)
        self.assertIn("75% of connected · <span class='funnel-delta'", tiles)
        self.assertIn("<span aria-hidden='true'>▲</span> +2 vs previous 7 days</span>", tiles)
        self.assertIn("<span aria-hidden='true'>=</span> Same as previous 7 days</span>", tiles)
        self.assertIn("data-tone='danger'", tiles)  # measured losses above zero
        cards = ["Why not connected", "Connection problems", "Permission check", "Waiting models",
                 "Map list", "Install blocked", "Reconnect wait"]
        card_positions = [main.index(f"-title'>{title}</h2>") for title in cards]
        self.assertEqual(card_positions, sorted(card_positions))
        self.assertNotIn("web-installer-part", main)
        for heading in ("Connecting the watch", "Install permission", ">Maps<"):
            self.assertNotIn(heading, main)
        grid = main.split("<div class='web-installer-grid'>", 1)[1]
        self.assertEqual(main.count("<div class='web-installer-grid'>"), 1)
        self.assertEqual(grid.count("<section class='admin-card"), 7)
        # Number columns share one width so side-by-side cards line up.
        self.assertIn(".first-run-table{table-layout:fixed}.first-run-table th.column-number{width:112px}", ADMIN_STYLES)
        self.assertNotIn("<h3>", main)

        def card(card_id):
            return main.split(f"id='{card_id}'", 1)[1].split("</section>", 1)[0]

        def row(label, count, share, of="of sessions"):
            return (f"<tr><td>{label}</td><td class='column-number'>{count}</td>"
                    f"<td class='column-number'>{share}<span class='sr-only'> {of}</span></td></tr>")
        self.assertIn(row("No watch plugged in", 1, "100%", of="of never-connected sessions"),
                      card("first-run-not-connected"))
        self.assertIn("<th scope='col'>Result</th><th scope='col' class='column-number'>Sessions</th>"
                      "<th scope='col' class='column-number'>Share</th>", card("first-run-connection"))
        self.assertIn(row("No watch plugged in", 1, "20%"), card("first-run-connection"))
        permission = card("first-run-permission")
        self.assertIn(row("Approved", 3, "60%") + row("Pending", 1, "20%"), permission)
        # Owner 2026-10-10: Admin uses no explanatory text (no notes, no hints).
        for gone in ("admin-card-note", "funnel-hint", "Model not in the catalog", "Every session, including"):
            self.assertNotIn(gone, main)
        self.assertIn("<tr><td><a href='/admin/devices?search=fenix+8'>fenix 8</a></td><td>Pending</td>"
                      "<td>Not in catalog</td><td class='column-number'>1</td></tr>", card("first-run-models"))
        self.assertIn(row("Loaded", 4, "80%"), card("first-run-catalog"))
        self.assertIn(row("Watch storage full", 1, "20%"), card("first-run-blocked"))
        reconnect = card("first-run-reconnect")
        self.assertIn(row("Asked to reconnect", 2, "40%") + row("Continued after reconnect", 1, "20%"), reconnect)
        for hidden in ("Not in file-transfer mode", "Watch in use by another app", "Built-in copy",
                       "Not allowed for this watch", "Watch not identified", "Update required<"):
            self.assertNotIn(hidden, main)  # zero outcomes are not listed

    def test_first_run_sessions_over_time_uses_the_dashboard_chart(self):
        # Owner 2026-10-10: the same chart, styling and size as the Dashboard
        # Downloads and Installs cards.
        trend = [
            {"bucket": "2026-10-10T08:00:00+00:00", "sessionCount": 2, "connectedSessionCount": 1},
            {"bucket": "2026-10-10T09:00:00+00:00", "sessionCount": 0, "connectedSessionCount": 0},
            {"bucket": "2026-10-10T10:00:00+00:00", "sessionCount": 4, "connectedSessionCount": 4},
        ]
        page = first_run_page(_funnel(sessions=6, connected=5, never_connected=1, trend=trend),
                              {"username": "operator"}, "csrf", period="24h").decode()
        card = page.split("id='first-run-trend'", 1)[1].split("</section>", 1)[0]
        self.assertIn(">Sessions over time</h2>", card)
        self.assertIn("<section class='admin-card overview-panel overview-chart-panel'", page)
        self.assertIn("class='overview-chart-wrap'", card)
        self.assertIn("role='img' tabindex='0'", card)
        self.assertIn("aria-label='08:00 · Total: 2 · Connected: 1 · Never connected: 1 · UTC'", card)
        self.assertIn("aria-label='10:00 · Total: 4 · Connected: 4 · Never connected: 0 · UTC'", card)
        self.assertIn("<li><i class='overview-chart-success' aria-hidden='true'></i><span>Connected</span></li>"
                      "<li><i class='overview-chart-failed' aria-hidden='true'></i><span>Never connected</span></li>",
                      card)
        self.assertNotIn("funnel-trend", page)
        self.assertNotIn("funnel-trend", ADMIN_STYLES)
        # Owner 2026-10-11: the full-width card draws a wide variant on wide
        # screens so the chart fills the card; half-width Dashboard cards don't.
        self.assertIn("<svg class='overview-trend-chart overview-trend-wide' viewBox='0 0 1200 260'", card)
        self.assertNotIn("overview-trend-wide", self.render())
        self.assertIn(".overview-chart-wrap>.overview-trend-wide{display:block;max-width:none;height:auto;"
                      "aspect-ratio:1200/260}", ADMIN_STYLES)

    def test_one_card_kpi_rows_fit_two_rows_on_phones(self):
        # Owner 2026-10-07: at <=760 px a one-card KPI row uses three columns
        # for five or three tiles and two for four or two; labels and values
        # share subgrid rows so numbers keep one baseline; long values wrap.
        self.assertIn("@media(max-width:760px){\n  :is(.installation-kpis,.admin-kpi-panel)>.admin-metric-row{", ADMIN_STYLES)
        row = ":is(.installation-kpis,.admin-kpi-panel)>.admin-metric-row"
        for declaration in (
            row + "{grid-template-columns:repeat(3,minmax(min-content,1fr));row-gap:0}",
            row + ":has(>:nth-child(2):last-child,>:nth-child(4):last-child){grid-template-columns:repeat(2,minmax(min-content,1fr))}",
            row + ">.admin-metric{display:grid;grid-row:span 3;grid-template-rows:subgrid;",
            row + " .admin-metric-label{align-self:start}",
            row + " .admin-metric-value{flex-wrap:wrap;",
        ):
            self.assertIn(declaration, ADMIN_STYLES)
        # The provider detail card no longer has its own 2 + 2 + 1 phone layout.
        self.assertNotIn(".provider-kpis>.admin-metric-row>:last-child:nth-child(odd){grid-column:1/-1}", ADMIN_STYLES)
        self.assertNotIn(".provider-kpis>.admin-metric-row{grid-template-columns:repeat(2,minmax(0,1fr))}", ADMIN_STYLES)
        # Quick-filter groups wrap on phones instead of scrolling sideways.
        self.assertIn(".quick-filter-group{min-width:0;max-width:100%;display:flex;flex-wrap:wrap;overflow-x:visible;flex-basis:100%}", ADMIN_STYLES)
        self.assertNotIn("flex-wrap:nowrap;overflow-x:auto;overscroll-behavior-x:contain", ADMIN_STYLES)

    def test_never_connected_is_the_session_count_not_the_sum_of_problems(self):
        # Owner 2026-10-07: 12 sessions, 8 connected; problem rows overlap and
        # their sum (19) exceeded the sessions. The loss is the API's distinct
        # never-connected count.
        page = first_run_page(_funnel(sessions=12, connected=8, never_connected=4, no_usb=9, not_mtp=6, busy=4),
                              {"username": "operator"}, "csrf", period="24h").decode()
        self.assertIn("<span class='admin-metric-label'>Never connected</span>"
                      "<strong class='admin-metric-value'>4</strong>", page)
        self.assertNotIn(">19<", page)
        connection = page.split("id='first-run-connection'", 1)[1].split("</section>", 1)[0]
        self.assertLess(connection.index("No watch plugged in"), connection.index("Not in file-transfer mode"))
        self.assertIn("Watch in use by another app", connection)
        # Older payload: no never-connected breakdown, so that card says so.
        self.assertIn("Every session connected a watch.",
                      page.split("id='first-run-not-connected'", 1)[1].split("</section>", 1)[0])
        for card_id in ("first-run-catalog", "first-run-blocked", "first-run-reconnect"):
            self.assertIn("Nothing in this period.", page.split(f"id='{card_id}'", 1)[1].split("</section>", 1)[0])
        all_connected = first_run_page(_funnel(sessions=3, connected=3, never_connected=0, remote=3,
                                               blocked_authorization=1, local_capability=2),
                                       {"username": "operator"}, "csrf", period="24h").decode()
        self.assertIn("<td>Watch not identified</td>", all_connected)
        self.assertIn("<td>Not allowed for this watch</td>", all_connected)
        # The never-connected breakdown counts only those sessions, including
        # ones that closed before any connection signal.
        explained = first_run_page(_funnel(sessions=6, connected=2, never_connected=4, no_usb=5, never={
            "sessionCount": 4, "withoutConnectionSignalCount": 1,
            "outcomes": [{"outcome": "TIMEOUT_NO_USB", "sessionCount": 2}, {"outcome": "BUSY", "sessionCount": 1}],
        }), {"username": "operator"}, "csrf", period="24h").decode()
        group = explained.split("id='first-run-not-connected'", 1)[1].split("</section>", 1)[0]
        self.assertLess(group.index("No watch plugged in"), group.index("Closed before any watch signal"))
        self.assertIn("<td class='column-number'>25%<span class='sr-only'> of never-connected sessions</span></td>", group)

    def test_first_run_page_splits_the_journey_by_app_version(self):
        def version(label, sessions, connected, approved, never, silent=0, **outcomes):
            return {"version": label, "sessionCount": sessions, "connectedSessionCount": connected,
                    "approvedSessionCount": approved, "neverConnected": {
                        "sessionCount": never, "withoutConnectionSignalCount": silent,
                        "outcomes": [{"outcome": key, "sessionCount": value} for key, value in outcomes.items()]}}
        page = first_run_page(_funnel(sessions=1265, connected=1039, never_connected=226, versions=[
            version("1.3.1", 45, 26, 24, 19, silent=3, NOT_MTP_MODE=11, TIMEOUT_NO_USB=5),
            version("1.3.0", 1220, 1013, 900, 207, NOT_MTP_MODE=100, BUSY=7),
        ]), {"username": "operator"}, "csrf", period="7d").decode()
        main = page.split("<main", 1)[1].split("</main>", 1)[0]
        grid = main.split("<div class='web-installer-grid'>", 1)[1]
        self.assertEqual(grid.count("<section class='admin-card"), 8)
        self.assertLess(main.index("-title'>Reconnect wait</h2>"), main.index("-title'>App versions</h2>"))
        card = main.split("id='first-run-versions'", 1)[1].split("</section>", 1)[0]
        # One column per version in the order of the read model (newest first).
        self.assertIn("<th scope='col'>Result</th><th scope='col' class='column-number'>1.3.1</th>"
                      "<th scope='col' class='column-number'>1.3.0</th>", card)

        def cell(value, share="", of=""):
            text = f"{value:,}<span class='funnel-version-share'>"
            if share:
                text += f" {share}<span class='sr-only'> {of}</span>"
            return f"<td class='column-number' data-sort-value='{value}'>{text}</span></td>"

        rows = [
            "<tr><td>Opened app</td>" + cell(45) + cell(1220) + "</tr>",
            "<tr><td>Watch connected</td>" + cell(26, "58%", "of opened") + cell(1013, "83%", "of opened") + "</tr>",
            "<tr><td>Install allowed</td>" + cell(24, "92%", "of connected") + cell(900, "89%", "of connected") + "</tr>",
            "<tr><td>Never connected</td>" + cell(19, "42%", "of opened") + cell(207, "17%", "of opened") + "</tr>",
            # Reasons of each version's never-connected sessions, most sessions first.
            "<tr><td>Not in file-transfer mode</td>" + cell(11, "58%", "of never-connected sessions")
            + cell(100, "48%", "of never-connected sessions") + "</tr>",
            "<tr><td>Watch in use by another app</td>" + cell(0, "0%", "of never-connected sessions")
            + cell(7, "3%", "of never-connected sessions") + "</tr>",
            "<tr><td>No watch plugged in</td>" + cell(5, "26%", "of never-connected sessions")
            + cell(0, "0%", "of never-connected sessions") + "</tr>",
            "<tr><td>Closed before any watch signal</td>" + cell(3, "16%", "of never-connected sessions")
            + cell(0, "0%", "of never-connected sessions") + "</tr>",
        ]
        self.assertIn("<tbody>" + "".join(rows) + "</tbody>", card)
        for gone in ("admin-card-note", "funnel-hint"):
            self.assertNotIn(gone, card)
        # The split is part of what the page shows, so it is in its freshness revision.
        self.assertEqual([item["version"] for item in _funnel_display(_funnel(sessions=1, versions=[
            version("1.3.1", 1, 1, 1, 0)]))["versions"]], ["1.3.1"])
        # A read model without the split shows the page without the card.
        self.assertNotIn("first-run-versions", first_run_page(
            _funnel(**self.FIRST_RUN), {"username": "operator"}, "csrf", period="7d").decode())

    def test_first_run_page_shows_only_the_reported_measurement_fields(self):
        def measured(field, reported, values, **extra):
            return {"field": field, "outcomeSessionCount": 9, "reportedSessionCount": reported, **extra,
                    "values": [{"value": value, "sessionCount": count} for value, count in values]}
        page = first_run_page(_funnel(**self.FIRST_RUN, busy=4, not_mtp=3, measurements=[
            measured("conflictingApps", 4, [("garmin_express_service", 3), ("garmin_express", 2)], emptySessionCount=1),
            measured("holderKind", 0, []),
            measured("usbProductId", 3, [(3, 2), (0x51B8, 1), ("x", 5), (70000, 5), (True, 5)]),
            measured("usbInterfaceClass", 3, [("mass_storage_08", 2), ("still_image_06", 1)]),
            measured("catalogFailureReason", 0, []),
            measured("somethingElse", 5, [("a", 5)]),
        ]), {"username": "operator"}, "csrf", period="7d").decode()
        main = page.split("<main", 1)[1].split("</main>", 1)[0]
        grid = main.split("<div class='web-installer-grid'>", 1)[1]
        # The seven outcome cards plus one card per field that a session reported.
        self.assertEqual(grid.count("<section class='admin-card"), 10)
        titles = ["Connection problems", "Apps running", "USB product", "USB interface", "Permission check"]
        positions = [main.index(f"-title'>{title}</h2>") for title in titles]
        self.assertEqual(positions, sorted(positions))  # right after the card of their outcome
        for gone in ("Watch holder", "Built-in reason", "first-run-holder", "first-run-fallback", "somethingElse",
                     "admin-card-note", "funnel-hint"):
            self.assertNotIn(gone, main)

        def card(card_id):
            return main.split(f"id='{card_id}'", 1)[1].split("</section>", 1)[0]

        def row(label, count, share):
            return (f"<tr><td>{label}</td><td class='column-number'>{count}</td><td class='column-number'>{share}"
                    "<span class='sr-only'> of reporting sessions</span></td></tr>")
        self.assertIn("<th scope='col'>Result</th><th scope='col' class='column-number'>Sessions</th>"
                      "<th scope='col' class='column-number'>Share</th>", card("first-run-apps"))
        # Shares are of the sessions that reported the field; a session can run two apps.
        self.assertIn("<tbody>" + row("Garmin Express service", 3, "75%") + row("Garmin Express", 2, "50%")
                      + row("None running", 1, "25%") + "</tbody>", card("first-run-apps"))
        # Only a 16-bit product code is shown, with Garmin's vendor code.
        self.assertIn("<tbody>" + row("091e:0003", 2, "67%") + row("091e:51b8", 1, "33%") + "</tbody>",
                      card("first-run-usb-product"))
        self.assertIn("<tbody>" + row("Mass storage", 2, "67%") + row("Still image", 1, "33%") + "</tbody>",
                      card("first-run-usb-interface"))
        # The cards are part of what the page shows, so they are in its freshness revision.
        display = _funnel_display(_funnel(sessions=1, measurements=[measured("holderKind", 1, [("none", 1)])]))
        self.assertEqual(display["measurements"], [{"field": "holderKind", "reported": 1, "rows": [("No holder found", 1)]}])
        # A read model without the fields, or with none reported, shows the page as before.
        for older in (_funnel(**self.FIRST_RUN), _funnel(**self.FIRST_RUN, measurements=[measured("holderKind", 0, [])])):
            body = first_run_page(older, {"username": "operator"}, "csrf", period="7d").decode()
            self.assertEqual(body.split("<div class='web-installer-grid'>", 1)[1].count("<section class='admin-card"), 7)

    def test_unavailable_map_snapshot_keeps_the_page_and_marks_sections(self):
        body = self.render(data={"available": False})
        self.assertIn("<h1>Dashboard</h1>", body)
        self.assertGreaterEqual(body.count("admin-card-unavailable"), 2)
        # Unavailable charts show no header totals rather than zeros.
        self.assertNotIn("data-stat='completedInstallCount'", body)
        self.assertNotIn("No map activity in this period.", body)

    def test_provider_problem_definition_is_shared_and_excludes_deliberate_states(self):
        self.assertFalse(_provider_problem_state({"status": "RETIRED", "health": "DOWN"})["problem"])
        self.assertFalse(_provider_problem_state({"status": "PAUSED", "health": "DOWN"})["problem"])
        degraded = _provider_problem_state({"status": "ACTIVE", "health": "DEGRADED", "affectedPackageCount": 0,
                                            "lastCollectionStatus": "SUCCEEDED",
                                            "lastCollectionSuccess": "2099-01-01T00:00:00Z", "latestRelease": "x"})
        self.assertTrue(degraded["problem"])
        packages = _provider_problem_state({"status": "ACTIVE", "health": "HEALTHY", "affectedPackageCount": 3,
                                            "lastCollectionStatus": "SUCCEEDED",
                                            "lastCollectionSuccess": "2099-01-01T00:00:00Z", "latestRelease": "x"})
        self.assertEqual(packages["reasons"], ["3 package problems"])
        unknown = _provider_problem_state({"status": "ACTIVE", "health": "HEALTHY", "affectedPackageCount": None,
                                           "lastCollectionStatus": "SUCCEEDED",
                                           "lastCollectionSuccess": "2099-01-01T00:00:00Z", "latestRelease": "x"})
        self.assertFalse(unknown["packagesKnown"])
        self.assertFalse(unknown["problem"])


class ChartQaTests(unittest.TestCase):
    """Owner QA 2026-11-03: round axes, a dashed bucket in progress and App
    downloads drawn like the map charts."""

    def test_axis_steps_are_round(self):
        self.assertEqual([_nice_tick_step(value) * 4 for value in (4, 9, 76, 147)], [4, 12, 80, 160])

    def test_bucket_in_progress_is_dashed_and_named(self):
        now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        trend = [{"bucket": (now - timedelta(hours=1)).isoformat(), "success_count": 2},
                 {"bucket": now.isoformat(), "success_count": 1}]
        chart = _overview_trend_chart(trend, "hour")
        self.assertEqual(chart.count("overview-chart-group is-partial"), 2)  # the last bar, desktop and mobile
        self.assertIn("(in progress) · Total: 1", chart)
        # One dashed outline per bar; segments keep full tone and no separators.
        self.assertEqual(chart.count("class='overview-chart-partial-outline'"), 2)
        self.assertNotIn("fill-opacity", ADMIN_STYLES.split(".overview-chart-partial-outline", 1)[1].split("}", 1)[0])
        # Hourly App downloads use the same grid: a missing hour is an empty slot.
        hourly = _overview_downloads_chart({"hasData": True, "bucket": "hour", "trend": [
            {"bucket": f"2026-09-11T{hour}:00:00Z", "dmg_count": 1, "zip_count": 0} for hour in (10, 12)]})
        slot = (720 - 42 - 12) / 3
        self.assertIn(f"<rect class='overview-chart-download-dmg' data-stack-index='0' data-stack-total='1' "
                      f"x='{42 + 2.5 * slot - min(slot * 0.72, 86) / 2:.1f}'", hourly)
        self.assertNotIn("(in progress) · Total: 2", chart)
        spark = _sparkline([2, 1], partial_last=True)
        self.assertIn("<polyline points='0.0,2.0'/><polyline class='is-partial' points='0.0,2.0 100.0,15.0'/>", spark)
        self.assertNotIn("is-partial", _sparkline([2, 1]))
        self.assertIn(".overview-kpi-spark polyline.is-partial{stroke-dasharray:3 2}", ADMIN_STYLES)

    def test_app_downloads_share_the_bucket_grid_and_pale_palette(self):
        import xml.etree.ElementTree as ET

        # Weekly buckets with one week missing: three bars on four even slots,
        # placed by bucket start even when the last observation is recent.
        trend = [{"bucket": f"2026-10-{day:02d}T00:00:00Z", "observed_at": f"2026-10-{day + 6:02d}T23:00:00Z",
                  "dmg_count": 3, "zip_count": 1, "release_markers": [{"label": f"rc.{day}"}]}
                 for day in (5, 12, 26)]
        trend[-1]["observed_at"] = "2026-10-26T01:00:00Z"
        body = _overview_downloads_chart({"hasData": True, "bucket": "week", "trend": trend}, period="30d")
        desktop = ET.fromstring(body[body.index("<svg"):body.index("</svg>") + 6])
        xs = [float(rect.get("x")) for rect in desktop.iter("rect") if rect.get("class") == "overview-chart-download-dmg"]
        slot = (720 - 42 - 12) / 4
        self.assertEqual([round(x, 1) for x in xs], [round(42 + (index + 0.5) * slot - min(slot * 0.72, 86) / 2, 1)
                                                     for index in (0, 1, 3)])
        mobile = body[body.rindex("<svg"):body.rindex("</svg>")]
        # Phone: marker lines keep their titles, no visible text to collide.
        self.assertIn("<title>New release: rc.5", mobile)
        self.assertNotRegex(mobile, r"<text[^>]*>New release")
        self.assertIn(".overview-chart-success,.overview-chart-download-success,.overview-chart-download-dmg{fill:color-mix(in srgb,var(--sky) 72%,var(--surface))", ADMIN_STYLES)
        self.assertIn(".overview-chart-download-zip{fill:color-mix(in srgb,var(--sky) 40%,var(--surface))", ADMIN_STYLES)
        self.assertNotIn("var(--status-success-text);background:var(--status-success-text)}", ADMIN_STYLES)

    def test_live_qa_2026_11_04_one_frame_one_plot_area_and_quiet_markers(self):
        import re as regex
        now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        hours = [now - timedelta(hours=1), now]
        trend = [{"bucket": hour.isoformat(), "success_count": 3, "failed_count": 1} for hour in hours]
        chart = _overview_trend_chart(trend, "hour")
        downloads = _overview_downloads_chart({"hasData": True, "bucket": "hour", "trend": [
            {"bucket": hour.isoformat(), "dmg_count": 3, "zip_count": 1} for hour in hours]})
        for body in (chart, downloads):
            desktop = body[body.index("<svg"):body.index("</svg>")]
            # One selection frame per bar (not a stroke per segment); the bar in
            # progress keeps its dashed outline, and the value strip names it.
            self.assertEqual(desktop.count("overview-chart-select-outline"), 2)
            self.assertEqual(desktop.count("overview-chart-partial-outline"), 1)
            self.assertIn(" (in progress)&quot;", desktop)
            # Same plot area as the map charts: no clip, left 42, baseline 222, top 20.
            self.assertNotIn("clipPath", desktop)
            self.assertIn("<line class='overview-chart-grid' x1='42' x2='708' y1='222.0'", desktop)
            self.assertIn("y1='20.0' y2='20.0'", desktop)
        self.assertIn(".overview-chart-group.is-partial .overview-chart-select-outline{stroke-dasharray:4 3}", ADMIN_STYLES)
        # Release and boundary lines are solid and sit behind the bars; the
        # single release shows its version only.
        marked = _overview_downloads_chart({"hasData": True, "bucket": "week", "trend": [
            {"bucket": "2026-10-26T00:00:00Z", "dmg_count": 3, "zip_count": 1, "state": "discontinuity",
             "discontinuity_reason": "population_change",
             "release_markers": [{"label": "Terento 1.1.0 (build 46)", "tag": "v1.1.0-build46"}]}]}, period="30d")
        desktop = marked[marked.index("<svg"):marked.index("</svg>")]
        self.assertLess(desktop.index("overview-chart-download-marker"), desktop.index("overview-chart-group"))
        self.assertIn(">New release · 1.1.0</text>", desktop)
        self.assertIn("New release: Terento 1.1.0 (build 46)", desktop)
        self.assertIn(".overview-chart-download-marker line{stroke-width:1.5}", ADMIN_STYLES)
        self.assertNotRegex(ADMIN_STYLES, r"overview-chart-download-marker line\{[^}]*dasharray")

    def test_all_time_app_downloads_start_with_the_map_charts(self):
        # Map charts start in August; GitHub snapshots only in September. The
        # empty August slot keeps every month on the map charts' x position.
        months = ["2026-08-01T00:00:00Z", "2026-09-01T00:00:00Z", "2026-10-01T00:00:00Z", "2026-11-01T00:00:00Z"]
        maps = _overview_trend_chart([{"bucket": month, "success_count": 2} for month in months], "month")
        downloads = {"hasData": True, "bucket": "month", "trend": [
            {"bucket": month, "dmg_count": 3, "zip_count": 1} for month in months[1:]]}
        aligned = _overview_downloads_chart(downloads, period="all", grid_start=months[0])
        for body in (maps, aligned):
            desktop = body[body.index("<svg"):body.index("</svg>")]
            self.assertIn(">Aug 2026</text>", desktop)
        x = lambda body, css: re.findall(rf"<rect class='{css}'[^>]* x='([\d.]+)'", body[body.index("<svg"):body.index("</svg>")])
        self.assertEqual(x(aligned, "overview-chart-download-dmg"), x(maps, "overview-chart-success")[1:])
        # Without the map start the chart keeps its own first bucket.
        self.assertNotIn(">Aug 2026<", _overview_downloads_chart(downloads, period="all"))

    def test_axis_labels_keep_one_even_step(self):
        # 25 hourly slots on a phone: the edge label never leaves a wider gap.
        positions = [42 + (index + 0.5) * 12.24 for index in range(25)]
        texts = [f"{hour % 24:02d}:00" for hour in range(11, 36)]
        indexes = [index for index, _ in _chart_axis_labels(positions, texts, font_size=13, chart_width=360)]
        self.assertEqual(indexes[-1], 24)
        self.assertEqual(len({b - a for a, b in zip(indexes, indexes[1:])}), 1)

class CountingDatabase(FakeProviderDatabase):
    def __init__(self) -> None:
        super().__init__()
        self.review_calls = 0
        self.fail_map = False
        self.missing_calls: list[tuple[int, int]] = []
        self.review_updates: list[tuple[str, str]] = []

    def admin_review_summary(self):
        self.review_calls += 1
        return dict(REVIEW)

    def admin_overview_map_snapshot(self, since, *, period="24h", time_zone="UTC"):
        if self.fail_map:
            raise RuntimeError("map snapshot unavailable")
        return super().admin_overview_map_snapshot(since, period=period, time_zone=time_zone)

    def app_funnel_summary(self, since, until=None, *, model_limit=10, **_):
        return {"sessionCount": 2, "neverConnectedSessionCount": 0,
                "stages": [{"stage": "DEVICE_CONNECT", "outcome": "CONNECTED", "sessionCount": 2}],
                "modelsNeedingReview": []}

    def missing_diagnostic_failures(self, *, limit=50, offset=0):
        self.missing_calls.append((limit, offset))
        return {"rows": [{
            "event_type": "INSTALL_FAILED", "outcome": "FAILED",
            "event_id": "a8098c1a-f86e-11da-bd1a-00112444be1e", "provider_id": "freizeitkarte",
            "provider_name": "Freizeitkarte", "region": "France", "occurred_at": "2026-09-15T19:47:00Z",
        }], "total": 1, "limit": limit, "offset": offset}

    def set_missing_diagnostic_review(self, event_id, *, status, admin_user_id, note=None, request_id=None):
        self.review_updates.append((event_id, status))
        return True


class DashboardHttpTests(unittest.TestCase):
    def setUp(self):
        self.database = CountingDatabase()
        self.service = CatalogService(self.database)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.service))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, method, path, body=None, headers=None):
        connection = HTTPConnection(*self.server.server_address)
        connection.request(method, path, body=body, headers={"Cookie": COOKIE, **(headers or {})})
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response, data.decode()

    def test_review_summary_is_computed_only_for_the_dashboard(self):
        response, _ = self.request("GET", "/admin/providers")
        self.assertEqual(response.status, 200)
        self.assertEqual(self.database.review_calls, 0)
        response, body = self.request("GET", "/admin?period=7d")
        self.assertEqual(response.status, 200)
        self.assertEqual(self.database.review_calls, 1)
        self.assertIn("aria-label='Open problems: 2'", body)

    def test_first_run_page_route(self):
        response, body = self.request("GET", "/admin/first-run?period=7d")
        self.assertEqual(response.status, 200)
        self.assertIn("text/html", response.headers["Content-Type"])
        self.assertIn("<h1>First run</h1>", body)
        self.assertIn("aria-label='First run journey'", body)
        self.assertEqual(self.database.review_calls, 0)
        response, body = self.request("GET", "/admin/first-run?period=bogus")
        self.assertEqual(response.status, 200)
        self.assertIn("<option value='24h' selected>", body)

    def test_saved_time_zone_cookie_is_the_default_so_the_page_is_built_once(self):
        # Nav links carry no timeZone; the zone the script saved renders the
        # page directly instead of a UTC render plus a client refetch (audit #10).
        zone_cookie = {"Cookie": COOKIE + "; terento_admin_tz=Europe/Vilnius"}
        for path, zone in (("/admin", "Europe/Vilnius"), ("/admin?timeZone=Asia%2FTokyo", "Asia/Tokyo")):
            _, body = self.request("GET", path, headers=zone_cookie)
            self.assertEqual(self.database.overview_map_requests[-1][2], zone, path)
            self.assertIn(f"action='/admin' data-time-zone='{zone}'", body)
        _, body = self.request("GET", "/admin/first-run", headers=zone_cookie)
        self.assertIn("action='/admin/first-run' data-time-zone='Europe/Vilnius'", body)
        _, body = self.request("GET", "/admin", headers={"Cookie": COOKIE + "; terento_admin_tz=Mars/Base"})
        self.assertEqual(self.database.overview_map_requests[-1][2], "UTC")
        script = _overview_period_script()
        self.assertIn("document.cookie = `terento_admin_tz=${timeZone}; Path=/admin; SameSite=Strict; Secure`", script)
        self.assertIn("if (renderedTimeZone !== timeZone) load(period, false, timeZone);", script)

    def test_failing_map_snapshot_renders_unavailable_sections_not_json(self):
        self.database.fail_map = True
        with self.assertLogs("terento_catalog.http_api", level="ERROR"):
            response, body = self.request("GET", "/admin")
        self.assertEqual(response.status, 200)
        self.assertIn("text/html", response.headers["Content-Type"])
        self.assertIn("<h1>Dashboard</h1>", body)
        self.assertIn("Could not load this section.", body)
        self.assertIn(">App downloads</h2>", body)
        self.assertIn(">First run</h2>", body)

    def test_missing_reports_list_and_dismiss_return_to_the_list(self):
        response, body = self.request("GET", "/admin/review/missing-reports?offset=0")
        self.assertEqual(response.status, 200)
        self.assertIn("<h1>Missing reports</h1></div><p class='page-meta'>", body)
        self.assertNotIn("Missing report summary", body)
        self.assertEqual(self.database.missing_calls, [(50, 0)])
        response, _ = self.request(
            "POST", "/admin/review/missing-diagnostics/dismiss",
            urlencode({"csrf_token": "csrf", "event_id": "a8098c1a-f86e-11da-bd1a-00112444be1e",
                       "return_to": "/admin/review/missing-reports"}),
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(response.status, 303)
        self.assertTrue(response.headers["Location"].startswith("/admin/review/missing-reports?reviewAction=dismissed"))
        response, _ = self.request(
            "POST", "/admin/review/missing-diagnostics/undo",
            urlencode({"csrf_token": "csrf", "event_id": "a8098c1a-f86e-11da-bd1a-00112444be1e",
                       "return_to": "https://example.com/"}),
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertTrue(response.headers["Location"].startswith("/admin?reviewAction=reopened"))
        response, body = self.request("GET", "/admin/review/missing-reports?offset=-1")
        self.assertEqual(response.status, 400)
        self.assertIn("text/html", response.headers["Content-Type"])


if __name__ == "__main__":
    unittest.main()
