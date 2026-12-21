"""App first-run funnel telemetry (F-01): validation, storage, retention and read model."""
import json
import threading
import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator

from pglite_support import PGliteTestCase
from terento_catalog.app_funnel import (
    ALLOWED_FUNNEL_KEYS, FUNNEL_CATALOG_FAILURE_REASONS, FUNNEL_HOLDER_KINDS, FUNNEL_MEASUREMENT_FIELDS,
    FUNNEL_OUTCOMES, FUNNEL_USB_INTERFACE_CLASSES, FunnelValidationError, release_version_order,
    validate_funnel_event,
)
from terento_catalog.failure_context import CONFLICTING_APPS
from terento_catalog.http_api import CatalogService, _funnel_trend, make_handler

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"
SCHEMA = Draft202012Validator(json.loads((CONTRACTS / "app-funnel-event.schema.json").read_text()))


def fixture(name="app-funnel-event.valid"):
    return json.loads((CONTRACTS / "fixtures" / f"{name}.json").read_text())


def funnel(**changes):
    body = {
        "schemaVersion": 1, "id": str(uuid4()), "sessionId": str(uuid4()),
        "occurredAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "appBuild": "41", "releaseLabel": "1.0.0-beta.19", "stage": "DEVICE_CONNECT", "outcome": "CONNECTED",
    }
    body.update(changes)
    return {key: value for key, value in body.items() if value is not ...}


