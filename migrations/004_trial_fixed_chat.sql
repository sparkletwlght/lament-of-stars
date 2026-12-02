USE amour_fatal_db;

-- Run once on an existing installation. Existing match rows are retained;
-- only records beyond the new five-connection limit are archived.
CREATE TABLE IF NOT EXISTS user_profiles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL UNIQUE,
    nama VARCHAR(100) NOT NULL,
    tanggal_lahir VARCHAR(20) NOT NULL,
    mbti ENUM(
        'INTJ', 'INTP', 'ENTJ', 'ENTP', 'INFJ', 'INFP', 'ENFJ', 'ENFP',
        'ISTJ', 'ISFJ', 'ESTJ', 'ESFJ', 'ISTP', 'ISFP', 'ESTP', 'ESFP'
    ) NOT NULL,
    golongan_darah ENUM('A', 'B', 'AB', 'O') NOT NULL,
    hobi VARCHAR(100) NOT NULL,
    ekspektasi TEXT NOT NULL,
    foto_filename VARCHAR(255) NOT NULL,
    is_searching BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (mbti) REFERENCES mbti_types(code)
);

INSERT INTO user_profiles
    (user_id, nama, tanggal_lahir, mbti, golongan_darah, hobi, ekspektasi, foto_filename)
SELECT user_id, nama, tanggal_lahir, mbti, golongan_darah, hobi, ekspektasi, foto_filename
FROM (
    SELECT um.*,
           ROW_NUMBER() OVER (PARTITION BY um.user_id ORDER BY um.created_at DESC, um.id DESC) AS profile_rank
    FROM user_matches um
) latest_profiles
WHERE profile_rank = 1
ON DUPLICATE KEY UPDATE user_id = VALUES(user_id);

ALTER TABLE user_matches
    ADD COLUMN profile_id INT NULL AFTER user_id,
    ADD COLUMN candidate_pool_id INT NULL AFTER profile_id,
    ADD COLUMN candidate_user_id INT NULL AFTER candidate_pool_id,
    ADD COLUMN connection_type ENUM('trial', 'fixed') NOT NULL DEFAULT 'trial' AFTER match_status,
    ADD COLUMN trial_expires_at DATETIME NULL AFTER connection_type,
    ADD COLUMN owner_shared_contact BOOLEAN NOT NULL DEFAULT FALSE AFTER trial_expires_at,
    ADD COLUMN candidate_shared_contact BOOLEAN NOT NULL DEFAULT FALSE AFTER owner_shared_contact,
    ADD INDEX idx_matches_owner_status (user_id, match_status),
    ADD INDEX idx_matches_candidate_status (candidate_user_id, match_status),
    ADD INDEX idx_matches_candidate_pool (candidate_pool_id),
    ADD CONSTRAINT fk_user_matches_profile FOREIGN KEY (profile_id)
        REFERENCES user_profiles(id) ON DELETE SET NULL,
    ADD CONSTRAINT fk_user_matches_candidate_pool FOREIGN KEY (candidate_pool_id)
        REFERENCES candidates_pool(id) ON DELETE SET NULL,
    ADD CONSTRAINT fk_user_matches_candidate_user FOREIGN KEY (candidate_user_id)
        REFERENCES users(id) ON DELETE CASCADE;

UPDATE user_matches um
JOIN user_profiles up ON up.user_id = um.user_id
SET um.profile_id = up.id;

UPDATE user_matches um
JOIN candidates_pool cp ON cp.nama = um.matched_partner_name
SET um.candidate_pool_id = cp.id
WHERE um.match_status NOT IN ('PENDING', 'EXPIRED', 'REJECTED', 'ARCHIVED');

UPDATE user_matches
SET connection_type = 'fixed', trial_expires_at = NULL
WHERE match_status NOT IN ('PENDING', 'EXPIRED', 'REJECTED', 'ARCHIVED');

