from __future__ import annotations

import unittest
from datetime import datetime, timezone

from terento_catalog.admin import ADMIN_STYLES, _admin_device_payload, _device_information_markup, device_detail_page, device_identification_page, devices_page


UTC = timezone.utc


class DeviceInformationLayoutTests(unittest.TestCase):
    def test_historical_provenance_is_independent_of_variant(self):
        from terento_catalog.admin import _statistics_row
        for variant in ('47 mm', 'Solar (no Wi-Fi)', 'Historical'):
            with self.subTest(variant=variant):
                source = device_row(device_id='historical-variant', model='fēnix 7 Pro',
                    variant=variant, case_size_mm=None, display_type=None,
                    record_source='HISTORICAL_REVIEWED', public_compatibility_identity=None)
                device = _admin_device_payload([source], None)['devices'][0]
                table = devices_page([source], None, {'username':'operator'}, 'csrf').decode()
                row = table.split('<tbody', 1)[1].split('</tbody>', 1)[0]
                self.assertIn('catalog-archive-icon', row)
                evidence = _statistics_row({'model':'fēnix 7 Pro'}, catalog_device=device)
                self.assertIn('catalog-archive-icon', evidence)
                detail = device_detail_page(device, {'username':'operator'}, 'csrf').decode()
                self.assertIn("<span>Historical catalog entry</span>", detail)
                if variant != 'Historical':
                    label = '47 mm' if variant == '47 mm' else 'no Wi-Fi'
                    for markup in (row, evidence, detail): self.assertIn(label, markup)
        retail = device_row(variant='47 mm', record_source='CURRENT_RETAIL')
        body = devices_page([retail], None, {'username':'operator'}, 'csrf').decode()
        self.assertNotIn('catalog-archive-icon', body.split('<tbody',1)[1].split('</tbody>',1)[0])

    def test_historical_table_marker_preserves_label_and_device_link(self):
        body = devices_page([device_row(device_id="historical-example", model="Descent Mk1",
            variant="Historical", record_source="HISTORICAL_REVIEWED", case_size_mm=None, display_type=None,
            public_compatibility_identity=None)], None, {"username": "operator"}, "csrf").decode()
        row = body.split("<tbody", 1)[1].split("</tbody>", 1)[0]
        self.assertIn("catalog-archive-icon", row)
        self.assertIn("<svg class='catalog-archive-icon' viewBox='0 0 24 24' fill='none' stroke='currentColor'", row)
        self.assertIn('<rect width="20" height="5" x="2" y="3" rx="1" />', row)
        self.assertIn("historical-catalog-tooltip'>Historical catalog entry</span>", row)
        self.assertIn("/admin/devices/historical-example?from=devices", row)
        self.assertNotIn("table-secondary'>Historical catalog entry", row)
        self.assertIn(".device-model-button:focus-visible .historical-catalog-tooltip", ADMIN_STYLES)

    def test_primary_facts_keep_unknown_features_and_hide_identifiers(self):
        device = dict(model='Watch <Example>', caseSizeMm=51, screenTechnology='AMOLED',
                      solar=None, inReach=True, partNumber='010-example',
                      specificationSource='https://www.garmin.com/en-US/p/123/',
                      specificationEvidence={'display_resolution': {'value': '466 x 466 pixels'}})
        body = _device_information_markup(device)
        primary = body.split("<div class='device-information-more'>")[0]
        for value in ('Watch size', '51 mm', 'AMOLED',
                      '<dt>Solar charging</dt><dd><bdi>Not confirmed</bdi></dd>', '<dt>inReach</dt><dd><bdi>Available</bdi></dd>'):
            self.assertIn(value, primary)
        self.assertNotIn('Watch &lt;Example&gt;', body)
        for value in ('010-example', '466 x 466', 'https://', '<form'):
            self.assertNotIn(value, primary)
        self.assertIn('<summary>More specifications</summary>', body)
        self.assertIn('View Garmin specifications', body)
        self.assertNotIn('<details open', body)

    def test_missing_specs_are_not_inferred_from_name_and_false_is_distinct(self):
        body = _device_information_markup(dict(model='Watch Solar 51mm AMOLED inReach', solar=False))
        self.assertIn('<dt>Watch size</dt><dd><bdi>Not confirmed</bdi></dd>', body)
        self.assertIn('<dt>Display</dt><dd><bdi>Not confirmed</bdi></dd>', body)
        self.assertIn('<dt>Solar charging</dt><dd><bdi>Not included</bdi></dd>', body)
        self.assertIn('<dt>inReach</dt><dd><bdi>Not confirmed</bdi></dd>', body)
        self.assertNotIn('More specifications', body)
        for url in ('javascript:alert(1)', 'https://garmin.com.example.org/', 'https://[invalid'):
            self.assertNotIn('href=', _device_information_markup(dict(model='Watch', specificationSource=url)))

    def test_technical_values_and_review_actions_remain_available_separately(self):
        device = _admin_device_payload([device_row()], None)['devices'][0]
        device['identityMappings'] = [dict(id=42, kind='XML_PART_NUMBER', value='006-B1234-00',
            status='PENDING', source_url='https://example.org/source', source_version='revision', history=[])]
        body = device_detail_page(device, {'username': 'operator'}, 'csrf').decode()
        info = body.split("id='device-information-title'>Device information</summary>", 1)[1]
        basic, technical = info.split("<details class='model-technical-details", 1)
        self.assertNotIn('identity-mapping', basic)
        self.assertNotIn(device['partNumber'], basic)
        for value in (device['partNumber'], 'VID 0x091E'):
            self.assertIn(value, technical)
        self.assertNotIn("action='/admin/devices/identity-mapping'", body)
        tool = device_identification_page([device], {'username': 'operator'}, 'csrf', device_id=device['id']).decode()
        for value in ('006-B1234-00', "action='/admin/devices/identity-mapping'", "name='mapping_id' value='42'", 'required', '/admin/device-identification?device='):
            self.assertIn(value, tool)
        listing = device_identification_page([device], {'username': 'operator'}, 'csrf').decode()
        self.assertIn('<h1>Model sources</h1>', listing)
        self.assertIn("data-source-filter='pending'", listing)
        self.assertIn("data-source-filter='pending' aria-pressed='true'>Needs review</button>", listing)
        self.assertNotIn("name='mapping_id'", listing)
        empty = device_identification_page([device], {'username': 'operator'}, 'csrf', query='<missing>').decode()
        self.assertIn('No matching models.', empty)
        self.assertIn('&lt;missing&gt;', empty)



