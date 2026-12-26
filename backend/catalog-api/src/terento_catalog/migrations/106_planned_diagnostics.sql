-- A failure that Terento has to fix is planned for one app version, with one
-- sentence that says what the fix solves. Additive: existing rows and earlier
-- code stay valid, and earlier code that resolves a planned row still works.
ALTER TABLE compatibility_evidence_event
    ADD COLUMN planned_version TEXT,
    ADD COLUMN planned_note TEXT,
    DROP CONSTRAINT compatibility_evidence_workflow_status_check,
    ADD CONSTRAINT compatibility_evidence_workflow_status_check
        CHECK (diagnostic_workflow_status IN ('OPEN', 'IN_PROGRESS', 'UNDER_REVIEW', 'PLANNED')),
    ADD CONSTRAINT compatibility_evidence_planned_version_check
        CHECK (diagnostic_workflow_status <> 'PLANNED' OR planned_version IS NOT NULL);

ALTER TABLE map_update_diagnostic
    ADD COLUMN planned_version TEXT,
    ADD COLUMN planned_note TEXT,
    DROP CONSTRAINT map_update_diagnostic_diagnostic_workflow_status_check,
    ADD CONSTRAINT map_update_diagnostic_diagnostic_workflow_status_check
        CHECK (diagnostic_workflow_status IN ('OPEN', 'IN_PROGRESS', 'UNDER_REVIEW', 'PLANNED')),
    ADD CONSTRAINT map_update_diagnostic_planned_version_check
        CHECK (diagnostic_workflow_status <> 'PLANNED' OR planned_version IS NOT NULL);

ALTER TABLE compatibility_diagnostic_lifecycle_audit
    ADD COLUMN planned_version TEXT;
