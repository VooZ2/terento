-- 102: publish a model to public Compatibility from web installer successes
-- alone (owner decision 2026-12-05, Edge Explore 2).
--
-- The publication review of an app model is keyed by the reported app identity
-- (compatibility_model_statistics). A model with only web installer successes
-- has no such identity, so its review row is keyed by the catalog model:
-- model = 'device:<device_model_id>' and device_model_id set. That row is the
-- operator's publication decision for the exact catalog model; it never
-- changes evidence, counts, calculated status or installation authorization.
--
-- Additive and rollback-compatible: a nullable column and a partial unique
-- index. The view is unchanged and never matches a 'device:' key, because no
-- reported identity starts with it. The previous API revision ignores the
-- column, so after a rollback such a model is simply not shown.
ALTER TABLE compatibility_model_review
    ADD COLUMN IF NOT EXISTS device_model_id TEXT REFERENCES device_model(id) ON DELETE RESTRICT;

CREATE UNIQUE INDEX IF NOT EXISTS compatibility_model_review_device_model_idx
    ON compatibility_model_review (device_model_id)
    WHERE device_model_id IS NOT NULL;