UPDATE user_matches um
JOIN (
    SELECT id, ROW_NUMBER() OVER (
        PARTITION BY user_id ORDER BY compatibility_score DESC, created_at DESC, id DESC
    ) AS slot_rank
    FROM user_matches
    WHERE match_status NOT IN ('PENDING', 'EXPIRED', 'REJECTED', 'ARCHIVED')
) ranked ON ranked.id = um.id
SET um.match_status = IF(ranked.slot_rank <= 5, 'FIXED', 'ARCHIVED'),
    um.connection_type = 'fixed',
    um.trial_expires_at = NULL;

ALTER TABLE chat_messages
    ADD COLUMN sender_user_id INT NULL AFTER match_id,
    ADD INDEX idx_chat_messages_match_created (match_id, created_at),
    ADD CONSTRAINT fk_chat_messages_sender FOREIGN KEY (sender_user_id)
        REFERENCES users(id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS notifications (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    match_id INT NULL,
    message VARCHAR(255) NOT NULL,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_notifications_user_read (user_id, is_read, created_at),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (match_id) REFERENCES user_matches(id) ON DELETE CASCADE
);

DROP TRIGGER IF EXISTS user_matches_cap_before_insert;
DROP TRIGGER IF EXISTS user_matches_cap_before_update;

DELIMITER $$
CREATE TRIGGER user_matches_cap_before_insert
BEFORE INSERT ON user_matches
FOR EACH ROW
BEGIN
    DECLARE locked_user_id INT;
    DECLARE active_count INT DEFAULT 0;

    IF NEW.match_status IN ('TRIAL', 'FIXED') THEN
        SELECT id INTO locked_user_id FROM users WHERE id = NEW.user_id FOR UPDATE;
        SELECT COUNT(*) INTO active_count
        FROM user_matches
        WHERE (user_id = NEW.user_id OR candidate_user_id = NEW.user_id)
          AND match_status IN ('TRIAL', 'FIXED');
        IF active_count >= 5 THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'User sudah memiliki 5 koneksi aktif';
        END IF;

        IF NEW.candidate_user_id IS NOT NULL THEN
            IF NEW.candidate_user_id = NEW.user_id THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'User tidak dapat menjadi kandidat dirinya sendiri';
            END IF;
            SELECT id INTO locked_user_id FROM users WHERE id = NEW.candidate_user_id FOR UPDATE;
            SELECT COUNT(*) INTO active_count
            FROM user_matches
            WHERE (user_id = NEW.candidate_user_id OR candidate_user_id = NEW.candidate_user_id)
              AND match_status IN ('TRIAL', 'FIXED');
            IF active_count >= 5 THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Kandidat sudah memiliki 5 koneksi aktif';
            END IF;
        END IF;
    END IF;
END$$

CREATE TRIGGER user_matches_cap_before_update
BEFORE UPDATE ON user_matches
FOR EACH ROW
BEGIN
    DECLARE locked_user_id INT;
    DECLARE active_count INT DEFAULT 0;

    IF NEW.match_status IN ('TRIAL', 'FIXED') THEN
        SELECT id INTO locked_user_id FROM users WHERE id = NEW.user_id FOR UPDATE;
        SELECT COUNT(*) INTO active_count
        FROM user_matches
        WHERE (user_id = NEW.user_id OR candidate_user_id = NEW.user_id)
          AND match_status IN ('TRIAL', 'FIXED')
          AND id <> OLD.id;
        IF active_count >= 5 THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'User sudah memiliki 5 koneksi aktif';
        END IF;

        IF NEW.candidate_user_id IS NOT NULL THEN
            IF NEW.candidate_user_id = NEW.user_id THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'User tidak dapat menjadi kandidat dirinya sendiri';
            END IF;
            SELECT id INTO locked_user_id FROM users WHERE id = NEW.candidate_user_id FOR UPDATE;
            SELECT COUNT(*) INTO active_count
            FROM user_matches
            WHERE (user_id = NEW.candidate_user_id OR candidate_user_id = NEW.candidate_user_id)
              AND match_status IN ('TRIAL', 'FIXED')
              AND id <> OLD.id;
            IF active_count >= 5 THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Kandidat sudah memiliki 5 koneksi aktif';
            END IF;
        END IF;
    END IF;
END$$
DELIMITER ;
