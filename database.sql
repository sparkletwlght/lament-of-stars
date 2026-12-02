CREATE DATABASE IF NOT EXISTS amour_fatal_db;
USE amour_fatal_db;

-- 1. Tabel Users (Menyimpan akun User & Admin)
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('user', 'admin') DEFAULT 'user',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Lookup MBTI (dipakai langsung untuk pilihan tipe di form)
CREATE TABLE IF NOT EXISTS mbti_types (
    code ENUM(
        'INTJ', 'INTP', 'ENTJ', 'ENTP', 'INFJ', 'INFP', 'ENFJ', 'ENFP',
        'ISTJ', 'ISFJ', 'ESTJ', 'ESFJ', 'ISTP', 'ISFP', 'ESTP', 'ESFP'
    ) PRIMARY KEY,
    category ENUM('Analis', 'Diplomat', 'Pengawal', 'Penjelajah') NOT NULL,
    title VARCHAR(50) NOT NULL,
    description TEXT NOT NULL
);

INSERT IGNORE INTO mbti_types (code, category, title, description) VALUES
('INTJ', 'Analis', 'Arsitek', 'Pemikir strategis dan mandiri.'),
('INTP', 'Analis', 'Ahli Logika', 'Analitis, penasaran, dan menyukai ide abstrak.'),
('ENTJ', 'Analis', 'Komandan', 'Tegas, terorganisir, dan berorientasi pada tujuan.'),
('ENTP', 'Analis', 'Ahli Debat', 'Cepat berpikir dan senang bertukar gagasan.'),
('INFJ', 'Diplomat', 'Advokat', 'Tenang, empatik, dan berprinsip kuat.'),
('INFP', 'Diplomat', 'Mediator', 'Peka, reflektif, dan menjunjung nilai pribadi.'),
('ENFJ', 'Diplomat', 'Protagonis', 'Peduli dan senang menginspirasi orang lain.'),
('ENFP', 'Diplomat', 'Juru Kampanye', 'Kreatif, antusias, dan mudah terhubung.'),
('ISTJ', 'Pengawal', 'Ahli Logistik', 'Praktis, teliti, dan dapat diandalkan.'),
('ISFJ', 'Pengawal', 'Pembela', 'Hangat, setia, dan penuh perhatian.'),
('ESTJ', 'Pengawal', 'Eksekutif', 'Terstruktur, tegas, dan menyukai keteraturan.'),
('ESFJ', 'Pengawal', 'Konsul', 'Ramah dan senang menjaga keharmonisan.'),
('ISTP', 'Penjelajah', 'Virtuoso', 'Tenang, logis, dan praktis memecahkan masalah.'),
('ISFP', 'Penjelajah', 'Petualang', 'Fleksibel, artistik, dan menikmati pengalaman.'),
('ESTP', 'Penjelajah', 'Pengusaha', 'Sigap, energik, dan berani mencoba.'),
('ESFP', 'Penjelajah', 'Penghibur', 'Spontan, ceria, dan menghidupkan suasana.');

-- Profil pemilik akun disimpan terpisah dari riwayat kecocokan.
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
    foto_data LONGBLOB NULL,
    foto_mime_type VARCHAR(100) NULL,
    is_searching BOOLEAN NOT NULL DEFAULT TRUE,
    identity_edit_used BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (mbti) REFERENCES mbti_types(code)
);

-- Kandidat demo yang dapat diberi skor dan diurutkan oleh model matchmaking
CREATE TABLE IF NOT EXISTS candidates_pool (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nama VARCHAR(100) NOT NULL UNIQUE,
    tanggal_lahir VARCHAR(20) NOT NULL,
    mbti ENUM(
        'INTJ', 'INTP', 'ENTJ', 'ENTP', 'INFJ', 'INFP', 'ENFJ', 'ENFP',
        'ISTJ', 'ISFJ', 'ESTJ', 'ESFJ', 'ISTP', 'ISFP', 'ESTP', 'ESFP'
    ) NOT NULL,
    golongan_darah ENUM('A', 'B', 'AB', 'O') NOT NULL,
    hobi VARCHAR(100) NOT NULL,
    bio TEXT NOT NULL,
    INDEX idx_candidates_pool_mbti (mbti),
    FOREIGN KEY (mbti) REFERENCES mbti_types(code)
);