def device_row(**changes):
    row = {
        "device_id": "garmin-fenix-8-47-amoled",
        "manufacturer": "Garmin",
        "family_canonical_name": "fenix",
        "family_name": "fēnix",
        "model": "fēnix 8",
        "canonical_model": "fenix 8",
        "variant": "47 mm, AMOLED",
        "case_size_mm": 47,
        "display_type": "AMOLED",
        "part_number": "010-02904-10",
        "product_url": "https://www.garmin.com/en-US/p/1228429/",
        "active": True,
        "map_capable": True,
        "support_status": "SUPPORTED",
        "asset_status": "MISSING",
        "asset_url": None,
        "source_image_url": None,
        "attempted_install_count": 3,
        "successful_install_count": 2,
        "failed_install_count": 1,
        "first_success": datetime(2026, 8, 20, tzinfo=UTC),
        "last_success": datetime(2026, 8, 25, tzinfo=UTC),
        "last_evidence": datetime(2026, 8, 25, tzinfo=UTC),
        "first_seen_at": datetime(2026, 8, 19, tzinfo=UTC),
        "created_at": datetime(2026, 8, 19, tzinfo=UTC),
        "updated_at": datetime(2026, 8, 25, tzinfo=UTC),
        "last_seen_at": datetime(2026, 8, 25, tzinfo=UTC),
        "first_seen_collection_run_id": 7,
        "last_seen_collection_run_id": 7,
        "usb_identities": [{"vendorId": 2334, "productId": 20920}],
        "public_compatibility_identity": "fēnix 8 · 47 mm AMOLED",
        "public_review_status": "PENDING",
        "public_statistics_enabled": False,
        "public_display_name": None,
    }
    row.update(changes)
    return row