class ValidationMatrixTests(unittest.TestCase):
    def assert_valid(self, body):
        SCHEMA.validate(body)
        return validate_funnel_event(json.dumps(body).encode())

    def assert_invalid(self, body, code):
        self.assertFalse(SCHEMA.is_valid(body), body)
        with self.assertRaises(FunnelValidationError) as raised:
            validate_funnel_event(json.dumps(body).encode())
        self.assertEqual(str(raised.exception), code)

    def test_schema_allowlist_matches_the_server(self):
        self.assertEqual(set(SCHEMA.schema["properties"]), ALLOWED_FUNNEL_KEYS)
        for name in ("app-funnel-event.valid", "app-funnel-event.valid-catalog-partial", "app-funnel-event.valid-device-timeout",
                     "app-funnel-event.valid-device-busy", "app-funnel-event.valid-device-not-mtp",
                     "app-funnel-event.valid-catalog-fallback"):
            self.assert_valid(fixture(name))
        self.assert_invalid(fixture("app-funnel-event.invalid-measurement-placement"), "unexpected_usbProductId")

    def test_every_stage_outcome_pair_and_only_those(self):
        for stage, outcomes in FUNNEL_OUTCOMES.items():
            for outcome in outcomes:
                event = self.assert_valid(funnel(stage=stage, outcome=outcome))
                self.assertEqual((event["stage"], event["outcome"]), (stage, outcome))
        self.assert_invalid(funnel(stage="CATALOG", outcome="CONNECTED"), "invalid_outcome")
        self.assert_invalid(funnel(stage="INSTALL", outcome="OTHER"), "invalid_stage")

    def test_field_rules(self):
        self.assertEqual(self.assert_valid(funnel(stage="AUTHORIZATION", outcome="AMBIGUOUS", baseModel="fenix 8"))["baseModel"], "fenix 8")
        self.assertEqual(self.assert_valid(funnel(baseModel="Forerunner 965"))["baseModel"], "Forerunner 965")
        self.assertEqual(self.assert_valid(funnel(stage="CATALOG", outcome="REMOTE_PARTIAL", droppedPackageCount=0))["droppedPackageCount"], 0)
        self.assertIsNone(validate_funnel_event(json.dumps(funnel(baseModel=None)).encode())["baseModel"])
        for body, code in (
            (funnel(serialNumber="1"), "unknown_fields"),
            (funnel(sessionId=...), "missing_fields"),
            (funnel(schemaVersion=True), "unsupported_schema"),
            (funnel(schemaVersion=2), "unsupported_schema"),
            (funnel(id="-" * 36), "invalid_id"),
            (funnel(sessionId="not-a-uuid"), "invalid_sessionId"),
            (funnel(occurredAt="2026-10-05T12:00:00+02:00"), "invalid_occurredAt"),
            (funnel(occurredAt="2026-10-05T12:00:00"), "invalid_occurredAt"),
            (funnel(appBuild=""), "invalid_appBuild"),
            (funnel(releaseLabel="development"), "invalid_releaseLabel"),
            (funnel(stage="DEVICE_CONNECT", outcome="BUSY", baseModel="fenix 8"), "unexpected_baseModel"),
            (funnel(stage="CATALOG", outcome="REMOTE", baseModel="fenix 8"), "unexpected_baseModel"),
            (funnel(baseModel="x" * 81), "invalid_baseModel"),
            (funnel(stage="CATALOG", outcome="REMOTE", droppedPackageCount=1), "unexpected_droppedPackageCount"),
            (funnel(stage="CATALOG", outcome="REMOTE_PARTIAL", droppedPackageCount=-1), "invalid_droppedPackageCount"),
            (funnel(stage="CATALOG", outcome="REMOTE_PARTIAL", droppedPackageCount=True), "invalid_droppedPackageCount"),
        ):
            with self.subTest(code=code, body=body):
                self.assert_invalid(body, code)
        with self.assertRaises(FunnelValidationError):
            validate_funnel_event(json.dumps(funnel(baseModel="/Users/someone")).encode())
        with self.assertRaises(FunnelValidationError) as raised:
            validate_funnel_event(json.dumps(funnel(appBuild="x" * 5000)).encode())
        self.assertEqual(str(raised.exception), "payload_size")

    def test_measurement_fields_are_closed_sets_bound_to_one_outcome(self):
        busy = dict(stage="DEVICE_CONNECT", outcome="BUSY")
        not_mtp = dict(stage="DEVICE_CONNECT", outcome="NOT_MTP_MODE")
        fallback = dict(stage="CATALOG", outcome="BUNDLED_FALLBACK")
        properties = SCHEMA.schema["properties"]
        # The schema repeats the server's closed sets exactly.
        self.assertEqual(properties["conflictingApps"]["items"]["enum"], list(CONFLICTING_APPS))
        self.assertEqual(properties["holderKind"]["enum"], [*FUNNEL_HOLDER_KINDS, None])
        self.assertEqual(properties["usbInterfaceClass"]["enum"], [*FUNNEL_USB_INTERFACE_CLASSES, None])
        self.assertEqual(properties["catalogFailureReason"]["enum"], [*FUNNEL_CATALOG_FAILURE_REASONS, None])
        for apps in ([], ["garmin_express"], ["openmtp", "garmin_express_service"], list(CONFLICTING_APPS)):
            # Stored in the closed list's order, whatever order was sent.
            self.assertEqual(self.assert_valid(funnel(**busy, conflictingApps=apps))["conflictingApps"],
                             [app for app in CONFLICTING_APPS if app in apps])
        for kind in FUNNEL_HOLDER_KINDS:
            self.assertEqual(self.assert_valid(funnel(**busy, holderKind=kind))["holderKind"], kind)
        for product in (0, 3, 0x51B8, 65535):
            self.assertEqual(self.assert_valid(funnel(**not_mtp, usbProductId=product))["usbProductId"], product)
        for interface in FUNNEL_USB_INTERFACE_CLASSES:
            self.assertEqual(
                self.assert_valid(funnel(**not_mtp, usbInterfaceClass=interface))["usbInterfaceClass"], interface)
        for reason in FUNNEL_CATALOG_FAILURE_REASONS:
            self.assertEqual(
                self.assert_valid(funnel(**fallback, catalogFailureReason=reason))["catalogFailureReason"], reason)
        both = self.assert_valid(funnel(**busy, conflictingApps=["macdroid"], holderKind="candidate_running"))
        self.assertEqual((both["conflictingApps"], both["holderKind"]), (["macdroid"], "candidate_running"))
        # Absent and null mean "not reported"; an event without them is unchanged.
        plain = validate_funnel_event(json.dumps(funnel(**busy, conflictingApps=None, holderKind=None)).encode())
        self.assertEqual({field: plain[field] for field in FUNNEL_MEASUREMENT_FIELDS}, dict.fromkeys(FUNNEL_MEASUREMENT_FIELDS))
        # Every field is rejected with every other stage/outcome pair.
        sample = {"conflictingApps": [], "holderKind": "none", "usbProductId": 3,
                  "usbInterfaceClass": "mass_storage_08", "catalogFailureReason": "unavailable"}
        for field, (field_stage, field_outcome, _) in FUNNEL_MEASUREMENT_FIELDS.items():
            for stage, outcomes in FUNNEL_OUTCOMES.items():
                for outcome in outcomes:
                    if (stage, outcome) != (field_stage, field_outcome):
                        with self.subTest(field=field, stage=stage, outcome=outcome):
                            self.assert_invalid(funnel(stage=stage, outcome=outcome, **{field: sample[field]}),
                                                f"unexpected_{field}")
        for body, code in (
            (funnel(**busy, conflictingApps="garmin_express"), "invalid_conflictingApps"),
            (funnel(**busy, conflictingApps=["Garmin Express"]), "invalid_conflictingApps"),
            (funnel(**busy, conflictingApps=["/Applications/Garmin Express.app"]), "invalid_conflictingApps"),
            (funnel(**busy, conflictingApps=["com.garmin.express"]), "invalid_conflictingApps"),
            (funnel(**busy, conflictingApps=[{"name": "x"}]), "invalid_conflictingApps"),
            (funnel(**busy, conflictingApps=[True]), "invalid_conflictingApps"),
            (funnel(**busy, conflictingApps=["openmtp", "openmtp"]), "invalid_conflictingApps"),
            (funnel(**busy, conflictingApps=list(CONFLICTING_APPS) + ["openmtp"]), "invalid_conflictingApps"),
            (funnel(**busy, holderKind="Garmin Express"), "invalid_holderKind"),
            (funnel(**busy, holderKind=1), "invalid_holderKind"),
            (funnel(**busy, holderKind=["none"]), "invalid_holderKind"),
            (funnel(**not_mtp, usbProductId=-1), "invalid_usbProductId"),
            (funnel(**not_mtp, usbProductId=65536), "invalid_usbProductId"),
            (funnel(**not_mtp, usbProductId=True), "invalid_usbProductId"),
            (funnel(**not_mtp, usbProductId="0003"), "invalid_usbProductId"),
            (funnel(**not_mtp, usbProductId=3.5), "invalid_usbProductId"),
            (funnel(**not_mtp, usbInterfaceClass="08"), "invalid_usbInterfaceClass"),
            (funnel(**not_mtp, usbInterfaceClass=8), "invalid_usbInterfaceClass"),
            (funnel(**fallback, catalogFailureReason="timeout of https://api.terento.app"), "invalid_catalogFailureReason"),
            (funnel(**fallback, catalogFailureReason=False), "invalid_catalogFailureReason"),
            # Identifiers and device facts stay unknown fields.
            (funnel(**not_mtp, usbVendorId=0x091E), "unknown_fields"),
            (funnel(**not_mtp, usbSerialNumber="3996123456"), "unknown_fields"),
            (funnel(**busy, holderName="Garmin Express"), "unknown_fields"),
            (funnel(**busy, holderBundleId="com.garmin.express"), "unknown_fields"),
        ):
            with self.subTest(code=code, body=body):
                self.assert_invalid(body, code)

    def test_local_label_is_classified(self):
        self.assertTrue(validate_funnel_event(json.dumps(funnel(releaseLabel="1.0.0-beta.19-local")).encode())["isLocalTest"])
        self.assertFalse(validate_funnel_event(json.dumps(funnel()).encode())["isLocalTest"])

    def test_versions_sort_by_semver_precedence(self):
        versions = ["1.3.0", "1.10.0", "1.3.1", "1.3.1-rc.2", "1.3.1-rc.10", "1.3.1-beta", "1.3.1-rc", "0.9.0"]
        self.assertEqual(sorted(versions, key=release_version_order, reverse=True), [
            "1.10.0", "1.3.1", "1.3.1-rc.10", "1.3.1-rc.2", "1.3.1-rc", "1.3.1-beta", "1.3.0", "0.9.0",
        ])


