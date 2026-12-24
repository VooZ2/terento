"""Migration 105: model photos and identity codes reviewed on 2026-12-24."""
from __future__ import annotations

import json
import re
import unittest

from pglite_support import PGliteTestCase

from terento_catalog.db import IDENTITY_DEVICE_QUERY, IDENTITY_MAPPING_QUERY, collected_image_url, migration_directory
from terento_catalog.device_catalog import OFFICIAL_MEDIA_HOSTS
from terento_catalog.identity_assessment import assess_identity
from terento_catalog.migrate import _statements

MIGRATION = migration_directory() / "105_model_photos_and_source_review.sql"
SOURCE = "https://example.org/source"
FACTS = [json.loads(row.replace("''", "'")) for row in re.findall(
    r"^\('(\{.*\})'::jsonb\)", MIGRATION.read_text(encoding="utf-8"), re.MULTILINE)]
PHOTOS = [fact for fact in FACTS if "image" in fact]
LINKS = [fact for fact in FACTS if "decision" in fact]
EDGE, EDGE_SOLAR = "garmin-edge-840", "garmin-edge-840-solar-solar"


class ModelSourceReviewTests(PGliteTestCase):
    def device(self, device_id, model, **values):
        """A production catalog row (collector rows are absent from a fresh database)."""
        self.sql(
            """INSERT INTO device_model (id, family_id, manufacturer, model, canonical_model, variant,
                   product_url, source_url, source_image_url)
               VALUES (%s, 'garmin-fenix', 'Garmin', %s, %s, %s, %s, %s, %s)
               ON CONFLICT (id) DO UPDATE SET source_image_url = EXCLUDED.source_image_url,
                   model = EXCLUDED.model, solar = NULL""",
            (device_id, model, model.lower(), values.get("variant", "—"), SOURCE, SOURCE, values.get("image")))

    def migrate(self):
        for statement in _statements(MIGRATION.read_text(encoding="utf-8")):
            self.sql(statement)

    def image(self, device_id):
        return self.sql("SELECT source_image_url FROM device_model WHERE id = %s", (device_id,))[0]["source_image_url"]

    def assess(self, raw, description, code, usb):
        return assess_identity({"rawMTPModel": raw, "garminModelDescription": description,
                                "garminModelPartNumber": code, "usbVendorID": 0x091E, "usbProductID": usb},
                               self.sql(IDENTITY_DEVICE_QUERY), self.sql(IDENTITY_MAPPING_QUERY))["canonicalDeviceId"]

    def test_seed_is_unique_and_every_photo_is_hosted_by_garmin(self):
        self.assertEqual((len(PHOTOS), len({p["device_model_id"] for p in PHOTOS})), (20, 20))
        for photo in PHOTOS:
            self.assertTrue(any(photo["image"].startswith(f"https://{host}/") for host in OFFICIAL_MEDIA_HOSTS))
            self.assertNotRegex(photo["image"], "BUNDLE|BNDL")
        keys = [(link["kind"], link["value"], link["device_model_id"]) for link in LINKS]
        self.assertEqual(len(keys), len(set(keys)))

    def test_historical_models_have_photos_and_only_the_reviewed_photo_is_replaced(self):
        # setUp already ran every migration on an empty database.
        for device_id in ("garmin-fenix-6x-51", "garmin-epix-gen-1", "garmin-marq-expedition"):
            self.assertTrue(self.image(device_id).startswith("https://res.garmin.com/"), device_id)
        photo = next(p for p in PHOTOS if p["device_model_id"] == "garmin-tactix-8-51-amoled")
        self.device("garmin-tactix-8-51-amoled", "tactix 8", image=photo["replaces"])
        self.device("garmin-forerunner-945", "Forerunner 945", image="https://res.garmin.com/newer.jpg")
        self.migrate()
        self.assertEqual(self.image("garmin-tactix-8-51-amoled"), photo["image"])
        self.assertEqual(self.image("garmin-forerunner-945"), "https://res.garmin.com/newer.jpg")

    def test_a_reviewed_link_is_kept_and_a_pending_one_is_audited(self):
        self.sql("DELETE FROM device_identity_mapping_audit")
        self.sql("DELETE FROM device_identity_mapping WHERE value IN ('091e:4cda', '006-B4135-00')")
        for value, kind, device_id, status in (
                ("091e:4cda", "USB", "garmin-fenix-6-pro", "PENDING"), ("006-B4135-00", "XML_PART_NUMBER", "garmin-tactix-7", "REJECTED")):
            self.sql("""INSERT INTO device_identity_mapping (kind, value, device_model_id, source_url, source_version, status)
                        VALUES (%s, %s, %s, %s, 'test', %s)""", (kind, value, device_id, SOURCE, status))
        self.migrate()
        links = {(row["value"], row["device_model_id"]): row["status"] for row in self.sql(
            "SELECT value, device_model_id, status FROM device_identity_mapping")}
        self.assertEqual(links["091e:4cda", "garmin-fenix-6-pro"], "APPROVED")
        self.assertEqual(links["091e:4cda", "garmin-quatix-6"], "APPROVED")
        self.assertEqual(links["006-B4135-00", "garmin-tactix-7"], "REJECTED")
        self.assertEqual(self.sql("""SELECT count(*) AS n FROM device_identity_mapping_audit a
            JOIN device_identity_mapping m ON m.id = a.mapping_id
            WHERE m.value = '091e:4cda' AND a.reason LIKE 'Migration 105: %%'""")[0]["n"], 4)

    def test_edge_840_and_its_solar_edition_are_told_apart_by_the_watch_name(self):
        self.device(EDGE, "Edge 840")
        self.device(EDGE_SOLAR, "Edge 840 Solar", variant="Solar")
        self.assertIsNone(self.assess("Edge 840", "Edge 840 Solar", "006-B4062-00", 0x4FDE))
        self.migrate()
        self.assertEqual(self.assess("Edge 840", "Edge 840 Solar", "006-B4062-00", 0x4FDE), EDGE_SOLAR)
        self.assertEqual(self.assess("Edge 840", "Edge 840", "006-B4062-00", 0x4FDE), EDGE)
        # MTP never says Solar, so the MTP name alone decides nothing.
        self.assertIsNone(self.assess("Edge 840", None, None, 0x4FDE))

    def test_every_model_named_by_a_shared_code_can_still_be_itself(self):
        for name, code, usb, expected in (
                ("fenix 6 Pro", "006-B3290-00", 0x4CDA, "garmin-fenix-6-pro"),
                ("fenix 6X", "006-B3291-00", 0x4CDB, "garmin-fenix-6x-51"),
                ("tactix Delta", "006-B3291-00", 0x4CDB, "garmin-tactix-delta"),
                ("quatix 6", "006-B3782-00", 0x4CDA, "garmin-quatix-6"),
                ("tactix 7", "006-B4135-00", 0x5027, "garmin-tactix-7"),
                ("Descent Mk2S", "006-B3542-00", 0x4DD7, "garmin-descent-mk2s")):
            self.assertEqual(self.assess(name, name, code, usb), expected, name)


class CollectedImageTests(unittest.TestCase):
    def test_a_bundle_photo_never_replaces_the_device_photo(self):
        device, bundle = ("https://res.garmin.com/en/products/010-03406-00/v/cf-lg.jpg",
                          "https://res.garmin.com/en/products/BUNDLE-T851AMO-TBNB/g/cf-lg.jpg")
        self.assertEqual(collected_image_url(bundle, device), device)
        self.assertEqual(collected_image_url(bundle, None), bundle)
        self.assertEqual(collected_image_url(device, bundle), device)
        self.assertEqual(collected_image_url(None, device), None)


if __name__ == "__main__":
    unittest.main()
