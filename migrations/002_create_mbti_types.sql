USE amour_fatal_db;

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
