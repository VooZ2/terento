import json
import re
import shutil
import subprocess
import unittest

from terento_catalog.admin_region_countries import region_country_scope
from terento_catalog.admin import _map_statistics_script, _map_statistics_summary, _overview_map_activity_row, map_statistics_page, device_detail_page


class AdminStatisticsReconciliationTests(unittest.TestCase):
    def test_model_timestamp_identifies_installation_population(self):
        body = device_detail_page(
            {"id": "model-a", "model": "fēnix 8", "installationStats": {"attempts": 1, "successful": 1, "lastEvidenceAt": "2026-10-05T10:00:00Z"}},
            {"username": "operator"}, "csrf",
            update_history={"rows": [], "summary": {"successful": 0, "failed": 1, "notStarted": 2}},
        ).decode()
        # The installation timestamp is the last installation report, not a
        # combined installation/update activity time.
        self.assertIn("<span class='admin-metric-label'>Last report</span>", body)
        self.assertNotIn("Last activity", body)
        self.assertIn("2026-10-05T10:00:00", body)
        self.assertIn(">Updates</h2>", body)

    def test_download_purposes_preserve_unknown_and_independent_totals(self):
        rows = [dict(event_type='DOWNLOAD_SUCCEEDED', outcome='SUCCEEDED', operation_count=n, acquisition_purpose=purpose)
                for purpose, n in [('install', 2), ('update', 3), (None, 4)]]
        rows.append(dict(event_type='DOWNLOAD_FAILED', outcome='FAILED', operation_count=1, acquisition_purpose='update'))
        summary = _map_statistics_summary(rows)
        self.assertEqual(summary['completedDownloads'], 9)
        self.assertEqual(summary['downloadPurposes'], {'install': {'succeeded': 2, 'failed': 0}, 'update': {'succeeded': 3, 'failed': 1}, 'unknown': {'succeeded': 4, 'failed': 0}})
        # The breakdown stays in the summary payload, but Maps no longer renders
        # it under the Downloads chart (owner decision 2026-10-06).
        body = map_statistics_page({'rows': rows, 'summary': summary}, [], {'username': 'operator'}, 'csrf').decode()
        for text in ["Downloads by purpose", '<dt>For installs</dt>', '<dt>For updates</dt>', '<dt>Not recorded</dt>']:
            self.assertNotIn(text, body)

    def test_prewrite_update_is_visible_but_not_failed(self):
        body = _overview_map_activity_row(dict(event_type='MAP_UPDATE_NOT_STARTED', diagnostic_report_id='test-report', provider_id='freizeitkarte', region='LTU'))
        self.assertIn('Update not started', body)
        self.assertIn('/admin/update-diagnostics?diagnosticId=test-report', body)
        self.assertNotIn('Map update failed', body)
        self.assertEqual(_map_statistics_summary([dict(event_type='MAP_UPDATE_NOT_STARTED', outcome='NOT_STARTED', operation_count=1)])['failedMapUpdates'], 0)

    def test_download_failure_reason_is_shown_only_when_reported(self):
        body = _overview_map_activity_row(dict(event_type='DOWNLOAD_FAILED', failure_reason='TIMED_OUT', provider_id='opentopomap', region='CHN'))
        self.assertIn('Download failed', body)
        self.assertIn(' · Connection timed out', body)
        for reason in (None, '<b>bad</b>', 'NOT_A_REASON'):
            body = _overview_map_activity_row(dict(event_type='DOWNLOAD_FAILED', failure_reason=reason, provider_id='opentopomap', region='CHN'))
            self.assertNotIn(' · Connection timed out', body)
            self.assertNotIn('<b>bad</b>', body)

    @unittest.skipUnless(shutil.which('node'), 'Node required for actual renderer')
    def test_dates_and_rankings_ignore_ineligible_rows(self):
        base = dict(provider_id='freizeitkarte', map_package_id='lt', region='LT', event_type='INSTALL_SUCCEEDED', outcome='SUCCEEDED', operation_count=1, last_occurred_at='2026-10-01T10:00:00Z')
        rows = [base, {**base, 'operation_count': 0, 'last_occurred_at': '2026-10-05T10:00:00Z'},
                {**base, 'region': 'FR', 'operation_count': 0},
                {**base, 'region': 'DE', 'map_package_id': None},
                {**base, 'region': 'ES', 'component_kind': 'contours'},
                {**base, 'event_type': 'MAP_UPDATE_SUCCEEDED', 'last_occurred_at': '2026-10-03T10:00:00Z'},
                {**base, 'provider_id': 'custom', 'map_package_id': None, 'region': None, 'last_occurred_at': '2026-10-02T10:00:00Z'},
                {**base, 'provider_id': 'freizeitkarte', 'component_kind': 'contours', 'last_occurred_at': '2026-10-06T10:00:00Z'}]
        harness = r"""
const assert=require('node:assert/strict');
const nodes=Object.fromEntries(['#provider-statistic-rows','#map-rows','#map-rows-other','#all-map-rows'].map(key=>[key,{innerHTML:''}]));
global.document={querySelector:key=>nodes[key]||null,querySelectorAll:()=>[]};
global.window={terentoAdminProviders:[{id:'freizeitkarte',name:'Freizeitkarte'}],terentoMapStatistics:{rows:JSON.parse(process.argv[2])},addEventListener(){}};
eval(process.argv[1]);
window.terentoRenderProviderStream('installs');
const provider=nodes['#provider-statistic-rows'].innerHTML;
assert.match(provider,/Custom \.img[\s\S]*2026-10-02 10:00/,'custom maps without a catalog package still have a Last install');
assert.match(provider,/Freizeitkarte[\s\S]*2026-10-01 10:00/);
assert.doesNotMatch(provider,/2026-10-05|2026-10-06/);
window.terentoRenderProviderStream('updates');
assert.match(nodes['#provider-statistic-rows'].innerHTML,/2026-10-03 10:00/);
const countries=nodes['#map-rows'].innerHTML;
assert.match(countries,/data-map-country="lt"/);
// A result without a catalog package still counts for its country.
assert.match(countries,/data-map-country="de"/);
assert.doesNotMatch(countries,/data-map-country="(fr|es)"/);
assert.doesNotMatch(nodes['#all-map-rows'].innerHTML,/Germany|>DE</);
assert.doesNotMatch(nodes['#all-map-rows'].innerHTML,/2026-10-05/);
// Top maps names are plain text; Countries keeps its buttons.
const topMaps=nodes['#all-map-rows'].innerHTML;
assert.match(topMaps,/<td class="row-main">[^<]+<\/td><td class="row-sub">Freizeitkarte<\/td>/);
assert.doesNotMatch(topMaps,/<button|region-map-link|data-map-country/);
"""
        result = subprocess.run(['node', '-e', harness, _map_statistics_script(), json.dumps(rows)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_region_codes_name_one_country_several_or_nothing(self):
        for provider, region, expected in [
            ('freizeitkarte', 'DEU+SOUTH', 'de'), ('freizeitkarte', 'CHE+', 'ch'),
            ('freizeitkarte', 'FRA-NORTHEAST', 'fr'), ('freizeitkarte', 'BEL-NLD-LUX', 'several'),
            ('freizeitkarte', 'BALKAN', 'several'), ('maprando', 'ALPES', 'several'),
            ('maprando', 'GRANDEBRETAGNE', 'gb'), ('bbbike', 'NORTH-AMERICA-US-ALABAMA-ONTRAIL-LATIN1', 'us'),
            ('bbbike', 'ASIA-GCC-STATES-ONTRAIL-LATIN1', 'several'), ('opentopomap', 'POLAND', 'pl'),
            ('opentopomap', 'MALAYSIASINGAPOREBRUNEI', 'several'), ('openfietsmap', 'BENELUX', 'several'),
            ('luckymaps', 'SOUTH-EAST-ASIA', 'several'), ('osmapa', 'PL-OGONKI', 'pl'), ('tmz', 'KANTO', 'jp'),
            ('custom', 'custom', None), ('maprando', 'NOT-A-REGION', None), (None, None, None),
        ]:
            with self.subTest(provider=provider, region=region):
                self.assertEqual(region_country_scope(provider, region), expected)

    @unittest.skipUnless(shutil.which('node'), 'Node required for actual renderer')
    def test_countries_and_other_rows_add_up_to_installs(self):
        base = dict(component_kind='main', event_type='INSTALL_SUCCEEDED', outcome='SUCCEEDED', last_occurred_at='2026-10-01T10:00:00Z')
        rows = [dict(base, provider_id=provider, region=region, map_package_id=package, operation_count=count,
                     country_scope=region_country_scope(provider, region))
                for provider, region, package, count in [
                    ('freizeitkarte', 'LTU', 'lt', 5), ('freizeitkarte', 'DEU+SOUTH', 'de-south', 2), ('freizeitkarte', 'POL+', None, 1),
                    ('maprando', 'ALPES', 'alps', 3), ('custom', 'custom', None, 7), ('maprando', 'NOT-A-REGION', None, 4)]]
        harness = r"""
const nodes=Object.fromEntries(['#map-rows','#map-rows-other'].map(key=>[key,{innerHTML:''}]));
global.document={querySelector:key=>nodes[key]||null,querySelectorAll:()=>[]};
global.window={terentoAdminProviders:[{id:'freizeitkarte',name:'Freizeitkarte'},{id:'maprando',name:'MapRando'}],terentoWorldMapCountryAliases:{LTU:'lt',POL:'pl'},terentoMapStatistics:{rows:JSON.parse(process.argv[2])},addEventListener(){}};
eval(process.argv[1]);
console.log(JSON.stringify([nodes['#map-rows'].innerHTML,nodes['#map-rows-other'].innerHTML]));
"""
        result = subprocess.run(['node', '-e', harness, _map_statistics_script(), json.dumps(rows)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        countries, other = json.loads(result.stdout)
        # Shown only while some countries stay behind Show all.
        self.assertIn('<tr id="map-rows-hidden" hidden>', other)
        self.assertEqual(re.findall(r'data-map-country="(..)"', countries), ['lt', 'de', 'pl'])
        self.assertEqual(re.findall(r'row-main">([^<]+)</td><td[^>]*>(\d+)<', other),
                         [('Several countries', '3'), ('Custom .img', '7'), ('Unknown country', '4')])
        counts = [int(value) for value in re.findall(r'row-value">(\d+)<', countries + other)]
        self.assertEqual(sum(counts), _map_statistics_summary(rows)['completedInstalls'])
