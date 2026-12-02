from main import get_db, predict_match_percentage


def migrate_match_scores():
    connection = get_db()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT id, tanggal_lahir, mbti, golongan_darah, hobi, ekspektasi,
                   partner_tanggal_lahir, partner_hobi, partner_bio, partner_ekspektasi,
                   matched_partner_mbti, matched_partner_goldar
            FROM user_matches
            ORDER BY id
            FOR UPDATE
        """)
        rows = cursor.fetchall()
        updated = 0
        skipped = 0
        for row in rows:
            partner_birth_date = row["partner_tanggal_lahir"]
            if not partner_birth_date:
                skipped += 1
                continue
            try:
                score = round(predict_match_percentage(
                    {
                        "tanggal_lahir": row["tanggal_lahir"],
                        "mbti": row["mbti"],
                        "golongan_darah": row["golongan_darah"],
                        "hobi": row["hobi"],
                        "ekspektasi": row["ekspektasi"],
                    },
                    {
                        "tanggal_lahir": partner_birth_date,
                        "mbti": row["matched_partner_mbti"],
                        "golongan_darah": row["matched_partner_goldar"],
                        "hobi": row["partner_hobi"] or "",
                        "bio": row["partner_bio"] or "",
                        "ekspektasi": row["partner_ekspektasi"] or "",
                    },
                ), 2)
            except ValueError:
                skipped += 1
                continue
            cursor.execute(
                "UPDATE user_matches SET compatibility_score = %s WHERE id = %s",
                (score, row["id"]),
            )
            updated += 1
        connection.commit()
        return updated, skipped
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


if __name__ == "__main__":
    updated_count, skipped_count = migrate_match_scores()
    print(
        f"Recalculated {updated_count} AI match scores; "
        f"skipped {skipped_count} rows without sufficient profile data."
    )
