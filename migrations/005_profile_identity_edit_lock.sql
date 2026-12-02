USE amour_fatal_db;

ALTER TABLE user_profiles
    ADD COLUMN identity_edit_used BOOLEAN NOT NULL DEFAULT FALSE AFTER is_searching;