class AdminDevicesTests(unittest.TestCase):
    def test_installation_authorization_uses_map_capability_not_support_status(self):
        payload = _admin_device_payload(
            [
                device_row(support_status="UNSUPPORTED", map_capable=True),
                device_row(
                    device_id="garmin-edge-840",
                    model="Edge 840",
                    canonical_model="Edge 840",
                    variant="",
                    case_size_mm=None,
                    display_type=None,
                    support_status="SUPPORTED",
                    map_capable=False,
                ),
                device_row(
                    device_id="garmin-future",
                    model="Future",
                    canonical_model="future",
                    variant="",
                    case_size_mm=None,
                    display_type=None,
                    support_status="SUPPORTED",
                    map_capable=None,
                ),
            ],
            None,
        )
        by_id = {device["id"]: device for device in payload["devices"]}
        self.assertEqual(by_id["garmin-fenix-8-47-amoled"]["installationAuthorization"], "APPROVED")
        self.assertIs(by_id["garmin-fenix-8-47-amoled"]["mapCapable"], True)
        self.assertEqual(by_id["garmin-edge-840"]["installationAuthorization"], "BLOCKED")
        self.assertIs(by_id["garmin-edge-840"]["mapCapable"], False)
        self.assertEqual(by_id["garmin-future"]["installationAuthorization"], "PENDING")
        self.assertIsNone(by_id["garmin-future"]["mapCapable"])

    def test_summary_counts_use_independent_capability_support_and_evidence(self):
        payload = _admin_device_payload(
            [
                device_row(),
                device_row(
                    device_id="garmin-venu-3",
                    model="Venu 3",
                    canonical_model="venu 3",
                    variant="",
                    case_size_mm=None,
                    display_type=None,
                    part_number=None,
                    map_capable=False,
                    support_status="NOT_EVALUATED",
                    attempted_install_count=0,
                    successful_install_count=0,
                    failed_install_count=0,
                    first_success=None,
                    last_success=None,
                    last_evidence=None,
                    first_seen_collection_run_id=None,
                    last_seen_collection_run_id=7,
                ),
                device_row(
                    device_id="garmin-new-watch",
                    model="New watch",
                    canonical_model="new watch",
                    variant=None,
                    case_size_mm=None,
                    display_type=None,
                    map_capable=None,
                    support_status="UNSUPPORTED",
                    attempted_install_count=1,
                    successful_install_count=0,
                    failed_install_count=1,
                    first_success=None,
                    last_success=None,
                    last_evidence=datetime(2026, 8, 26, tzinfo=UTC),
                    first_seen_collection_run_id=7,
                ),
            ],
            {
                "id": 7,
                "status": "SUCCEEDED",
                "started_at": datetime(2026, 8, 26, tzinfo=UTC),
                "finished_at": datetime(2026, 8, 26, 1, tzinfo=UTC),
                "records_total_before": 2,
                "records_total_after": 3,
                "records_added": 1,
                "records_updated": 1,
            },
        )

        self.assertEqual(
            {key: payload["summary"][key] for key in (
                "models", "mapCapable", "approved", "successful",
                "installAttempts", "successfulInstalls", "successRate", "newThisSync",
            )},
            {
                "models": 3,
                "mapCapable": 1,
                "approved": 1,
                "successful": 2,
                "installAttempts": 4,
                "successfulInstalls": 2,
                "successRate": 50.0,
                "newThisSync": 1,
            },
        )
        self.assertNotIn("supported", payload["summary"])
        self.assertNotIn("tested", payload["summary"])
        self.assertEqual(payload["devices"][0]["installationStats"]["successRate"], 66.7)
        self.assertTrue(payload["devices"][2]["catalog"]["newInLatestSync"])
        self.assertIsNone(payload["devices"][1]["installationStats"]["lastSuccessfulAt"])
        self.assertFalse(payload["devices"][1]["mapCapable"])
        self.assertEqual(payload["devices"][1]["image"]["origin"], "fallback")
        self.assertEqual(payload["devices"][1]["image"]["status"], "FALLBACK")

    def test_null_map_capable_is_classified_from_the_native_prefix_list(self) -> None:
        payload = _admin_device_payload(
            [
                device_row(map_capable=None),
                device_row(
                    device_id="garmin-fenix-7-47",
                    model="fēnix 7",
                    canonical_model="fenix 7",
                    variant="47 mm",
                    map_capable=None,
                    support_status="NOT_EVALUATED",
                    attempted_install_count=0,
                    successful_install_count=0,
                    failed_install_count=0,
                    first_success=None,
                    last_success=None,
                    last_evidence=None,
                ),
                device_row(
                    device_id="garmin-unknown-watch",
                    model="Future Watch",
                    canonical_model="future watch",
                    map_capable=None,
                    support_status="NOT_EVALUATED",
                    attempted_install_count=0,
                    successful_install_count=0,
                    failed_install_count=0,
                    first_success=None,
                    last_success=None,
                    last_evidence=None,
                ),
            ],
            None,
        )
        self.assertIsNone(payload["devices"][0]["mapCapable"])
        self.assertIsNone(payload["devices"][1]["mapCapable"])
        self.assertTrue(payload["devices"][0]["observedMapCapability"])
        self.assertTrue(payload["devices"][1]["observedMapCapability"])
        self.assertIsNone(payload["devices"][2]["mapCapable"])
        self.assertEqual(payload["summary"]["mapCapable"], 0)
        self.assertTrue(all(device["installationAuthorization"] == "PENDING" for device in payload["devices"]))

    def test_fenix_8_51mm_has_independent_tested_evidence_status(self) -> None:
        payload = _admin_device_payload(
            [device_row(
                device_id="garmin-fenix-8-51-amoled",
                variant="51 mm, AMOLED",
                case_size_mm=51,
                support_status="NOT_EVALUATED",
                successful_install_count=1,
                attempted_install_count=1,
                failed_install_count=0,
            )],
            None,
        )
        device = payload["devices"][0]
        self.assertEqual(device["supportStatus"], "NOT_EVALUATED")
        self.assertEqual(device["evidenceStatus"], "TESTED")
        self.assertEqual(device["installationStats"]["successful"], 1)

    def test_successful_unknown_model_promotes_map_capability_for_exact_variant(self) -> None:
        payload = _admin_device_payload(
            [device_row(
                device_id="garmin-fenix-9-pro-inreach-51",
                model="fēnix 9 Pro · inReach",
                canonical_model="fenix 9 pro",
                variant="51 mm",
                map_capable=None,
                support_status="SUPPORTED",
                attempted_install_count=1,
                successful_install_count=1,
                failed_install_count=0,
            )],
            None,
        )
        device = payload["devices"][0]
        self.assertIsNone(device["mapCapable"])
        self.assertTrue(device["observedMapCapability"])
        self.assertEqual(device["installationAuthorization"], "PENDING")
        self.assertEqual(device["evidenceStatus"], "TESTED")
        self.assertTrue(device["publicCompatibility"]["eligible"])

    def test_public_compatibility_review_is_separate_and_exact(self) -> None:
        pending = _admin_device_payload([device_row()], None)["devices"][0]
        self.assertTrue(pending["publicCompatibility"]["eligible"])
        self.assertFalse(pending["publicCompatibility"]["published"])
        self.assertEqual(pending["publicCompatibility"]["reviewStatus"], "PENDING")

        published = _admin_device_payload(
            [device_row(
                public_review_status="APPROVED",
                public_statistics_enabled=True,
                public_display_name="fēnix 8 · 47 mm, AMOLED",
            )],
            None,
        )["devices"][0]
        self.assertTrue(published["publicCompatibility"]["published"])
        self.assertEqual(
            published["publicCompatibility"]["compatibilityIdentity"],
            "fēnix 8 · 47 mm AMOLED",
        )

        no_evidence = _admin_device_payload(
            [device_row(
                attempted_install_count=0,
                successful_install_count=0,
                failed_install_count=0,
                first_success=None,
                last_success=None,
                last_evidence=None,
                public_compatibility_identity=None,
            )],
            None,
        )["devices"][0]
        self.assertFalse(no_evidence["publicCompatibility"]["eligible"])
        self.assertFalse(no_evidence["publicCompatibility"]["published"])
        self.assertFalse(no_evidence["publicCompatibility"]["webEvidence"])

    def test_web_installer_successes_alone_make_a_model_publishable(self) -> None:
        # Owner decision 2026-12-05 (Edge Explore 2): no app identity, web successes only.
        web_only = dict(
            device_id="garmin-edge-explore-2", model="Edge Explore 2", canonical_model="Edge Explore 2",
            family_canonical_name="edge", family_name="Edge", variant=None,
            attempted_install_count=0, successful_install_count=0, failed_install_count=0,
            first_success=None, last_success=None, last_evidence=None,
            public_compatibility_identity=None, public_review_status=None,
            public_statistics_enabled=False,
            web_attempted_install_count=2, web_successful_install_count=2,
        )
        pending = _admin_device_payload([device_row(**web_only)], None)["devices"][0]
        self.assertTrue(pending["publicCompatibility"]["eligible"])
        self.assertTrue(pending["publicCompatibility"]["webEvidence"])
        self.assertFalse(pending["publicCompatibility"]["published"])
        self.assertIsNone(pending["publicCompatibility"]["compatibilityIdentity"])
        # Evidence status stays app-only.
        self.assertEqual(pending["evidenceStatus"], "TESTING")
        detail = device_detail_page(pending, {"username": "operator"}, "csrf").decode()
        self.assertIn("<dt>Public compatibility</dt><dd>Not shown.</dd>", detail)
        self.assertIn("value='PUBLISH'", detail)

        published = _admin_device_payload([device_row(
            **web_only, device_review_status="APPROVED", device_public_statistics_enabled=True,
        )], None)["devices"][0]
        self.assertTrue(published["publicCompatibility"]["published"])
        self.assertEqual(published["publicCompatibility"]["reviewStatus"], "APPROVED")
        self.assertIn("value='UNPUBLISH'", device_detail_page(published, {"username": "operator"}, "csrf").decode())

        # Published before its first app install: a later app identity stays published.
        later_app = _admin_device_payload([device_row(
            **{**web_only, "public_compatibility_identity": "Edge Explore 2", "public_review_status": "PENDING"},
            device_review_status="APPROVED", device_public_statistics_enabled=True,
        )], None)["devices"][0]
        self.assertTrue(later_app["publicCompatibility"]["published"])

    def test_publication_review_filter_includes_web_only_models(self) -> None:
        body = devices_page([device_row()], None, {"username": "operator"}, "csrf").decode()
        self.assertIn("|| device.publicCompatibility?.webEvidence)", body)

    def test_official_model_photo_precedes_controlled_generic_fallback(self):
        source = "https://res.garmin.com/en/products/010-02809-01/v/cf-lg.jpg"
        row = device_row(asset_status="AVAILABLE", asset_scope="GENERIC",
                         asset_url="https://api.terento.app/assets/devices/generic.png",
                         source_image_url=source)
        image = _admin_device_payload([row], None)["devices"][0]["image"]
        self.assertEqual(image["url"], source)
        self.assertEqual(image["origin"], "garmin-source")

    def test_garmin_source_image_is_used_when_controlled_asset_is_missing(self) -> None:
        source = "https://res.garmin.com/en/products/010-02905-10/v/cf-lg.jpg"
        payload = _admin_device_payload(
            [
                device_row(
                    asset_status="MISSING",
                    asset_url=None,
                    source_image_url=source,
                )
            ],
            None,
        )
        self.assertEqual(payload["devices"][0]["asset"]["status"], "MISSING")
        self.assertEqual(payload["devices"][0]["sourceAsset"]["url"], source)
        self.assertEqual(payload["devices"][0]["image"]["origin"], "garmin-source")
        self.assertEqual(payload["devices"][0]["image"]["url"], source)
        body = devices_page(
            [device_row(asset_status="MISSING", asset_url=None, source_image_url=source)],
            None,
            {"username": "operator"},
            "csrf",
        ).decode()
        self.assertIn(source, body)
        self.assertIn("device-thumb", body)

    def test_controlled_asset_wins_over_garmin_source_image(self) -> None:
        payload = _admin_device_payload(
            [
                device_row(
                    asset_status="AVAILABLE",
                    asset_url="https://api.terento.app/assets/devices/garmin/fenix-8-47-amoled.webp",
                    source_image_url="https://res.garmin.com/en/products/010-02904-10/g/cf-lg.jpg",
                )
            ],
            None,
        )
        self.assertEqual(payload["devices"][0]["image"]["origin"], "controlled")
        self.assertTrue(
            payload["devices"][0]["image"]["url"].startswith(
                "https://api.terento.app/assets/devices/"
            )
        )

    def test_missing_image_uses_neutral_fallback(self) -> None:
        payload = _admin_device_payload(
            [device_row(asset_status="MISSING", asset_url=None, source_image_url=None)],
            None,
        )
        image = payload["devices"][0]["image"]
        self.assertEqual(image["origin"], "fallback")
        self.assertEqual(image["status"], "FALLBACK")
        self.assertEqual(image["source"]["type"], "GENERIC_FALLBACK")
        self.assertTrue(image["url"].startswith("https://terento.app/assets/generic-garmin-watch.png?"))
        self.assertIn("v=20260826-1", image["url"])

    def test_historical_sync_without_counts_is_not_presented_as_zero(self):
        payload = _admin_device_payload(
            [device_row(first_seen_collection_run_id=None)],
            {
                "id": 3,
                "status": "SUCCEEDED",
                "started_at": datetime(2026, 8, 1, tzinfo=UTC),
                "finished_at": datetime(2026, 8, 1, 1, tzinfo=UTC),
                "records_total_before": None,
                "records_total_after": None,
                "records_added": None,
                "records_updated": None,
            },
        )

        self.assertIsNone(payload["summary"]["newThisSync"])
        self.assertIsNone(payload["sync"]["recordsAdded"])
        body = devices_page(
            [device_row(first_seen_collection_run_id=None)],
            {
                "id": 3,
                "status": "SUCCEEDED",
                "started_at": datetime(2026, 8, 1, tzinfo=UTC),
                "finished_at": datetime(2026, 8, 1, 1, tzinfo=UTC),
                "records_total_before": None,
                "records_total_after": None,
                "records_added": None,
                "records_updated": None,
            },
            {"username": "operator"},
            "csrf",
        ).decode()
        self.assertIn("Counts unavailable for this historical run", body)

    def test_sync_summary_distinguishes_completed_success_from_no_success(self):
        completed = devices_page(
            [device_row()],
            {
                "id": 42,
                "status": "SUCCEEDED",
                "completed_at": "2026-09-25T12:00:00Z",
                "records_added": 1,
                "records_updated": 4,
            },
            {"username": "operator"},
            "csrf",
        ).decode()
        self.assertIn("data-admin-timestamp='2026-09-25T12:00:00+00:00'", completed)
        self.assertIn("1 new", completed)
        self.assertIn("4 updated", completed)
        self.assertIn("Succeeded", completed)
        self.assertNotIn("No successful sync recorded", completed)

        no_success = devices_page(
            [device_row()], None, {"username": "operator"}, "csrf",
        ).decode()
        self.assertIn("No successful sync recorded", no_success)

    def test_page_has_required_filters_shared_detail_link_and_neutral_image_fallback(self):
        body = devices_page(
            [device_row()],
            None,
            {"username": "operator"},
            "csrf",
        ).decode()
        for value in (
            "Devices", "<h1>Devices</h1>",
            "Search devices", "All families", "All maps", "Maps: Yes", "Maps: No",
            "Maps: Unknown", "Approved", "Blocked", "Pending", "Last success",
            "admin-timezone",
            "Automatic (browser)", "data-admin-timestamp", "TerentoAdminTime",
            "data-device-sort=\"model\"", "data-device-sort=\"variant\"", "data-device-sort=\"maps\"",
            "data-device-sort=\"authorization\"", "data-device-sort=\"status\"",
            "data-device-sort=\"attempts\"", "data-device-sort=\"success\"", "data-device-sort=\"evidence\"",
            "aria-sort=\"ascending\"", "/admin/devices/garmin-fenix-8-47-amoled?from=devices",
            'id="device-map"><option value="yes" selected', "results",
            # Same filter bar and tiles as Installations (owner decision 2026-10-06).
            "data-device-map-filter='yes' aria-pressed='true'>Maps: Yes", "data-device-map-filter='all'",
            "admin-card installation-kpis device-summary-strip",
            # The rate is a separate, half-size part on the count's line on phones,
            # where Covered spans two columns (owner 2026-10-07).
            "data-stat='covered'>1/1 <span class='admin-metric-rate'>(100%)</span>",
            "class='page-meta device-summary-sync'><strong>Last sync</strong>",
        ):
            self.assertIn(value, body)
        for value in (
            "position:sticky",
            "--admin-control-height", "--admin-focus-ring", "--admin-placeholder",
            "table-layout:fixed", "overflow-y:visible",
            ".device-summary-strip>.admin-metric-row>.admin-metric:has([data-stat='covered']){grid-column:span 2}",
            ".device-summary-strip [data-stat='covered'] .admin-metric-rate{font-size:.5em}",
        ):
            self.assertIn(value, ADMIN_STYLES)
        table_header = body[body.index("<thead>"):body.index("</thead>")]
        header_positions = [table_header.index(value) for value in (
            "data-device-sort=\"model\"", "data-device-sort=\"variant\"", "data-device-sort=\"maps\"",
            "data-device-sort=\"authorization\"", "data-device-sort=\"status\"",
            "data-device-sort=\"attempts\"", "data-device-sort=\"success\"", "data-device-sort=\"evidence\"",
        )]
        self.assertEqual(header_positions, sorted(header_positions))
        self.assertNotIn("Garmin devices", body)
        self.assertNotIn("device-metrics", body)
        self.assertNotIn("catalog-sync", body)
        self.assertNotIn(">Auth.<", body)
        self.assertNotIn("src='None'", body)
        self.assertIn("generic-garmin-watch.png", body)
        self.assertIn("Evidence", body)
        self.assertIn('<span class="sr-only">Filter by family</span>', body)
        self.assertNotIn(".filter-bar label>.sr-only{position:static", ADMIN_STYLES)
        self.assertIn("title=\"Install policy\"", body)
        self.assertNotIn("Support decision", body)
        self.assertNotIn("Evidence status", body)
        self.assertNotIn("id=\"device-sort\"", body)
        self.assertIn("statusOrder = {unavailable: 0, TESTING: 1, TESTED: 2, SUPPORTED: 3, VERIFIED: 4}", body)
        self.assertIn('class="filter-bar admin-filter-bar device-filter-bar"', body)
        self.assertIn('id="device-more-filters"', body)
        self.assertIn('class="admin-table"', body)
        self.assertIn("formatToParts", body)
        self.assertIn("${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}", body)
        self.assertNotIn("timeZoneName: 'short'", body)
        self.assertIn("white-space:nowrap;cursor:pointer", ADMIN_STYLES)
        self.assertIn("[device.id, device.model", body)
        self.assertIn("let sortKey = 'model'", body)
        self.assertIn("let sortDirection = 'ascending'", body)
        self.assertIn("sortDirection === 'ascending' ? 'descending' : 'ascending'", body)
        self.assertIn("attempts: Number(device.installationStats.attempts || 0)", body)
        self.assertIn("success: Number(device.installationStats.successful || 0)", body)
        self.assertIn("Date.parse(device.installationStats.lastSuccessfulAt)", body)
        self.assertNotIn("Date.parse(device.installationStats.lastEvidenceAt)", body)
        self.assertIn("mapOrder = {unknown: 0, no: 1, yes: 2}", body)
        self.assertIn("authorizationOrder = {PENDING: 0, BLOCKED: 1, APPROVED: 2}", body)
        self.assertIn("if (aValue === null || aValue === undefined || aValue === '')", body)
        self.assertIn('th[aria-sort="ascending"] .device-sort-button', ADMIN_STYLES)
        self.assertIn('th[aria-sort="descending"] .device-sort-button', ADMIN_STYLES)
        self.assertIn('class="device-sticky-header"', body)
        self.assertIn("stickyHeaderTable.style.transform = `translateX(${-tableScroll.scrollLeft}px)`", body)
        self.assertIn("tableScroll?.addEventListener('scroll', syncStickyHeader", body)
        self.assertIn(".device-table-wrap thead{display:none}", ADMIN_STYLES)
        columns = (
            '<colgroup class="device-table-columns">'
            '<col class="device-column-model"><col class="device-column-variant">'
            '<col class="device-column-maps"><col class="device-column-authorization">'
            '<col class="device-column-status"><col class="device-column-attempts">'
            '<col class="device-column-successful"><col class="device-column-last-success">'
            '</colgroup>'
        )
        self.assertEqual(body.count(columns), 2)
        for column, width in (
            ("model", 20), ("variant", 16), ("maps", 9), ("authorization", 14),
            ("status", 11), ("attempts", 9), ("successful", 10), ("last-success", 11),
        ):
            self.assertIn(f".device-column-{column}{{width:{width}%}}", ADMIN_STYLES)
        self.assertIn("white-space:nowrap;text-transform:uppercase", ADMIN_STYLES)
        self.assertIn("opacity:.2", ADMIN_STYLES)
        self.assertNotIn("<dialog id='device-dialog'", body)
        self.assertIn("parameters.has(key) ? parameters.get(key) : saved[key]", body)
        # A plain visit opens at Maps: Yes; only an explicit ?maps= link (or the
        # current URL on reload) selects another Maps quick filter or New view.
        self.assertNotIn("restoreSelect(map,", body)
        self.assertIn("parameters.get('maps')) ? parameters.get('maps') : 'yes'", body)
        self.assertIn("showNew = parameters.get('new') === '1';", body)
        self.assertNotIn("saved.new", body)
        self.assertIn("if (showNew) return device.catalog?.newInLatestSync === true", body)
        self.assertIn("map.value = 'all'", body)

        payload = _admin_device_payload([device_row()], None)
        detail = device_detail_page(
            payload["devices"][0], {"username": "operator"}, "csrf",
            operations=[{
                "operation_key": "install-1",
                "canonical_device_model_id": "garmin-fenix-8-47-amoled",
                "occurred_at": "2026-08-25T16:04:00+00:00",
                "phase_outcome": "FAILED",
                "write_started": True,
                "failure_stage": "write",
                "failure_code": "SEND_OBJECT_FAILED",
                "region": "DEU+",
                "linked_github_issue": "#32",
            }],
        ).decode()
        for value in (
            "Installation history", "Administration", "Device information",
            "Technical details", "Install policy", "Public compatibility",
            "Open problems", "Prepare GitHub issue",
            "Copy issue report", "Copy diagnostic ID", "Copy technical report",
            "/admin/devices/authorization", "/admin/devices/public-compatibility",
        ):
            self.assertIn(value, detail)
        self.assertNotIn("Change history", detail)
        self.assertNotIn("Catalog Maps:", detail)
        self.assertNotIn("Observed map capability:", detail)
        self.assertIn("<strong>Maps</strong>", detail)
        self.assertIn(">Yes</span>", detail)
        self.assertNotIn("id='diagnostic-history-pagination'", detail)
        administration = detail.split(
            "<details class='model-page-section model-administration admin-disclosure'>", 1,
        )[1].split("</details>", 1)[0]
        self.assertNotIn(" open", administration.split(">", 1)[0])
        self.assertEqual(administration.count("<article class='administration-card'>"), 1)
        self.assertIn("<dt>Public compatibility</dt><dd>Not shown.</dd>", administration)
        # Not publishable: no successful install from the app or the web installer.
        no_app = dict(payload["devices"][0])
        no_app["publicCompatibility"] = {**no_app["publicCompatibility"], "compatibilityIdentity": None,
                                         "eligible": False, "published": False}
        no_app_detail = device_detail_page(no_app, {"username": "operator"}, "csrf").decode()
        self.assertIn("<dt>Public compatibility</dt><dd>Not shown · no successful installs</dd>", no_app_detail)
        # No optional note fields (owner decision 2026-10-06).
        self.assertNotIn("name='note'", administration)

    def test_device_history_renders_pagination_only_for_multiple_pages(self):
        device = _admin_device_payload([device_row()], None)["devices"][0]
        operations = [
            {
                "operation_key": f"install-{index}",
                "canonical_device_model_id": device["id"],
                "occurred_at": f"2026-08-{index + 1:02d}T16:04:00+00:00",
                "phase_outcome": "SUCCEEDED",
                "region": "DEU+",
            }
            for index in range(26)
        ]

        one_page = device_detail_page(
            device, {"username": "operator"}, "csrf", operations=operations[:25],
        ).decode()
        multiple_pages = device_detail_page(
            device, {"username": "operator"}, "csrf", operations=operations,
        ).decode()

        self.assertNotIn("id='diagnostic-history-pagination'", one_page)
        self.assertIn("id='diagnostic-history-pagination'", multiple_pages)
        self.assertIn("Showing 1–25 of 26 · page 1 of 2", multiple_pages)
        self.assertIn("data-history-page='next'>Next", multiple_pages)

    def test_narrow_sticky_header_and_body_share_canonical_column_geometry(self):
        body = devices_page(
            [device_row(model="A long Garmin model name", first_seen_collection_run_id=8,
                        last_seen_collection_run_id=8)],
            {"id": 8}, {"username": "operator"}, "csrf",
        ).decode()
        columns = (
            '<colgroup class="device-table-columns">'
            '<col class="device-column-model"><col class="device-column-variant">'
            '<col class="device-column-maps"><col class="device-column-authorization">'
            '<col class="device-column-status"><col class="device-column-attempts">'
            '<col class="device-column-successful"><col class="device-column-last-success">'
            '</colgroup>'
        )
        self.assertEqual(body.count(columns), 2)
        self.assertIn("table-layout:fixed", ADMIN_STYLES)
        self.assertIn(
            "@media(max-width:760px){.filter-bar .device-mobile-sort{display:block}",
            ADMIN_STYLES,
        )
        self.assertIn("stickyHeaderTable.style.transform = `translateX(${-tableScroll.scrollLeft}px)`", body)
        self.assertIn("tableScroll?.addEventListener('scroll', syncStickyHeader", body)
        self.assertIn("white-space:nowrap;text-transform:uppercase", ADMIN_STYLES)

    def test_device_variant_display_normalizes_case_size_without_mutating_input(self):
        row = device_row(variant="51mm, AMOLED", case_size_mm=51)
        body = devices_page([row], None, {"username": "operator"}, "csrf").decode()
        self.assertIn("51 mm, AMOLED", body)
        self.assertNotIn("51mm, AMOLED", body)
        self.assertEqual(row["variant"], "51mm, AMOLED")


if __name__ == "__main__":
    unittest.main()
