"""T-MZ protocol tests; synthetic ZIPs are adversarial fixtures, not hardware evidence."""
import io
import json
import re
import unittest
import zipfile
from datetime import datetime, timezone
from types import SimpleNamespace
from urllib.error import HTTPError

from test_osmapa import img
from terento_catalog.catalog import build_catalog
from terento_catalog.collectors.freizeitkarte.range_zip import RangeResponse
from terento_catalog.http_api import CatalogService, _catalog_preview
from terento_catalog.provider_catalog import KNOWN_PROVIDER_DEFINITIONS, TMZ, ProviderCollectionError
from terento_catalog.provider_health import DefaultProviderProbe, HTTPProbeResult, check_provider
from terento_catalog.tmz import (FILES, INDEX, TITLES, TMZFetcher, TMZProviderAdapter, conflict_group,
    discover, inspect_tmz, region_id, source_url)

DAY = '261119'


def url(day=DAY, contours=False):
    return f'{FILES}gmapsupp_{day}{"cntr" if contours else ""}.zip'


def page(days=(DAY, '261106', '261022')):
    """A Shift_JIS page shaped like the author's: the next release is a
    placeholder row inside an HTML comment."""
    rows = ''.join(f'<tr><th>{d}</th><td><a href="./gmap/gmapsupp_{d}.zip">x</a></td>'
                   f'<td><a href="./gmap/gmapsupp_{d}cntr.zip">x</a></td></tr>' for d in days)
    html = ('<html><body><h2>ダウンロード</h2><table><!--<tr><td><a href="./gmap/gmapsupp_26????.zip">次</a>'
            '<a href="./gmap/gmapsupp_261231.zip">next</a></td></tr>-->' + rows +
            '<tr><td><a href="./gmap_old/">古い</a></td></tr></table>'
            '<a href="./config/config261102.zip">config</a></body></html>')
    return html.encode('shift_jis').decode('shift_jis')


def archive(payload, *, first='gmapsupp.img', siblings=(('gmapsupp_search.img', b'search' * 100),
                                                       ('osmmap_license.txt', b'ODbL'))):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(first, payload)
        for name, data in siblings:
            z.writestr(name, data)
    return buffer.getvalue()


def fixture(source):
    style, _ = source_url(source)
    return archive(img(TITLES[style], date=(2026, 11, 21), fid=42))


class MemoryFetcher:
    def __init__(self, bodies=None, *, html=None, errors=None):
        self.bodies = bodies or {}
        self.html = html if html is not None else page()
        self.errors = errors or {}
        self.requests = []

    def fetch_index(self):
        self.requests.append(('GET', INDEX, None))
        return self.html

    def fetch_range(self, source, header):
        self.requests.append(('GET', source, header))
        if source in self.errors:
            raise self.errors[source]
        body = self.bodies.get(source) or fixture(source)
        total = len(body)
        match = re.fullmatch(r'bytes=(?:-([0-9]+)|([0-9]+)-([0-9]+))', header)
        start, end = ((max(0, total - int(match[1])), total - 1) if match[1]
                      else (int(match[2]), min(int(match[3]), total - 1)))
        return RangeResponse(206, start, end, total, body[start:end + 1], source), '"stable"', 'Sat, 21 Nov 2026 03:38:15 GMT'

    def inspect(self, source, style):
        return inspect_tmz(source, style, fetcher=self)


