-- Tables that the statistics view needs, without later migrations.
CREATE TABLE compatibility_evidence_event (
  event_id UUID PRIMARY KEY,
  occurred_at TIMESTAMPTZ NOT NULL,
  model TEXT NOT NULL,
  compatibility_identity TEXT NOT NULL,
  variant TEXT,
  case_size_mm INTEGER,
  display_type TEXT,
  canonical_device_model_id TEXT,
  identity_assessment JSONB,
  operation_id UUID,
  map_result_index INTEGER,
  selected_map_count INTEGER,
  provider TEXT NOT NULL,
  region TEXT NOT NULL,
  phase_outcome TEXT NOT NULL,
  automatic_finishing_result TEXT,
  reconnect_verified BOOLEAN NOT NULL DEFAULT FALSE,
  firmware_version TEXT,
  error_category TEXT,
  failure_stage TEXT,
  failure_code TEXT,
  app_build TEXT,
  release_label TEXT,
  write_started BOOLEAN,
  diagnostic_status TEXT NOT NULL DEFAULT 'ACTIVE',
  is_local_test BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE TABLE map_download_event (
  event_id UUID PRIMARY KEY,
  operation_id UUID NOT NULL,
  provider_id TEXT NOT NULL,
  map_package_id TEXT,
  region TEXT,
  event_type TEXT NOT NULL,
  outcome TEXT NOT NULL,
  occurred_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE device_model (id TEXT PRIMARY KEY, map_capable BOOLEAN);
CREATE TABLE compatibility_model_review (
  identity_key TEXT,
  model TEXT NOT NULL,
  review_status TEXT NOT NULL DEFAULT 'PENDING',
  physical_device_evidence_count INTEGER NOT NULL DEFAULT 0,
  review_notes TEXT NOT NULL DEFAULT '',
  public_statistics_enabled BOOLEAN NOT NULL DEFAULT FALSE,
  public_display_name TEXT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE FUNCTION terento_compatibility_status(successful_count BIGINT, recognized BOOLEAN)
  RETURNS TEXT LANGUAGE SQL IMMUTABLE AS $$
    SELECT CASE WHEN recognized AND successful_count > 0 THEN 'VERIFIED' ELSE 'PENDING' END
  $$;
CREATE TABLE schema_migrations (version TEXT PRIMARY KEY);
INSERT INTO schema_migrations(version) VALUES ('060'), ('061');
