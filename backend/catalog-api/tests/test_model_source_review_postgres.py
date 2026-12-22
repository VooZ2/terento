"""Migration 086 reviews only undecided model source links and drops duplicates."""
import unittest

from pglite_support import PGliteTestCase

from terento_catalog.db import migration_directory
from terento_catalog.migrate import _statements

MIGRATION = migration_directory() / "086_model_source_review.sql"
SOURCE = "https://example.org/source"


class ModelSourceReviewTests(PGliteTestCase):
    def setUp(self):
        super().setUp()
        for device_id, model in (("garmin-fenix-8-47-solar", "fēnix 8"), ("garmin-fenix-8-47-amoled", "fēnix 8"),
                                 ("garmin-fenix-8-51-amoled", "fēnix 8"), ("garmin-forerunner-965", "Forerunner 965"),
                                 ("garmin-fenix-7-47", "fēnix 7"), ("garmin-enduro-4", "Enduro 4")):
            self.sql(
                """INSERT INTO device_model (id, family_id, manufacturer, model, canonical_model, variant,
                       product_url, source_url) VALUES (%s, 'garmin-fenix', 'Garmin', %s, %s, '', %s, %s)
                   ON CONFLICT (id) DO NOTHING""",
                (device_id, model, model.lower(), SOURCE, SOURCE),
            )
        self.sql("DELETE FROM device_identity_mapping_audit")
        self.sql("DELETE FROM device_identity_mapping")

    def link(self, kind, value, device_id, status="PENDING", version="1"):
        return self.sql(
            """INSERT INTO device_identity_mapping (kind, value, device_model_id, source_url, source_version, status)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
            (kind, value, device_id, SOURCE, version, status),
        )[0]["id"]

    def migrate(self):
        for statement in _statements(MIGRATION.read_text(encoding="utf-8")):
            self.sql(statement)

    def links(self, value):
        return {(row["device_model_id"], row["status"]) for row in self.sql(
            "SELECT device_model_id, status FROM device_identity_mapping WHERE value = %s", (value,))}

    def test_undecided_links_are_reviewed_with_an_audit_and_decisions_stay(self):
        wrong = self.link("XML_PART_NUMBER", "006-B4536-00", "garmin-fenix-8-47-solar")
        self.link("XML_PART_NUMBER", "006-B4533-00", "garmin-fenix-8-51-amoled", status="APPROVED")
        self.link("XML_PART_NUMBER", "006-B4315-00", "garmin-forerunner-965")
        self.link("USB", "091e:4f43", "garmin-fenix-7-47")
        self.migrate()
        self.assertIn(("garmin-fenix-8-47-solar", "REJECTED"), self.links("006-B4536-00"))
        # An administrator's decision is never overwritten.
        self.assertIn(("garmin-fenix-8-51-amoled", "APPROVED"), self.links("006-B4533-00"))
        self.assertEqual(self.links("006-B4315-00"), {("garmin-forerunner-965", "APPROVED")})
        self.assertIn(("garmin-fenix-7-47", "REJECTED"), self.links("091e:4f43"))
        audit = self.sql("SELECT previous_status, new_status, reviewed_by, reason FROM device_identity_mapping_audit"
                         " WHERE mapping_id = %s", (wrong,))
        self.assertEqual([(a["previous_status"], a["new_status"], a["reviewed_by"]) for a in audit],
                         [("PENDING", "REJECTED", None)])
        self.assertTrue(audit[0]["reason"].startswith("Migration 086:"))

    def test_missing_named_links_are_added_approved_only_for_existing_models(self):
        self.migrate()
        self.assertEqual(self.links("006-B5169-00"), {("garmin-enduro-4", "APPROVED")})
        # Seed rows for catalog models this database lacks (Enduro 3) add nothing.
        self.assertEqual(self.links("006-B4575-00"), set())
        self.assertIn(("garmin-tactix-7", "APPROVED"), self.links("091e:4f43"))
        self.assertEqual(self.links("091e:50da"), {("garmin-epix-pro-gen-2-51", "APPROVED")})

    def test_other_import_links_are_added_undecided_and_existing_links_keep_their_state(self):
        self.link("USB", "091e:50d8", "garmin-epix-pro-gen-2-42", status="REJECTED")
        self.migrate()
        # An unsized libmtp name keeps every size open for review.
        self.assertEqual(self.links("091e:50d8"), {
            ("garmin-epix-pro-gen-2", "PENDING"), ("garmin-epix-pro-gen-2-42", "REJECTED"),
            ("garmin-epix-pro-gen-2-47", "PENDING"), ("garmin-epix-pro-gen-2-51", "PENDING")})
        self.assertEqual(self.sql("SELECT count(*) AS n FROM device_identity_mapping_audit m JOIN device_identity_mapping d"
                                  " ON d.id = m.mapping_id WHERE d.value = '091e:50d8'")[0]["n"], 0)

    def test_the_agent_decides_open_links_and_changes_only_its_own_decision(self):
        admin = self.sql("INSERT INTO admin_user (username, password_hash) VALUES ('source-admin', 'x') RETURNING id")[0]["id"]
        prefix = "Claude agent: "
        link = self.link("RETAIL_SKU", "010-66666-00", "garmin-fenix-7-47")
        state = lambda: tuple(self.sql("SELECT status, reviewed_by, review_reason FROM device_identity_mapping WHERE id = %s", (link,))[0].values())
        decide = lambda status, note: self.db.review_identity_mapping(link, status, prefix + note, None, only_note_prefix=prefix)
        self.assertTrue(decide("APPROVED", "Garmin names it"))
        self.assertEqual(state(), ("APPROVED", None, prefix + "Garmin names it"))
        self.assertTrue(decide("REJECTED", "Wrong size"))
        # The owner's decision, and an import's, stay as they are.
        self.assertTrue(self.db.review_identity_mapping(link, "APPROVED", "Checked", admin))
        with self.assertRaises(PermissionError):
            decide("REJECTED", "No")
        self.assertEqual(state(), ("APPROVED", admin, "Checked"))
        imported = self.link("RETAIL_SKU", "010-55555-00", "garmin-fenix-7-47", status="APPROVED")
        with self.assertRaises(PermissionError):
            self.db.review_identity_mapping(imported, "REJECTED", prefix + "No", None, only_note_prefix=prefix)
        self.assertFalse(self.db.review_identity_mapping(2**62, "APPROVED", prefix + "x", None, only_note_prefix=prefix))
        self.assertEqual(
            [tuple(row.values()) for row in self.sql("SELECT previous_status, new_status, reviewed_by FROM device_identity_mapping_audit"
                                                     " WHERE mapping_id = %s ORDER BY id", (link,))],
            [("PENDING", "APPROVED", None), ("APPROVED", "REJECTED", None), ("REJECTED", "APPROVED", admin)])

    def test_undecided_duplicates_of_a_link_are_removed(self):
        kept = self.link("RETAIL_SKU", "010-99999-00", "garmin-fenix-7-47", status="APPROVED", version="1")
        self.link("RETAIL_SKU", "010-99999-00", "garmin-fenix-7-47", version="2")
        oldest = self.link("RETAIL_SKU", "010-88888-00", "garmin-fenix-7-47", version="1")
        self.link("RETAIL_SKU", "010-88888-00", "garmin-fenix-7-47", version="2")
        single = self.link("RETAIL_SKU", "010-77777-00", "garmin-fenix-7-47", version="1")
        self.migrate()
        remaining = {row["id"] for row in self.sql(
            "SELECT id FROM device_identity_mapping WHERE kind = 'RETAIL_SKU'")}
        self.assertEqual(remaining, {kept, oldest, single})

    def test_a_changed_product_page_adds_no_second_retail_link(self):
        with self.db.connection() as connection:
            for version in ("1", "2"):
                self.db.enrich_device_specifications(connection, "garmin-fenix-7-47", {}, SOURCE, version,
                                                     skus=["010-99999-00"])
        self.assertEqual(len(self.sql("SELECT id FROM device_identity_mapping WHERE value = '010-99999-00'")), 1)


if __name__ == "__main__":
    unittest.main()
