import hashlib
from datetime import date

from database import get_db


USER_COUNT = 50
PENDING_COUNT = 30
DEMO_PASSWORD = "DemoAmour!2026"
FIRST_NAMES = (
    "Aruna", "Bima", "Citra", "Damar", "Elara", "Fajar", "Gita", "Hanif",
    "Intan", "Jovan", "Kayla", "Lintang", "Mahar", "Nara", "Oka", "Putri",
    "Qiana", "Raka", "Sagara", "Tania", "Umar", "Vania", "Wira", "Xaviera",
    "Yoga", "Zahra", "Aluna", "Bagas", "Cakra", "Dara", "Eshan", "Farah",
    "Galih", "Hana", "Ilham", "Jelita", "Kenzie", "Laras", "Malik", "Nindya",
    "Oriel", "Pram", "Qori", "Rania", "Satria", "Tiara", "Uwais", "Valen",
    "Widya", "Yumna",
)
LAST_NAMES = (
    "Pratama", "Larasati", "Wijaya", "Kusuma", "Aurelia", "Mahendra",
    "Permata", "Adikara", "Nugraha", "Pertiwi",
)
MBTI_TYPES = (
    "INFJ", "ENFP", "INTJ", "ISFP", "ENTP", "ISFJ", "INFP", "ENTJ",
    "ESFJ", "ISTP", "ENFJ", "INTP", "ESTJ", "ESFP", "ISTJ", "ESTP",
)
BLOOD_TYPES = ("A", "B", "AB", "O")
HOBBIES = (
    "Membaca dan fotografi", "Memasak dan berkebun", "Musik dan film",
    "Lari santai dan mendaki", "Menggambar dan museum", "Bermain gim dan kopi",
    "Traveling dan kuliner", "Menulis dan mendengarkan podcast",
    "Yoga dan merawat tanaman", "Bersepeda dan menonton film",
)
EXPECTATIONS = (
    "Mencari teman berbagi cerita yang jujur, hangat, dan saling menghargai.",
    "Mengharapkan komunikasi yang terbuka, nyaman, dan tumbuh bersama.",
    "Menyukai hubungan yang suportif, santai, dan menghormati batasan.",
    "Berharap bertemu seseorang yang tulus dan senang mencoba hal baru.",
    "Mencari koneksi yang baik lewat obrolan ringan dan tujuan yang sejalan.",
)


def profile_values(index):
    month = (index * 5 - 1) % 12 + 1
    day = (index * 7 - 1) % 27 + 1
    year = 1990 + (index - 1) % 12
    return {
        "nama": f"{FIRST_NAMES[index - 1]} {LAST_NAMES[(index - 1) % len(LAST_NAMES)]}",
        "tanggal_lahir": date(year, month, day).strftime("%d-%m-%Y"),
        "mbti": MBTI_TYPES[(index - 1) % len(MBTI_TYPES)],
        "golongan_darah": BLOOD_TYPES[(index - 1) % len(BLOOD_TYPES)],
        "hobi": HOBBIES[(index - 1) % len(HOBBIES)],
        "ekspektasi": EXPECTATIONS[(index - 1) % len(EXPECTATIONS)],
        "is_searching": index <= PENDING_COUNT,
    }


def seed_demo_data():
    connection = get_db()
    cursor = connection.cursor()
    password_hash = hashlib.sha256(DEMO_PASSWORD.encode("utf-8")).hexdigest()

    try:
        for index in range(1, USER_COUNT + 1):
            username = f"demo_member_{index:02d}"
            email = f"{username}@example.test"
            profile = profile_values(index)

            cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
            user = cursor.fetchone()
            if user:
                user_id = user["id"]
            else:
                cursor.execute(
                    "INSERT INTO users (username, email, password_hash, role) "
                    "VALUES (%s, %s, %s, 'user') RETURNING id",
                    (username, email, password_hash),
                )
                user_id = cursor.fetchone()["id"]

            cursor.execute(
                "SELECT id FROM user_profiles WHERE user_id = %s",
                (user_id,),
            )
            stored_profile = cursor.fetchone()
            if stored_profile:
                profile_id = stored_profile["id"]
            else:
                cursor.execute(
                    """
                    INSERT INTO user_profiles
                        (user_id, nama, tanggal_lahir, mbti, golongan_darah,
                         hobi, ekspektasi, foto_filename, is_searching)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, '', %s)
                    RETURNING id
                    """,
                    (
                        user_id,
                        profile["nama"],
                        profile["tanggal_lahir"],
                        profile["mbti"],
                        profile["golongan_darah"],
                        profile["hobi"],
                        profile["ekspektasi"],
                        profile["is_searching"],
                    ),
                )
                profile_id = cursor.fetchone()["id"]

            if index <= PENDING_COUNT:
                cursor.execute(
                    "SELECT id FROM user_matches "
                    "WHERE user_id = %s AND match_status = 'PENDING' LIMIT 1",
                    (user_id,),
                )
                if cursor.fetchone() is None:
                    cursor.execute(
                        """
                        INSERT INTO user_matches
                            (profile_id, user_id, nama, tanggal_lahir, mbti,
                             golongan_darah, hobi, ekspektasi, foto_filename,
                             matched_partner_name, matched_partner_mbti,
                             matched_partner_goldar, compatibility_score,
                             match_status, connection_type)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, '',
                                'Menunggu kandidat', %s, %s, 0, 'PENDING', 'trial')
                        """,
                        (
                            profile_id,
                            user_id,
                            profile["nama"],
                            profile["tanggal_lahir"],
                            profile["mbti"],
                            profile["golongan_darah"],
                            profile["hobi"],
                            profile["ekspektasi"],
                            profile["mbti"],
                            profile["golongan_darah"],
                        ),
                    )

        cursor.execute(
            """
            SELECT COUNT(*) AS total
            FROM users u
            JOIN user_profiles p ON p.user_id = u.id
            WHERE u.username LIKE 'demo_member_%'
              AND u.role = 'user'
            """
        )
        seeded_profile_count = cursor.fetchone()["total"]
        cursor.execute(
            """
            SELECT COUNT(*) AS total
            FROM user_matches m
            JOIN users u ON u.id = m.user_id
            JOIN user_profiles p ON p.user_id = u.id
            WHERE u.username LIKE 'demo_member_%'
              AND m.match_status = 'PENDING'
              AND p.is_searching = TRUE
            """
        )
        seeded_pending_count = cursor.fetchone()["total"]
        if seeded_profile_count < USER_COUNT or seeded_pending_count < PENDING_COUNT:
            raise RuntimeError(
                "Verifikasi seed gagal: "
                f"{seeded_profile_count} profil dan {seeded_pending_count} kartu pending."
            )

        connection.commit()
        print(
            f"Seed tersimpan: {seeded_profile_count} akun/profil demo, "
            f"{seeded_pending_count} kartu pending."
        )
        print(f"Password semua akun demo: {DEMO_PASSWORD}")
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


if __name__ == "__main__":
    seed_demo_data()