class WaitingModelCatalogStatusTests(unittest.TestCase):
    def test_status_explains_pending_from_the_current_policy_without_family_matching(self):
        def row(device_id, model, map_capable, active=True):
            return {"device_id": device_id, "manufacturer": "Garmin", "model": model, "canonical_model": model,
                    "active": active, "map_capable": map_capable}

        class PolicyDatabase:
            def installation_policy_snapshot(self):
                return [
                    row("garmin-fenix-6x-51", "fēnix 6X", True),
                    row("garmin-venu-x1", "Venu X1", None),
                    row("garmin-a-47", "Instinct 9", True), row("garmin-a-51", "Instinct 9 51 mm", False),
                    row("garmin-fr-70", "Forerunner 70", False),
                    row("garmin-old", "Old Watch", True, active=False),
                ], datetime(2026, 10, 9, tzinfo=timezone.utc)

        service = CatalogService(PolicyDatabase())
        models = [{"baseModel": name, "outcome": "PENDING", "sessionCount": 1} for name in (
            "fenix 6x pro", "fenix 6x asia", "fēnix 6X", "Venu X1", "instinct 9", "forerunner 70", "old watch")]
        statuses = [item["catalogStatus"] for item in service._funnel_model_catalog_status(models)]
        self.assertEqual(statuses, ["NOT_IN_CATALOG", "NOT_IN_CATALOG", "APPROVED_NOW", "MAPS_UNKNOWN",
                                    "MIXED", "NO_MAPS", "WITHDRAWN"])
        self.assertEqual(service._funnel_model_catalog_status([]), [])

        class BrokenDatabase:
            def installation_policy_snapshot(self):
                raise RuntimeError("down")

        with self.assertLogs("terento_catalog.http_api", level="ERROR"):
            broken = CatalogService(BrokenDatabase())._funnel_model_catalog_status(models[:1])
        self.assertEqual(broken[0]["catalogStatus"], "UNAVAILABLE")


