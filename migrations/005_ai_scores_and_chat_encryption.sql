USE amour_fatal_db;

ALTER TABLE user_matches
    ADD COLUMN partner_tanggal_lahir VARCHAR(20) NULL AFTER matched_partner_goldar,
    ADD COLUMN partner_hobi VARCHAR(100) NULL AFTER partner_tanggal_lahir,
    ADD COLUMN partner_bio TEXT NULL AFTER partner_hobi,
    ADD COLUMN partner_ekspektasi TEXT NULL AFTER partner_bio;

ALTER TABLE chat_messages
    ADD COLUMN encryption_version TINYINT UNSIGNED NOT NULL DEFAULT 0 AFTER message;

UPDATE user_matches um
JOIN candidates_pool cp ON cp.id = um.candidate_pool_id
SET um.partner_tanggal_lahir = cp.tanggal_lahir,
    um.partner_hobi = cp.hobi,
    um.partner_bio = cp.bio
WHERE um.partner_tanggal_lahir IS NULL;

UPDATE user_matches um
JOIN candidates_pool cp ON cp.nama = um.matched_partner_name
SET um.partner_tanggal_lahir = cp.tanggal_lahir,
    um.partner_hobi = cp.hobi,
    um.partner_bio = cp.bio
WHERE um.candidate_pool_id IS NULL
  AND um.candidate_user_id IS NULL
  AND um.partner_tanggal_lahir IS NULL;

UPDATE user_matches um
JOIN user_profiles up ON up.user_id = um.candidate_user_id
SET um.partner_tanggal_lahir = up.tanggal_lahir,
    um.partner_hobi = up.hobi,
    um.partner_ekspektasi = up.ekspektasi
WHERE um.partner_tanggal_lahir IS NULL;
