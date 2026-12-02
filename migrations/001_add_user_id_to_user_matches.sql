-- Preserve legacy match rows without guessing which account owns them.
USE amour_fatal_db;

ALTER TABLE user_matches
    ADD COLUMN user_id INT NULL AFTER id,
    ADD INDEX idx_user_matches_user_id (user_id),
    ADD CONSTRAINT fk_user_matches_user_id
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE;