class FunnelStorageTests(PGliteTestCase):
    def store(self, **changes):
        return self.db.insert_app_funnel_event(validate_funnel_event(json.dumps(funnel(**changes)).encode()))

    def test_idempotent_insert_and_read_model_counts_distinct_sessions(self):
        session_a, session_b, session_c = (str(uuid4()) for _ in range(3))
        event_id = str(uuid4())
        self.assertTrue(self.store(id=event_id, sessionId=session_a))
        self.assertFalse(self.store(id=event_id, sessionId=session_a))
        self.store(sessionId=session_b)
        self.store(sessionId=session_a, stage="AUTHORIZATION", outcome="PENDING", baseModel="Forerunner 965")
        self.store(sessionId=session_b, stage="AUTHORIZATION", outcome="PENDING", baseModel="Forerunner 965")
        self.store(sessionId=session_c, stage="AUTHORIZATION", outcome="UNKNOWN_MODEL", baseModel="Venu X1")
        self.store(sessionId=session_c, stage="AUTHORIZATION", outcome="APPROVED", baseModel="fenix 8")
        # Local builds are stored but excluded from statistics.
        self.store(sessionId=str(uuid4()), releaseLabel="1.0.0-beta.19-local", stage="CATALOG", outcome="BUNDLED_FALLBACK")
        self.assertEqual(self.sql("SELECT count(*) AS n FROM app_funnel_event")[0]["n"], 7)
        summary = self.db.app_funnel_summary(None)
        counts = {(row["stage"], row["outcome"]): row["sessionCount"] for row in summary["stages"]}
        self.assertEqual(summary["sessionCount"], 3)
        self.assertEqual(counts[("DEVICE_CONNECT", "CONNECTED")], 2)
        self.assertEqual(counts[("AUTHORIZATION", "PENDING")], 2)
        self.assertNotIn(("CATALOG", "BUNDLED_FALLBACK"), counts)
        self.assertEqual(summary["modelsNeedingReview"], [
            {"baseModel": "Forerunner 965", "outcome": "PENDING", "sessionCount": 2},
            {"baseModel": "Venu X1", "outcome": "UNKNOWN_MODEL", "sessionCount": 1},
        ])

    def test_reconnect_wait_outcomes_are_stored_and_counted(self):
        session = str(uuid4())
        for outcome in ("SHOWN", "TIMED_OUT", "SHOWN"):
            self.store(sessionId=session, stage="RECONNECT_WAIT", outcome=outcome)
        self.store(sessionId=str(uuid4()), stage="RECONNECT_WAIT", outcome="RESUMED")
        counts = {(row["stage"], row["outcome"]): row["sessionCount"]
                  for row in self.db.app_funnel_summary(None)["stages"]}
        self.assertEqual(counts[("RECONNECT_WAIT", "SHOWN")], 1)
        self.assertEqual(counts[("RECONNECT_WAIT", "TIMED_OUT")], 1)
        self.assertEqual(counts[("RECONNECT_WAIT", "RESUMED")], 1)
        # The database repeats the stage/outcome and placement rules.
        with self.assertRaises(Exception):
            self.sql("INSERT INTO app_funnel_event (event_id, session_id, occurred_at, app_build, release_label,"
                     " stage, outcome) VALUES (%s, %s, now(), '50', '1.2.3', 'RECONNECT_WAIT', 'CONNECTED')",
                     (str(uuid4()), str(uuid4())))

    def test_measurement_fields_are_stored_and_the_database_repeats_their_rules(self):
        busy, not_mtp, fallback, plain = (str(uuid4()) for _ in range(4))
        self.store(id=busy, stage="DEVICE_CONNECT", outcome="BUSY",
                   conflictingApps=["openmtp", "garmin_express"], holderKind="candidate_running")
        self.store(id=not_mtp, stage="DEVICE_CONNECT", outcome="NOT_MTP_MODE",
                   usbProductId=3, usbInterfaceClass="mass_storage_08")
        self.store(id=fallback, stage="CATALOG", outcome="BUNDLED_FALLBACK", catalogFailureReason="unavailable")
        self.store(id=plain, stage="DEVICE_CONNECT", outcome="BUSY")
        rows = {str(row["event_id"]): row for row in self.sql(
            "SELECT event_id, conflicting_apps, holder_kind, usb_product_id, usb_interface_class,"
            " catalog_failure_reason FROM app_funnel_event")}
        self.assertEqual(rows[busy]["conflicting_apps"], ["garmin_express", "openmtp"])
        self.assertEqual(rows[busy]["holder_kind"], "candidate_running")
        self.assertEqual((rows[not_mtp]["usb_product_id"], rows[not_mtp]["usb_interface_class"]), (3, "mass_storage_08"))
        self.assertEqual(rows[fallback]["catalog_failure_reason"], "unavailable")
        # An event without the fields keeps NULL (not reported), like every older row.
        self.assertEqual(
            [rows[plain][column] for column in ("conflicting_apps", "holder_kind", "usb_product_id",
                                                "usb_interface_class", "catalog_failure_reason")], [None] * 5)
        insert = ("INSERT INTO app_funnel_event (event_id, session_id, occurred_at, app_build, release_label,"
                  " stage, outcome, {column}) VALUES (%s, %s, now(), '52', '1.4.0', %s, %s, {value})")
        for column, value, stage, outcome in (
            # Wrong stage/outcome for the field.
            ("conflicting_apps", "'[]'::jsonb", "DEVICE_CONNECT", "NOT_MTP_MODE"),
            ("holder_kind", "'none'", "DEVICE_CONNECT", "CONNECTED"),
            ("usb_product_id", "3", "DEVICE_CONNECT", "BUSY"),
            ("usb_interface_class", "'mixed'", "CATALOG", "BUNDLED_FALLBACK"),
            ("catalog_failure_reason", "'unavailable'", "CATALOG", "REMOTE"),
            # A value outside the closed set.
            ("conflicting_apps", "'[\"Garmin Express\"]'::jsonb", "DEVICE_CONNECT", "BUSY"),
            ("conflicting_apps", "'\"garmin_express\"'::jsonb", "DEVICE_CONNECT", "BUSY"),
            ("conflicting_apps", "'{\"garmin_express\": 1}'::jsonb", "DEVICE_CONNECT", "BUSY"),
            ("holder_kind", "'Garmin Express'", "DEVICE_CONNECT", "BUSY"),
            ("usb_product_id", "65536", "DEVICE_CONNECT", "NOT_MTP_MODE"),
            ("usb_product_id", "-1", "DEVICE_CONNECT", "NOT_MTP_MODE"),
            ("usb_interface_class", "'08'", "DEVICE_CONNECT", "NOT_MTP_MODE"),
            ("catalog_failure_reason", "'HTTP 503'", "CATALOG", "BUNDLED_FALLBACK"),
        ):
            with self.subTest(column=column, value=value, stage=stage, outcome=outcome):
                with self.assertRaises(Exception):
                    self.sql(insert.format(column=column, value=value), (str(uuid4()), str(uuid4()), stage, outcome))

    def test_measurements_count_distinct_sessions_per_reported_value(self):
        def busy(session, **fields):
            self.store(sessionId=session, stage="DEVICE_CONNECT", outcome="BUSY", **fields)

        def not_mtp(session, **fields):
            self.store(sessionId=session, stage="DEVICE_CONNECT", outcome="NOT_MTP_MODE", **fields)

        a, b, c, d, e = (str(uuid4()) for _ in range(5))
        busy(a, conflictingApps=["garmin_express", "garmin_express_service"], holderKind="candidate_running")
        busy(b, conflictingApps=["garmin_express_service"], holderKind="candidate_running")
        busy(c, conflictingApps=[], holderKind="none")
        busy(d)  # an older app: BUSY without the fields
        not_mtp(a, usbProductId=3, usbInterfaceClass="mass_storage_08")
        not_mtp(b, usbProductId=3, usbInterfaceClass="mass_storage_08")
        not_mtp(c, usbProductId=0x4F42, usbInterfaceClass="vendor_ff")
        not_mtp(d)
        self.store(sessionId=a, stage="CATALOG", outcome="BUNDLED_FALLBACK", catalogFailureReason="unavailable")
        self.store(sessionId=e, stage="CATALOG", outcome="BUNDLED_FALLBACK")
        # Local test builds are stored but never counted.
        self.store(sessionId=str(uuid4()), releaseLabel="1.4.0-local", stage="DEVICE_CONNECT", outcome="BUSY",
                   conflictingApps=["macdroid"], holderKind="registry_owner")
        measured = self.db.app_funnel_summary(None, measurements=True)["measurements"]
        self.assertEqual(set(measured), set(FUNNEL_MEASUREMENT_FIELDS))

        def values(field):
            return {item["value"]: item["sessionCount"] for item in measured[field]["values"]}

        self.assertEqual((measured["conflictingApps"]["reportedSessionCount"],
                          measured["conflictingApps"]["emptySessionCount"]), (3, 1))
        # A session with two apps counts once under each.
        self.assertEqual(values("conflictingApps"), {"garmin_express": 1, "garmin_express_service": 2})
        self.assertEqual(measured["holderKind"]["reportedSessionCount"], 3)
        self.assertEqual(values("holderKind"), {"candidate_running": 2, "none": 1})
        self.assertEqual(measured["usbProductId"]["reportedSessionCount"], 3)
        self.assertEqual(values("usbProductId"), {3: 2, 0x4F42: 1})
        self.assertEqual(values("usbInterfaceClass"), {"mass_storage_08": 2, "vendor_ff": 1})
        self.assertEqual(measured["catalogFailureReason"]["reportedSessionCount"], 1)
        self.assertEqual(values("catalogFailureReason"), {"unavailable": 1})
        # The measurement is opt-in, and the session counts do not change with it.
        plain = self.db.app_funnel_summary(None)
        self.assertNotIn("measurements", plain)
        self.assertEqual(plain["sessionCount"], 5)
        # Period membership follows the events.
        future = self.sql("SELECT now() + interval '1 day' AS t")[0]["t"]
        self.assertEqual(self.db.app_funnel_summary(future, measurements=True)["measurements"]["usbProductId"],
                         {"reportedSessionCount": 0, "values": []})

    def test_period_and_retention(self):
        now = self.sql("SELECT now() AS now")[0]["now"]
        old = (now - timedelta(days=10)).isoformat().replace("+00:00", "Z")
        self.store(occurredAt=old)
        self.store()
        self.assertEqual(self.db.app_funnel_summary(now - timedelta(days=7))["sessionCount"], 1)
        self.assertEqual(self.db.app_funnel_summary(None)["sessionCount"], 2)
        self.sql("UPDATE app_funnel_event SET received_at = now() - interval '25 months' WHERE occurred_at < now() - interval '1 day'")
        self.db.prune_compatibility_events()
        self.assertEqual(self.sql("SELECT count(*) AS n FROM app_funnel_event")[0]["n"], 1)

    def test_never_connected_counts_distinct_period_sessions_without_a_connection(self):
        now = self.sql("SELECT now() AS now")[0]["now"]
        connected_only, problem_then_connected, problem_only, catalog_only = (str(uuid4()) for _ in range(4))
        self.store(sessionId=connected_only)
        self.store(sessionId=problem_then_connected, outcome="NOT_MTP_MODE")
        self.store(sessionId=problem_then_connected, outcome="BUSY")
        self.store(sessionId=problem_then_connected)
        self.store(sessionId=problem_only, outcome="TIMEOUT_NO_USB")
        self.store(sessionId=problem_only, outcome="NOT_MTP_MODE")
        self.store(sessionId=catalog_only, stage="CATALOG", outcome="REMOTE")
        # Local test builds and sessions outside the period are excluded; a
        # connection outside the period does not count for the period.
        self.store(sessionId=str(uuid4()), releaseLabel="1.0.0-beta.19-local", outcome="TIMEOUT_NO_USB")
        old = (now - timedelta(days=10)).isoformat().replace("+00:00", "Z")
        self.store(sessionId=str(uuid4()), outcome="FAILED", occurredAt=old)
        earlier_connection = str(uuid4())
        self.store(sessionId=earlier_connection, occurredAt=old)
        self.store(sessionId=earlier_connection, outcome="DISCONNECTED")
        summary = self.db.app_funnel_summary(now - timedelta(days=7))
        counts = {(row["stage"], row["outcome"]): row["sessionCount"] for row in summary["stages"]}
        self.assertEqual(summary["sessionCount"], 5)
        self.assertEqual(summary["neverConnectedSessionCount"], 3)
        self.assertEqual(counts[("DEVICE_CONNECT", "CONNECTED")], 2)
        self.assertEqual(counts[("DEVICE_CONNECT", "NOT_MTP_MODE")], 2)
        all_time = self.db.app_funnel_summary(None)
        self.assertEqual((all_time["sessionCount"], all_time["neverConnectedSessionCount"]), (6, 3))
        self.assertEqual(self.db.app_funnel_summary(now + timedelta(days=1))["neverConnectedSessionCount"], 0)

    def test_journey_never_connected_reasons_and_trend(self):
        now = self.sql("SELECT now() AS now")[0]["now"]
        approved, pending, busy_only, silent = (str(uuid4()) for _ in range(4))
        self.store(sessionId=approved, outcome="BUSY")
        self.store(sessionId=approved)
        self.store(sessionId=approved, stage="AUTHORIZATION", outcome="APPROVED", baseModel="fenix 8")
        self.store(sessionId=pending)
        self.store(sessionId=pending, stage="AUTHORIZATION", outcome="PENDING", baseModel="fenix 6x pro")
        self.store(sessionId=busy_only, outcome="BUSY")
        self.store(sessionId=busy_only, outcome="TIMEOUT_NO_USB")
        self.store(sessionId=silent, stage="CATALOG", outcome="REMOTE")
        summary = self.db.app_funnel_summary(now - timedelta(days=1), trend_bucket="hour", time_zone="Europe/Vilnius")
        self.assertEqual((summary["sessionCount"], summary["neverConnectedSessionCount"],
                          summary["approvedSessionCount"], summary["neverConnectedWithoutSignalCount"]), (4, 2, 1, 1))
        # Only never-connected sessions: BUSY of the approved session is not here.
        self.assertEqual(sorted((row["outcome"], row["sessionCount"]) for row in summary["neverConnectedOutcomes"]),
                         [("BUSY", 1), ("TIMEOUT_NO_USB", 1)])
        self.assertEqual(sum(row["sessionCount"] for row in summary["trend"]), 4)
        self.assertEqual(sum(row["connectedSessionCount"] for row in summary["trend"]), 2)
        self.assertTrue(all(row["bucket"].tzinfo is not None and row["bucket"].minute == 0 for row in summary["trend"]))
        self.assertNotIn("trend", self.db.app_funnel_summary(None))

    def test_versions_split_the_same_sessions_by_release_label(self):
        now = self.sql("SELECT now() AS now")[0]["now"]
        old_connected, old_busy, new_approved, new_not_mtp, new_silent, store_no_usb = (str(uuid4()) for _ in range(6))
        self.store(sessionId=old_connected, releaseLabel="1.3.0", outcome="NOT_MTP_MODE")
        self.store(sessionId=old_connected, releaseLabel="1.3.0")
        self.store(sessionId=old_busy, releaseLabel="1.3.0", outcome="BUSY")
        self.store(sessionId=new_approved, releaseLabel="1.3.1")
        self.store(sessionId=new_approved, releaseLabel="1.3.1", stage="AUTHORIZATION", outcome="APPROVED",
                   baseModel="fenix 8")
        self.store(sessionId=new_not_mtp, releaseLabel="1.3.1", outcome="NOT_MTP_MODE")
        self.store(sessionId=new_not_mtp, releaseLabel="1.3.1", outcome="TIMEOUT_NO_USB")
        self.store(sessionId=new_silent, releaseLabel="1.3.1", stage="CATALOG", outcome="REMOTE")
        # The App Store build of a version counts with that version.
        self.store(sessionId=store_no_usb, releaseLabel="1.3.1+appstore", outcome="TIMEOUT_NO_USB")
        # Local test builds and sessions outside the period stay out.
        self.store(sessionId=str(uuid4()), releaseLabel="1.3.1-local", outcome="BUSY")
        self.store(sessionId=str(uuid4()), releaseLabel="1.2.2", outcome="BUSY",
                   occurredAt=(now - timedelta(days=10)).isoformat().replace("+00:00", "Z"))
        summary = self.db.app_funnel_summary(now - timedelta(days=7), by_version=True)
        versions = {row["version"]: row for row in summary["versions"]}
        self.assertEqual(set(versions), {"1.3.0", "1.3.1"})
        self.assertEqual(
            {key: versions["1.3.0"][key] for key in versions["1.3.0"] if key not in ("version", "neverConnectedOutcomes")},
            {"sessionCount": 2, "connectedSessionCount": 1, "approvedSessionCount": 0,
             "neverConnectedSessionCount": 1, "neverConnectedWithoutSignalCount": 0})
        # Only never-connected sessions: NOT_MTP_MODE of the connected 1.3.0 session is not a reason.
        self.assertEqual([(row["outcome"], row["sessionCount"]) for row in versions["1.3.0"]["neverConnectedOutcomes"]],
                         [("BUSY", 1)])
        self.assertEqual(
            {key: versions["1.3.1"][key] for key in versions["1.3.1"] if key not in ("version", "neverConnectedOutcomes")},
            {"sessionCount": 4, "connectedSessionCount": 1, "approvedSessionCount": 1,
             "neverConnectedSessionCount": 3, "neverConnectedWithoutSignalCount": 1})
        self.assertEqual(sorted((row["outcome"], row["sessionCount"]) for row in versions["1.3.1"]["neverConnectedOutcomes"]),
                         [("NOT_MTP_MODE", 1), ("TIMEOUT_NO_USB", 2)])
        # Same population and deduplication as the period totals.
        for total, part in (("sessionCount", "sessionCount"), ("neverConnectedSessionCount", "neverConnectedSessionCount"),
                            ("approvedSessionCount", "approvedSessionCount"),
                            ("neverConnectedWithoutSignalCount", "neverConnectedWithoutSignalCount")):
            self.assertEqual(sum(row[part] for row in summary["versions"]), summary[total])
        self.assertNotIn("versions", self.db.app_funnel_summary(None))

    def test_hourly_trend_keeps_the_repeated_dst_hour_apart(self):
        # 2026-10-25 Europe/Vilnius: local 03:00-04:00 happens twice (audit #18).
        for at in ("2026-10-25T00:30:00Z", "2026-10-25T01:30:00Z"):
            self.store(occurredAt=at)
        self.sql("UPDATE app_funnel_event SET received_at = occurred_at")
        since, until = datetime(2026, 10, 24, 21, tzinfo=timezone.utc), datetime(2026, 10, 25, 4, tzinfo=timezone.utc)
        summary = self.db.app_funnel_summary(since, until, trend_bucket="hour", time_zone="Europe/Vilnius")
        self.assertEqual([(row["bucket"], row["sessionCount"]) for row in summary["trend"]],
                         [(datetime(2026, 10, 25, 0, tzinfo=timezone.utc), 1),
                          (datetime(2026, 10, 25, 1, tzinfo=timezone.utc), 1)])
        trend = _funnel_trend(summary["trend"], bucket="hour", since=since, until=until, time_zone="Europe/Vilnius")
        self.assertEqual([(row["bucket"], row["sessionCount"]) for row in trend if row["sessionCount"]],
                         [("2026-10-25T00:00:00+00:00", 1), ("2026-10-25T01:00:00+00:00", 1)])
        self.assertEqual(len(trend), 8)  # 00:00 to 04:00 local is eight real hours

    def test_waiting_models_are_the_top_ten_models_with_all_their_outcomes(self):
        # Ten models with two waiting outcomes each, and one smaller model (audit #22a).
        for number in range(10):
            for outcome in ("PENDING", "PENDING", "AMBIGUOUS"):
                self.store(sessionId=str(uuid4()), stage="AUTHORIZATION", outcome=outcome, baseModel=f"Model {number}")
        self.store(stage="AUTHORIZATION", outcome="PENDING", baseModel="Model X")
        models = self.db.app_funnel_summary(None)["modelsNeedingReview"]
        self.assertEqual({row["baseModel"] for row in models}, {f"Model {number}" for number in range(10)})
        self.assertEqual(len(models), 20)

    def test_funnel_never_enters_install_statistics(self):
        self.store(stage="INSTALL_BLOCKED", outcome="DEVICE_STORAGE")
        self.assertEqual(self.db.map_statistics({}), [])
        self.assertEqual(self.db.admin_review_summary()["installationIssues"], 0)