def catalog_row(package, status='VALIDATED', provider_status='PAUSED', activated=None):
    artifact = package.artifacts[0]
    return dict(provider_id='tmz', provider_name='T-MZ', provider_status=provider_status,
        provider_first_activated_at=activated,
        provider_website=TMZ.website, provider_attribution=TMZ.attribution,
        provider_license_url=TMZ.license_url, provider_license_information=TMZ.license,
        package_id=package.id, provider_region_id=package.provider_region_id,
        canonical_region_id=package.canonical_region_id, package_name=package.name,
        package_region=package.region, package_country=package.country, release=package.release,
        release_id=package.release_id, version_label=package.version_label,
        generated_at=package.generated_at, package_source_updated_at=package.source_updated_at,
        availability=package.availability, country_codes=list(package.country_codes),
        region_kind=package.region_kind, tags=list(package.tags), capabilities=['main'],
        map_type=package.map_type, geographic_region_id=package.geographic_region_id,
        artifact_id=artifact.id, artifact_kind='main', artifact_required=True,
        artifact_source_url=artifact.source_url, artifact_size_bytes=artifact.size_bytes,
        artifact_install_size_bytes=artifact.install_size_bytes, artifact_content_type=artifact.content_type,
        artifact_validation_status=status, artifact_source_proof=artifact.source_proof,
        artifact_install_payload_path='gmapsupp.img' if artifact.source_proof else None,
        artifact_source_updated_at=artifact.source_updated_at)


