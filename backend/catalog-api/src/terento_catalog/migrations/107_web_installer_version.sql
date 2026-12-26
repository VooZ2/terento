-- 107: the web installer version behind an event or relay job
-- (contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md).
-- Additive and rollback-compatible: one nullable column per table that the
-- previous API never reads. Earlier records stay NULL: their version is unknown.
ALTER TABLE web_installer_event
    ADD COLUMN installer_version TEXT CHECK (
        installer_version ~ '^(0|[1-9][0-9]{0,2})[.](0|[1-9][0-9]{0,2})([.](0|[1-9][0-9]{0,2}))?$');

ALTER TABLE web_installer_relay_job
    ADD COLUMN installer_version TEXT CHECK (
        installer_version ~ '^(0|[1-9][0-9]{0,2})[.](0|[1-9][0-9]{0,2})([.](0|[1-9][0-9]{0,2}))?$');