class FunnelHTTPTests(PGliteTestCase):
    def setUp(self):
        super().setUp()
        self.service = CatalogService(self.db)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.service))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, content_type="application/json"):
        connection = HTTPConnection(*self.server.server_address)
        headers = {"Content-Type": content_type} if body is not None else {}
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        return response, payload

    def test_intake_statuses(self):
        body = json.dumps(funnel()).encode()
        self.assertEqual(self.request("POST", "/app-funnel/events", body)[0].status, 201)
        self.assertEqual(self.request("POST", "/app-funnel/events", body)[0].status, 200)
        self.assertEqual(self.request("POST", "/app-funnel/events", json.dumps(funnel(extra=1)).encode())[0].status, 400)
        self.assertEqual(self.request("POST", "/app-funnel/events", body, content_type="text/plain")[0].status, 415)
        self.assertEqual(self.request("POST", "/app-funnel/events", b"x" * 5000)[0].status, 413)

    def test_admin_json_requires_authentication(self):
        response, _ = self.request("GET", "/admin/app-funnel.json")
        self.assertIn(response.status, {302, 303})
        self.assertNotIn("application/json", response.getheader("Content-Type") or "")

    def test_admin_read_model_payload(self):
        self.request("POST", "/app-funnel/events",
                     json.dumps(funnel(stage="AUTHORIZATION", outcome="PENDING", baseModel="fenix 8")).encode())
        payload = self.service.app_funnel({"period": "24h"})
        self.assertEqual(payload["sessionCount"], 1)
        self.assertEqual(payload["neverConnectedSessionCount"], 1)
        stages = {item["stage"]: {o["outcome"]: o["sessionCount"] for o in item["outcomes"]} for item in payload["stages"]}
        self.assertEqual(set(stages), set(FUNNEL_OUTCOMES))
        self.assertEqual(stages["AUTHORIZATION"]["PENDING"], 1)
        self.assertEqual(stages["CATALOG"]["REMOTE"], 0)
        # The current policy approves fenix 8, so that Pending predates or
        # differs from today's catalog; the status is diagnostic only.
        self.assertEqual(payload["modelsNeedingReview"], [
            {"baseModel": "fenix 8", "outcome": "PENDING", "sessionCount": 1, "catalogStatus": "APPROVED_NOW"},
        ])
        self.assertEqual(payload["journey"], {"sessionCount": 1, "connectedSessionCount": 0, "approvedSessionCount": 0})
        self.assertEqual(payload["neverConnected"], {"sessionCount": 1, "withoutConnectionSignalCount": 1, "outcomes": []})
        self.assertEqual(payload["previous"]["sessionCount"], 0)
        self.assertEqual(payload["versions"], [{
            "version": "1.0.0-beta.19", "sessionCount": 1, "connectedSessionCount": 0, "approvedSessionCount": 0,
            "neverConnected": {"sessionCount": 1, "withoutConnectionSignalCount": 1, "outcomes": []},
        }])
        for label, outcome in (("1.3.1", "NOT_MTP_MODE"), ("1.3.1", "CONNECTED"), ("1.3.0", "BUSY")):
            self.request("POST", "/app-funnel/events", json.dumps(funnel(releaseLabel=label, outcome=outcome)).encode())
        versions = self.service.app_funnel({"period": "24h"})["versions"]
        self.assertEqual([item["version"] for item in versions], ["1.3.1", "1.3.0", "1.0.0-beta.19"])  # newest first
        self.assertEqual(versions[0]["neverConnected"], {
            "sessionCount": 1, "withoutConnectionSignalCount": 0,
            "outcomes": [{"outcome": "NOT_MTP_MODE", "sessionCount": 1}]})
        self.assertEqual((versions[0]["sessionCount"], versions[0]["connectedSessionCount"]), (2, 1))
        self.assertEqual(payload["bucket"], "hour")
        self.assertEqual(sum(item["sessionCount"] for item in payload["trend"]), 1)
        self.assertGreaterEqual(len(payload["trend"]), 24)
        # No session reported a measurement field: every entry is present and empty.
        self.assertEqual(payload["measurements"], [
            {"field": field, "stage": stage, "outcome": outcome, "outcomeSessionCount": 0,
             "reportedSessionCount": 0, **({"emptySessionCount": 0} if field == "conflictingApps" else {}),
             "values": []}
            for field, (stage, outcome, _) in FUNNEL_MEASUREMENT_FIELDS.items()
        ])
        self.assertIsNone(self.service.app_funnel({"period": "all"})["previous"])
        for bad in ({"period": "1y"}, {"other": "x"}):
            with self.assertRaises(FunnelValidationError):
                self.service.app_funnel(bad)

    def test_measurement_fields_flow_from_intake_to_the_read_model_and_admin_page(self):
        from terento_catalog.admin import first_run_page

        def post(**fields):
            return self.request("POST", "/app-funnel/events", json.dumps(funnel(releaseLabel="1.4.0", **fields)).encode())

        busy = dict(stage="DEVICE_CONNECT", outcome="BUSY")
        not_mtp = dict(stage="DEVICE_CONNECT", outcome="NOT_MTP_MODE")
        first, second, third = (str(uuid4()) for _ in range(3))
        event = funnel(releaseLabel="1.4.0", sessionId=first, **busy,
                       conflictingApps=["garmin_express_service"], holderKind="candidate_running")
        body = json.dumps(event).encode()
        self.assertEqual(self.request("POST", "/app-funnel/events", body)[0].status, 201)
        self.assertEqual(self.request("POST", "/app-funnel/events", body)[0].status, 200)  # replay stores nothing
        self.assertEqual(post(sessionId=second, **busy, conflictingApps=[], holderKind="none")[0].status, 201)
        self.assertEqual(post(sessionId=third, **busy)[0].status, 201)  # a 1.3.1-shaped event still stores
        for session, product in ((first, 3), (second, 3), (third, 0x4F42)):
            self.assertEqual(post(sessionId=session, **not_mtp, usbProductId=product,
                                  usbInterfaceClass="mass_storage_08" if product == 3 else "vendor_ff")[0].status, 201)
        self.assertEqual(post(sessionId=first, stage="CATALOG", outcome="BUNDLED_FALLBACK",
                              catalogFailureReason="unavailable")[0].status, 201)
        # Rejected: a field with another outcome, a value outside its set, an identifier.
        for bad in (dict(stage="DEVICE_CONNECT", outcome="CONNECTED", usbProductId=3),
                    dict(**busy, holderKind="Garmin Express"),
                    dict(**busy, conflictingApps=["/Applications/Garmin Express.app"]),
                    dict(**not_mtp, usbProductId=3, usbSerialNumber="3996123456")):
            response, payload = post(**bad)
            self.assertEqual(response.status, 400, payload)
        with self.db.connection() as connection:
            self.assertEqual(connection.execute("SELECT count(*) AS n FROM app_funnel_event").fetchone()["n"], 7)

        payload = self.service.app_funnel({"period": "24h"})
        measured = {item["field"]: item for item in payload["measurements"]}
        self.assertEqual(list(measured), list(FUNNEL_MEASUREMENT_FIELDS))
        self.assertEqual(measured["conflictingApps"], {
            "field": "conflictingApps", "stage": "DEVICE_CONNECT", "outcome": "BUSY", "outcomeSessionCount": 3,
            "reportedSessionCount": 2, "emptySessionCount": 1,
            "values": [{"value": "garmin_express_service", "sessionCount": 1}]})
        self.assertEqual(measured["holderKind"]["values"], [
            {"value": "candidate_running", "sessionCount": 1}, {"value": "none", "sessionCount": 1}])
        self.assertEqual(measured["usbProductId"], {
            "field": "usbProductId", "stage": "DEVICE_CONNECT", "outcome": "NOT_MTP_MODE", "outcomeSessionCount": 3,
            "reportedSessionCount": 3,
            "values": [{"value": 3, "sessionCount": 2}, {"value": 0x4F42, "sessionCount": 1}]})
        self.assertEqual(measured["usbInterfaceClass"]["values"], [
            {"value": "mass_storage_08", "sessionCount": 2}, {"value": "vendor_ff", "sessionCount": 1}])
        self.assertEqual(measured["catalogFailureReason"]["values"], [{"value": "unavailable", "sessionCount": 1}])
        # The session counts are what they were without the fields.
        self.assertEqual((payload["sessionCount"], payload["neverConnectedSessionCount"]), (3, 3))

        page = first_run_page(payload, {"username": "operator"}, "csrf", period="24h").decode()

        def card(card_id):
            return page.split(f"id='{card_id}'", 1)[1].split("</section>", 1)[0]

        def row(label, count, share):
            return (f"<tr><td>{label}</td><td class='column-number'>{count}</td><td class='column-number'>{share}"
                    "<span class='sr-only'> of reporting sessions</span></td></tr>")
        self.assertIn(row("Garmin Express service", 1, "50%") + row("None running", 1, "50%"), card("first-run-apps"))
        self.assertIn(row("Known app running", 1, "50%") + row("No holder found", 1, "50%"), card("first-run-holder"))
        self.assertIn(row("091e:0003", 2, "67%") + row("091e:4f42", 1, "33%"), card("first-run-usb-product"))
        self.assertIn(row("Mass storage", 2, "67%") + row("Vendor specific", 1, "33%"), card("first-run-usb-interface"))
        self.assertIn(row("Catalog unavailable", 1, "100%"), card("first-run-fallback"))


if __name__ == "__main__":
    unittest.main()