INSERT IGNORE INTO candidates_pool (nama, tanggal_lahir, mbti, golongan_darah, hobi, bio) VALUES
('Aiden Pratama', '12-05-2003', 'ENFJ', 'O', 'Musik', 'Menyukai musik dan obrolan yang hangat.'),
('Nadia Larasati', '23-08-2004', 'INFJ', 'A', 'Membaca', 'Senang membaca dan berbagi cerita.'),
('Kevin Wijaya', '09-11-2002', 'ENTP', 'B', 'Gaming', 'Suka bermain gim dan berdiskusi.'),
('Seline Aurelia', '17-01-2004', 'ISFJ', 'AB', 'Memasak', 'Menikmati memasak dan suasana nyaman.'),
('Darren Kusuma', '30-09-2003', 'INTJ', 'A', 'Olahraga', 'Aktif berolahraga dan menyukai rencana baru.'),
('Celine Tan', '04-04-2005', 'ENFP', 'O', 'Traveling', 'Antusias menjelajah tempat dan pengalaman baru.');

-- 4. Tabel User Matches (Terhubung ke user_id, menyimpan profil & hasil AI)
CREATE TABLE IF NOT EXISTS user_matches (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    profile_id INT NULL,
    candidate_pool_id INT NULL,
    candidate_user_id INT NULL,
    nama VARCHAR(100) NOT NULL,
    tanggal_lahir VARCHAR(20) NOT NULL,
    mbti VARCHAR(10) NOT NULL,
    golongan_darah VARCHAR(5) NOT NULL,
    hobi VARCHAR(100) NOT NULL,
    ekspektasi TEXT NOT NULL,
    foto_filename VARCHAR(255) NOT NULL,
    matched_partner_name VARCHAR(100) NOT NULL,
    matched_partner_mbti VARCHAR(10) NOT NULL,
    matched_partner_goldar VARCHAR(5) NOT NULL,
    partner_tanggal_lahir VARCHAR(20) NULL,
    partner_hobi VARCHAR(100) NULL,
    partner_bio TEXT NULL,
    partner_ekspektasi TEXT NULL,
    compatibility_score FLOAT NOT NULL,
    match_status VARCHAR(50) NOT NULL,
    connection_type ENUM('trial', 'fixed') NOT NULL DEFAULT 'trial',
    trial_expires_at DATETIME NULL,
    owner_shared_contact BOOLEAN NOT NULL DEFAULT FALSE,
    candidate_shared_contact BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_matches_owner_status (user_id, match_status),
    INDEX idx_matches_candidate_status (candidate_user_id, match_status),
    INDEX idx_matches_candidate_pool (candidate_pool_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (profile_id) REFERENCES user_profiles(id) ON DELETE SET NULL,
    FOREIGN KEY (candidate_pool_id) REFERENCES candidates_pool(id) ON DELETE SET NULL,
    FOREIGN KEY (candidate_user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- 5. Tabel Ephemeral Chat History (Otomatis dihapus permanen setelah 1x24 jam)
CREATE TABLE IF NOT EXISTS chat_messages (
    id INT AUTO_INCREMENT PRIMARY KEY,
    match_id INT NOT NULL,
    sender_user_id INT NULL,
    sender_role ENUM('user', 'partner') NOT NULL,
    message TEXT NOT NULL,
    encryption_version TINYINT UNSIGNED NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_chat_messages_match_created (match_id, created_at),
    FOREIGN KEY (match_id) REFERENCES user_matches(id) ON DELETE CASCADE,
    FOREIGN KEY (sender_user_id) REFERENCES users(id) ON DELETE SET NULL
);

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

-- 6. Tabel Security Audit Logs (Pengawasan tim keamanan terhadap serangan/anomali)
CREATE TABLE IF NOT EXISTS security_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    event_type VARCHAR(50) NOT NULL,
    ip_address VARCHAR(45) NOT NULL,
    username_attempt VARCHAR(100),
    description TEXT NOT NULL,
    severity ENUM('INFO', 'WARNING', 'CRITICAL') DEFAULT 'INFO',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Akun Default Admin & User Demo (Password: admin123 dan user123 dalam SHA-256)
INSERT INTO users (username, email, password_hash, role) VALUES
('admin_amour', 'admin@amourfatal.id', '240be518fabd2724ddb6f04eeb1da5967448d7e831c08c8fa822809f74c720a9', 'admin'),
('angie_hopeless', 'angie@student.ubm.ac.id', 'e606e38b0d8c19b24cf0ee3808183162ea7cd63ff7912dbb22b5e803286b4446', 'user');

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