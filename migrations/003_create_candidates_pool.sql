USE amour_fatal_db;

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