class TMZTests(unittest.TestCase):
    def test_reviewed_url_boundaries(self):
        self.assertEqual(source_url(url()), ('tmz', datetime(2026, 11, 19, tzinfo=timezone.utc)))
        self.assertEqual(source_url(url(contours=True))[0], 'tmz-contours')
        for bad in (url().replace('https', 'http'), url() + '?x=1', f'{FILES}gmapsupp_26????.zip',
                    f'{FILES}gmapsupp_261119_search.zip', f'{FILES}../gmap_old/gmapsupp_201010.zip',
                    'https://tmz.skr.jp/data/config/config261102.zip', f'{FILES}gmapsupp_261340.zip'):
            with self.subTest(bad=bad), self.assertRaises(ProviderCollectionError):
                source_url(bad)

    def test_discovery_takes_newest_of_each_map_and_ignores_comments(self):
        found = discover(page())
        self.assertEqual(found, {'tmz': url(), 'tmz-contours': url(contours=True)})
        # Only one map listed: only that one is offered.
        only = page().replace('cntr', 'XXXX')
        self.assertEqual(set(discover(only)), {'tmz'})
        with self.assertRaises(ProviderCollectionError):
            discover('<html><!-- <a href="./gmap/gmapsupp_261231.zip">x</a> --></html>')

    def test_collect_publishes_two_paused_packages_with_bounded_requests(self):
        fetcher = MemoryFetcher()
        snapshot = TMZProviderAdapter(fetcher=fetcher).collect()
        self.assertIs(snapshot.definition, TMZ)
        self.assertEqual(TMZ.default_status, 'PAUSED')
        self.assertTrue(TMZ.one_page_read_a_day)
        self.assertIs(KNOWN_PROVIDER_DEFINITIONS['tmz'], TMZ)
        packages = {p.id: p for p in snapshot.packages}
        self.assertEqual(set(packages), {'tmz-japan', 'tmz-japan-contours'})
        main, contours = packages['tmz-japan'], packages['tmz-japan-contours']
        self.assertEqual((main.name, contours.name), ('Japan', 'Japan with contours'))
        self.assertEqual((main.map_type, contours.map_type), ('tmz', 'tmz-contours'))
        self.assertEqual((main.country_codes, main.geographic_region_id, main.capabilities), (('JP',), 'JAPAN', ('main',)))
        # The file is named for the data day (19 November); the release is the
        # day the IMG was built, the day an installed copy carries.
        for package in (main, contours):
            self.assertEqual((package.release, package.version_label), ('2026-11-21', '2026-11-21'))
            self.assertEqual(package.generated_at, datetime(2026, 11, 21, tzinfo=timezone.utc))
            self.assertEqual(package.source_updated_at, package.generated_at)
            self.assertEqual(package.artifacts[0].source_updated_at, package.generated_at)
            self.assertIn('gmapsupp_261119', package.artifacts[0].source_url)
            self.assertEqual(package.artifacts[0].source_proof['generatedAt'], '2026-11-21T00:00:00+00:00')
        artifact = main.artifacts[0]
        self.assertEqual((artifact.checksum_sha256, artifact.install_payload_path, artifact.validation_status),
                         (None, 'gmapsupp.img', 'VALIDATED'))
        proof = artifact.source_proof
        self.assertEqual((proof['familyId'], proof['imgTitle'], proof['imgCreatedAt']), (42, 'OSM Japan', '2026-11-21'))
        self.assertEqual((main.provider_region_id, contours.provider_region_id), ('japan', 'japan-contours'))
        # One page read, then exactly a tail and a head range per file.
        self.assertEqual(fetcher.requests[0], ('GET', INDEX, None))
        self.assertEqual(sum(1 for r in fetcher.requests if r[1] == INDEX), 1)
        ranges = [r[2] for r in fetcher.requests[1:]]
        self.assertEqual(ranges, ['bytes=-65536', 'bytes=0-65535'] * 2)

    def test_full_map_region_ids_never_read_as_a_contour_add_on(self):
        # The app names the file on the watch terento_<provider>_<region>.img and
        # reads "_contours" in that name as the contour add-on of another map.
        packages = {p.id: p for p in TMZProviderAdapter(fetcher=MemoryFetcher()).collect().packages}
        self.assertEqual({i: (p.canonical_region_id, p.region) for i, p in packages.items()},
                         {'tmz-japan': ('TMZ-JAPAN', 'TMZ-JAPAN'),
                          'tmz-japan-contours': ('TMZ-JAPAN-CNTR', 'TMZ-JAPAN-CNTR')})
        self.assertEqual((region_id('tmz'), region_id('tmz-contours')), ('TMZ-JAPAN', 'TMZ-JAPAN-CNTR'))
        names = set()
        for package in packages.values():
            self.assertEqual(package.capabilities, ('main',))
            stem = 'terento_tmz_' + re.sub(r'[^a-z0-9]+', '_', package.canonical_region_id.lower()).strip('_')
            self.assertNotIn('_contours', stem)
            names.add(stem)
        self.assertEqual(names, {'terento_tmz_tmz_japan', 'terento_tmz_tmz_japan_cntr'})

    def test_identity_and_archive_mismatches_are_rejected(self):
        good = img(TITLES['tmz'], date=(2026, 11, 21), fid=42)
        cases = {
            'wrong title': archive(img('Japan Topo', date=(2026, 11, 21), fid=42)),
            'contour title on main': archive(img(TITLES['tmz-contours'], date=(2026, 11, 21), fid=42)),
            'built before data day': archive(img(TITLES['tmz'], date=(2026, 11, 18), fid=42)),
            'built a month later': archive(img(TITLES['tmz'], date=(2026, 12, 20), fid=42)),
            'no family ID': archive(img(TITLES['tmz'], date=(2026, 11, 21), mdr=False)),
            'payload not first': archive(good, first='osmmap_license.txt',
                                         siblings=(('gmapsupp.img', good),)),
            'unreviewed sibling': archive(good, siblings=(('autorun.exe', b'MZ'),)),
            'no payload': archive(b'x' * 5000, first='gmapsupp_search.img', siblings=()),
        }
        for name, body in cases.items():
            with self.subTest(name=name), self.assertRaises(ProviderCollectionError):
                inspect_tmz(url(), 'tmz', fetcher=MemoryFetcher({url(): body}))
        self.assertEqual(inspect_tmz(url(), 'tmz', fetcher=MemoryFetcher({url(): archive(good, siblings=())}))
                         .install_size_bytes, len(good))

    def test_source_gate_closes_on_403_429_5xx(self):
        for code in (403, 429, 503):
            error = HTTPError(url(), code, 'x', {}, None)
            with self.subTest(code=code), self.assertRaises(ProviderCollectionError):
                TMZProviderAdapter(fetcher=MemoryFetcher(errors={url(): error})).collect()

    def test_one_invalid_file_stays_out_or_unavailable_without_proof(self):
        broken = archive(img('Japan Topo', date=(2026, 11, 21), fid=42))
        snapshot = TMZProviderAdapter(fetcher=MemoryFetcher({url(): broken})).collect()
        self.assertEqual([p.id for p in snapshot.packages], ['tmz-japan-contours'])
        adapter = TMZProviderAdapter(fetcher=MemoryFetcher({url(): broken}))
        adapter.set_previous_rows([{'provider_id': 'tmz', 'package_id': 'tmz-japan', 'artifact_size_bytes': 791884858,
                                    'package_source_updated_at': '2026-11-06T00:00:00+00:00'}])
        known = {p.id: p for p in adapter.collect().packages}['tmz-japan']
        self.assertEqual((known.availability, known.artifacts[0].source_proof), ('UNAVAILABLE', None))

    def test_fetcher_never_follows_redirects_and_reads_only_reviewed_urls(self):
        from terento_catalog.tmz import _NoRedirect
        with self.assertRaises(ProviderCollectionError):
            _NoRedirect().redirect_request(None, None, 302, 'Found', {}, 'https://evil.test/')
        fetcher = TMZFetcher()
        with self.assertRaises(ProviderCollectionError):
            fetcher.fetch_range('https://tmz.skr.jp/data/gmap_old/gmapsupp_201010.zip', 'bytes=-65536')
        with self.assertRaises(ProviderCollectionError):
            fetcher.fetch_range(url(), 'bytes=0-')

    def test_only_v8_projection_contains_tmz(self):
        now = datetime.now(timezone.utc)
        rows = [dict(provider_id=p, provider_name=p, provider_website='https://example.test', provider_attribution='',
                     provider_license_url='https://example.test/license', provider_license_information='',
                     version_year=None, provider_status='ACTIVE', provider_first_activated_at=now)
                for p in ('freizeitkarte', 'opentopomap', 'maprando', 'bbbike', 'osmapa', 'luckymaps',
                          'openfietsmap', 'tmz', 'unreviewed')]
        service = CatalogService(SimpleNamespace(catalog_snapshot=lambda: (rows, now)))
        ids = lambda response: {p['id'] for p in json.loads(response[0])['providers']}
        v7 = {'freizeitkarte', 'opentopomap', 'maprando', 'bbbike', 'osmapa', 'luckymaps', 'openfietsmap'}
        for method in (service.catalog_response, service.catalog_v3_response, service.catalog_v4_response,
                       service.catalog_v5_response):
            self.assertNotIn('tmz', ids(method()))
        # Even ACTIVE, T-MZ never reaches 1.3.x (v6, v7), previewed or not.
        self.assertNotIn('tmz', ids(service.catalog_v6_response(frozenset({'tmz'}))))
        self.assertEqual(ids(service.catalog_v7_response(frozenset({'tmz'}))), v7)
        self.assertEqual(ids(service.catalog_v8_response()), v7 | {'tmz'})
        self.assertEqual(_catalog_preview('preview=TMZ,unreviewed'), frozenset({'tmz'}))

    def test_never_activated_tmz_is_hidden_in_v8_unless_previewed(self):
        snapshot = TMZProviderAdapter(fetcher=MemoryFetcher()).collect()
        now = datetime.now(timezone.utc)
        rows = [catalog_row(package) for package in snapshot.packages]
        service = CatalogService(SimpleNamespace(catalog_snapshot=lambda: (rows, now)))
        ids = lambda response: {p['id'] for p in json.loads(response[0])['providers']}
        self.assertEqual(ids(service.catalog_v8_response()), set())
        self.assertEqual(ids(service.catalog_v8_response(frozenset({'tmz'}))), {'tmz'})

    def test_http_route_serves_v8_and_keeps_tmz_out_of_v7(self):
        import threading
        from http.client import HTTPConnection
        from http.server import ThreadingHTTPServer
        from terento_catalog.http_api import make_handler
        now = datetime.now(timezone.utc)
        snapshot = TMZProviderAdapter(fetcher=MemoryFetcher()).collect()
        rows = [catalog_row(package, provider_status='ACTIVE', activated=now) for package in snapshot.packages]
        service = CatalogService(SimpleNamespace(catalog_snapshot=lambda: (rows, now)))
        server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(service))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            def ids(path):
                connection = HTTPConnection('127.0.0.1', server.server_address[1], timeout=10)
                connection.request('GET', path)
                response = connection.getresponse()
                body = response.read()
                connection.close()
                self.assertEqual(response.status, 200, path)
                return {p['id'] for p in json.loads(body)['providers']}
            self.assertEqual(ids('/maps/catalog-v8.json'), {'tmz'})
            self.assertEqual(ids('/maps/catalog-v7.json?preview=tmz'), set())
            self.assertEqual(ids('/maps/catalog-v6.json'), set())
        finally:
            server.shutdown()
            server.server_close()

    def test_paused_package_is_published_blocked_with_type_geography_and_conflict_group(self):
        snapshot = TMZProviderAdapter(fetcher=MemoryFetcher()).collect()
        catalog = build_catalog([catalog_row(p) for p in snapshot.packages], datetime.now(timezone.utc))
        provider = catalog['providers'][0]
        self.assertEqual((provider['status'], provider['downloadBlockReason']), ('PAUSED', 'PROVIDER_PAUSED'))
        self.assertEqual(provider['attribution'], 'Map data © OpenStreetMap contributors (ODbL); Map generated by T-MZ')
        maps = {m['id']: m for m in provider['maps']}
        self.assertEqual(set(maps), {'tmz-japan', 'tmz-japan-contours'})
        for published in maps.values():
            self.assertEqual(published['version'], {'year': 2026, 'month': 11, 'day': 21})
            self.assertEqual((published['release'], published['releaseDate'][:10]), ('2026-11-21', '2026-11-21'))
            self.assertEqual(published['artifacts'][0]['sourceProof']['generatedAt'][:10], '2026-11-21')
            self.assertEqual((published['geographicRegionId'], published['conflictGroup']), ('JAPAN', 'tmz-japan'))
            self.assertEqual(published['countryCodes'], ['JP'])
        self.assertEqual(maps['tmz-japan-contours']['mapType'], 'tmz-contours')
        self.assertEqual({i: (m['canonicalRegionId'], m['region'], m['providerRegionId']) for i, m in maps.items()},
                         {'tmz-japan': ('TMZ-JAPAN', 'TMZ-JAPAN', 'japan'),
                          'tmz-japan-contours': ('TMZ-JAPAN-CNTR', 'TMZ-JAPAN-CNTR', 'japan-contours')})
        self.assertEqual(conflict_group('tmz-contours'), 'tmz-japan')

    def test_health_check_does_not_read_the_page(self):
        seen = []

        class Probe:
            def inspect(self, target, *, read_body=False):
                seen.append((target, read_body))
                return HTTPProbeResult(200, target, 'text/html' if target == INDEX else 'application/zip')

            def inspect_magic(self, target):
                return b'PK\x03\x04'

            def inspect_zip(self, target):
                return inspect_tmz(target, source_url(target)[0], fetcher=MemoryFetcher())

        result = check_provider(TMZ, download_urls=[url(), url(contours=True)], probe=Probe())
        self.assertEqual(result.status, 'HEALTHY')
        self.assertEqual([entry for entry in seen if entry[0] == INDEX], [(INDEX, False)])
        self.assertFalse(any(read for _, read in seen))

    def test_default_probe_routes_tmz_files_to_the_reviewed_inspector(self):
        probe = DefaultProviderProbe()
        with unittest.mock.patch('terento_catalog.tmz.inspect_tmz', return_value='measured') as inspect:
            self.assertEqual(probe.inspect_zip(url(contours=True)), 'measured')
        inspect.assert_called_once_with(url(contours=True), 'tmz-contours')

    def test_health_interval_for_tmz_stays_daily(self):
        from terento_catalog.db import Database
        database = Database.__new__(Database)
        for hours in (1, 6):
            with self.subTest(hours=hours), self.assertRaises(ValueError):
                database.set_provider_health_interval('tmz', hours, 1, 'request')


import unittest.mock  # noqa: E402  (used above through unittest.mock.patch)

if __name__ == '__main__':
    unittest.main()
