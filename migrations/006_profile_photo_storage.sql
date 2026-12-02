ALTER TABLE user_profiles
    ADD COLUMN IF NOT EXISTS foto_data BYTEA,
    ADD COLUMN IF NOT EXISTS foto_mime_type VARCHAR(100);
