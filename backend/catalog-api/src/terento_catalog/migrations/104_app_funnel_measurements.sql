-- 104: measurement fields of app funnel events (contracts/APP_FUNNEL_CONTRACT.md).
--
-- Apps newer than 1.3.1 may say more about three first-run outcomes:
--   DEVICE_CONNECT=BUSY          conflicting_apps, holder_kind
--   DEVICE_CONNECT=NOT_MTP_MODE  usb_product_id, usb_interface_class
--   CATALOG=BUNDLED_FALLBACK     catalog_failure_reason
-- Closed sets and a model-level USB product code only: no app name, path,
-- bundle identifier, serial number or device identifier.
--
-- Additive and rollback-compatible: five nullable columns. The previous API
-- revision never writes them, so its rows keep NULL and stay valid; it never
-- reads them either.
ALTER TABLE app_funnel_event
    ADD COLUMN conflicting_apps JSONB,
    ADD COLUMN holder_kind TEXT,
    ADD COLUMN usb_product_id INTEGER,
    ADD COLUMN usb_interface_class TEXT,
    ADD COLUMN catalog_failure_reason TEXT;

ALTER TABLE app_funnel_event ADD CONSTRAINT app_funnel_event_conflicting_apps_check CHECK (
    conflicting_apps IS NULL
    OR (stage = 'DEVICE_CONNECT' AND outcome = 'BUSY'
        AND jsonb_typeof(conflicting_apps) = 'array'
        AND jsonb_array_length(conflicting_apps) <= 6
        AND conflicting_apps <@ '["garmin_express", "garmin_express_service", "openmtp", "macdroid", "android_file_transfer", "image_capture"]'::jsonb)
);
ALTER TABLE app_funnel_event ADD CONSTRAINT app_funnel_event_holder_kind_check CHECK (
    holder_kind IS NULL
    OR (stage = 'DEVICE_CONNECT' AND outcome = 'BUSY'
        AND holder_kind IN ('registry_owner', 'candidate_running', 'none', 'unknown'))
);
ALTER TABLE app_funnel_event ADD CONSTRAINT app_funnel_event_usb_product_id_check CHECK (
    usb_product_id IS NULL
    OR (stage = 'DEVICE_CONNECT' AND outcome = 'NOT_MTP_MODE' AND usb_product_id BETWEEN 0 AND 65535)
);
ALTER TABLE app_funnel_event ADD CONSTRAINT app_funnel_event_usb_interface_class_check CHECK (
    usb_interface_class IS NULL
    OR (stage = 'DEVICE_CONNECT' AND outcome = 'NOT_MTP_MODE'
        AND usb_interface_class IN ('mass_storage_08', 'still_image_06', 'vendor_ff', 'mixed', 'unknown'))
);
ALTER TABLE app_funnel_event ADD CONSTRAINT app_funnel_event_catalog_failure_reason_check CHECK (
    catalog_failure_reason IS NULL
    OR (stage = 'CATALOG' AND outcome = 'BUNDLED_FALLBACK'
        AND catalog_failure_reason IN (
            'unavailable', 'incompatible', 'offline', 'timeout', 'http_error', 'invalid_response'))
);
