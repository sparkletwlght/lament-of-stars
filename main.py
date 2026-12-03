import os
import shutil
import random
import hashlib
import uuid
import html
import csv
import io
import logging
import smtplib
import ssl
import asyncio
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from fastapi import BackgroundTasks, FastAPI, Request, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware
import psycopg
import joblib
import pandas as pd
from typing import Optional
from chat_encryption import ChatEncryptionError, decrypt_message, encrypt_message
from database import get_db
from model.goldar_compat import get_goldar_compat, get_goldar_profile
from model.matching_features import FEATURE_COLUMNS, build_match_features

app = FastAPI(title="Lament of Stars - AI Matchmaking & Security")
session_secret = os.getenv("SESSION_SECRET")
if not session_secret:
    raise RuntimeError("SESSION_SECRET belum dikonfigurasi.")

SESSION_TIMEOUT_SECONDS = int(os.getenv("SESSION_TIMEOUT_SECONDS", 1800))
REMEMBER_ME_TIMEOUT_SECONDS = int(os.getenv("REMEMBER_ME_TIMEOUT_SECONDS", 30 * 24 * 60 * 60))


@app.middleware("http")
async def session_timeout_middleware(request: Request, call_next):
    user = request.session.get("user")
    if user:
        now = int(time.time())
        remember_me = bool(request.session.get("remember_me", False))
        timeout = REMEMBER_ME_TIMEOUT_SECONDS if remember_me else SESSION_TIMEOUT_SECONDS
        last_activity = request.session.get("last_activity")
        if last_activity is not None and (now - int(last_activity)) > timeout:
            request.session.clear()
            if request.method == "GET" and not request.url.path.startswith(("/static", "/login", "/register", "/logout")):
                return RedirectResponse(
                    url="/login?error=Sesi kamu telah berakhir karena tidak ada aktivitas. Silakan masuk kembali.",
                    status_code=303,
                )
        else:
            request.session["last_activity"] = now
    return await call_next(request)


app.add_middleware(SessionMiddleware, secret_key=session_secret, max_age=REMEMBER_ME_TIMEOUT_SECONDS)
logger = logging.getLogger(__name__)


async def expired_chat_worker():
    while True:
        try:
            await asyncio.to_thread(purge_expired_chats)
        except psycopg.Error:
            logger.exception("Pembersihan chat Trial Match kedaluwarsa gagal.")
        await asyncio.sleep(60)


@app.on_event("startup")
async def start_expired_chat_worker():
    if os.getenv("VERCEL"):
        return
    app.state.expired_chat_task = asyncio.create_task(expired_chat_worker())


@app.on_event("shutdown")
async def stop_expired_chat_worker():
    task = getattr(app.state, "expired_chat_task", None)
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path("/tmp/uploads") if os.getenv("VERCEL") else BASE_DIR / "static" / "uploads"
try:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass

IMAGE_MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def resolve_image_mime_type(upload: UploadFile, extension: str) -> str:
    content_type = (upload.content_type or "").strip().lower()
    if content_type.startswith("image/"):
        return content_type
    return IMAGE_MIME_TYPES.get(extension.lower(), "application/octet-stream")


@app.get("/static/uploads/{filename}")
async def serve_uploaded_photo(filename: str):
    safe_name = os.path.basename(filename)
    if not safe_name or safe_name != filename:
        raise HTTPException(status_code=404, detail="Foto tidak ditemukan.")

    extension = os.path.splitext(safe_name)[1].lower()
    fallback_mime = IMAGE_MIME_TYPES.get(extension, "application/octet-stream")
    for candidate_path in (UPLOAD_DIR / safe_name, BASE_DIR / "static" / "uploads" / safe_name):
        if candidate_path.is_file():
            return Response(
                content=candidate_path.read_bytes(),
                media_type=fallback_mime,
                headers={"Cache-Control": "public, max-age=86400"},
            )

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT foto_data, foto_mime_type FROM user_profiles WHERE foto_filename = %s LIMIT 1",
            (safe_name,),
        )
        row = cursor.fetchone()
    finally:
        cursor.close()
        conn.close()

    if not row or not row.get("foto_data"):
        raise HTTPException(status_code=404, detail="Foto tidak ditemukan.")

    return Response(
        content=bytes(row["foto_data"]),
        media_type=row.get("foto_mime_type") or fallback_mime,
        headers={"Cache-Control": "public, max-age=86400"},
    )


app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


model_ai = joblib.load(
    Path(__file__).resolve().parent / "model" / "destiny_match_model.joblib"
)
if tuple(getattr(model_ai, "feature_names_in_", ())) != FEATURE_COLUMNS:
    raise RuntimeError("Model AI tidak cocok dengan skema fitur v2 aplikasi.")


class MatchProfile(BaseModel):
    nama: str
    tanggal_lahir: str
    mbti: str
    golongan_darah: str
    hobi: str
    ekspektasi: str


class MatchProfilePatch(BaseModel):
    nama: Optional[str] = None
    tanggal_lahir: Optional[str] = None
    mbti: Optional[str] = None
    golongan_darah: Optional[str] = None
    hobi: Optional[str] = None
    ekspektasi: Optional[str] = None


class AdminProfilePatch(BaseModel):
    nama: Optional[str] = None
    tanggal_lahir: Optional[str] = None
    mbti: Optional[str] = None
    golongan_darah: Optional[str] = None
    hobi: Optional[str] = None
    ekspektasi: Optional[str] = None
    is_searching: Optional[bool] = None


def get_mbti_types(cursor):
    cursor.execute(
        "SELECT code FROM mbti_types "
        "ORDER BY CASE category "
        "WHEN 'Analis' THEN 1 WHEN 'Diplomat' THEN 2 "
        "WHEN 'Pengawal' THEN 3 WHEN 'Penjelajah' THEN 4 END, code"
    )
    return [row["code"] for row in cursor.fetchall()]


def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()


def password_policy_error(password: str) -> Optional[str]:
    if len(password) < 12:
        return "Password harus berisi minimal 12 karakter."
    if not any(char.islower() for char in password):
        return "Password harus memiliki setidaknya satu huruf kecil."
    if not any(char.isupper() for char in password):
        return "Password harus memiliki setidaknya satu huruf besar."
    if not any(char.isdigit() for char in password):
        return "Password harus memiliki setidaknya satu angka."
    if not any(not char.isalnum() and not char.isspace() for char in password):
        return "Password harus memiliki setidaknya satu simbol."
    return None


def log_security_event(request: Request, event_type: str, username: str, desc: str, severity: str = "INFO"):
    try:
        conn = get_db()
        cursor = conn.cursor()
        ip = request.client.host if request.client else "unknown"
        cursor.execute(
            "INSERT INTO security_logs (event_type, ip_address, username_attempt, description, severity) VALUES (%s, %s, %s, %s, %s)",
            (event_type, ip, username, desc, severity)
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print("Log error:", e)

def purge_expired_chats():
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE user_matches
            SET match_status = 'EXPIRED'
            WHERE connection_type = 'trial'
              AND match_status = 'TRIAL'
              AND trial_expires_at IS NOT NULL
              AND trial_expires_at <= NOW()
        """)
        cursor.execute("""
            DELETE FROM chat_messages cm
            USING user_matches um
            WHERE um.id = cm.match_id
              AND um.connection_type = 'trial'
              AND um.match_status = 'EXPIRED'
        """)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def active_connection_count(cursor, user_id: int) -> int:
    cursor.execute("""
        SELECT COUNT(DISTINCT CONCAT(
                   LOWER(TRIM(CASE WHEN user_id = %s THEN matched_partner_name ELSE nama END)), '|',
                   LOWER(TRIM(CASE WHEN user_id = %s THEN matched_partner_mbti ELSE mbti END)), '|',
                   UPPER(TRIM(CASE WHEN user_id = %s THEN matched_partner_goldar ELSE golongan_darah END))
               )) AS total
        FROM user_matches
        WHERE (user_id = %s OR candidate_user_id = %s)
          AND match_status IN ('TRIAL', 'FIXED')
    """, (user_id, user_id, user_id, user_id, user_id))
    result = cursor.fetchone()
    return int(result["total"] if isinstance(result, dict) else result[0])


def profile_identity_key(name: str, mbti: str, golongan_darah: str) -> tuple:
    return tuple(
        str(value or "").strip().casefold()
        for value in (name, mbti, golongan_darah)
    )


def nav_context(user):
    if not user:
        return {
            "chat_count": 0,
            "unread_notifications": 0,
            "nav_profile": None
        }
    if user.get("role") == "admin":
        return {
            "chat_count": 0,
            "unread_notifications": 0,
            "nav_profile": None
        }
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT * FROM user_profiles WHERE user_id = %s",
            (user["id"],)
        )
        nav_profile = cursor.fetchone()
        count = active_connection_count(cursor, user["id"])
        cursor.execute(
            "SELECT COUNT(*) AS total FROM notifications WHERE user_id = %s AND is_read = FALSE",
            (user["id"],)
        )
        unread = cursor.fetchone()["total"]
        return {
            "chat_count": count,
            "unread_notifications": unread,
            "nav_profile": nav_profile
        }
    finally:
        cursor.close()
        conn.close()

def hitung_matrix_destiny(tgl_str: str) -> int:
    digits = [int(ch) for ch in tgl_str if ch.isdigit()]
    total = sum(digits)
    while total > 9:
        total = sum(int(d) for d in str(total))
    return total


LIFE_PATH_READINGS = {
    1: ("Inisiatif", "Mandiri dan terdorong untuk memulai sesuatu."),
    2: ("Kolaborasi", "Peka terhadap dinamika dan nyaman membangun kerja sama."),
    3: ("Ekspresi", "Cenderung menyalurkan gagasan lewat kreativitas dan komunikasi."),
    4: ("Struktur", "Menghargai konsistensi, rencana, dan rasa aman."),
    5: ("Eksplorasi", "Tertarik pada variasi, pengalaman baru, dan ruang bergerak."),
    6: ("Kepedulian", "Menaruh perhatian pada hubungan, dukungan, dan tanggung jawab."),
    7: ("Refleksi", "Cenderung mencari pemahaman mendalam dan waktu untuk berpikir."),
    8: ("Daya juang", "Berorientasi pada tujuan, pengelolaan, dan pencapaian."),
    9: ("Empati", "Mudah tertarik pada makna bersama dan kepedulian yang lebih luas."),
    11: ("Inspirasi", "Dalam numerologi, angka master ini dikaitkan dengan intuisi dan inspirasi."),
    22: ("Perwujudan", "Dalam numerologi, angka master ini dikaitkan dengan visi dan ketekunan."),
    33: ("Pelayanan", "Dalam numerologi, angka master ini dikaitkan dengan empati dan kepedulian."),
}

LIFE_PATH_GUIDES = {
    1: {
        "strengths": "Inisiatif, kemandirian, dan keberanian untuk memulai dapat menjadi modal saat menentukan arah.",
        "growth": "Latih kesabaran, dengarkan sudut pandang lain, dan izinkan diri meminta bantuan.",
        "relationships": "Perhatikan keseimbangan antara ruang pribadi dan keputusan yang dibuat bersama.",
        "prompt": "Kapan aku perlu memimpin, dan kapan lebih baik memberi ruang bagi orang lain?",
    },
    2: {
        "strengths": "Kepekaan, diplomasi, dan kemampuan bekerja sama dapat membantu merawat hubungan.",
        "growth": "Sampaikan kebutuhan dengan jelas; menjaga damai tidak harus berarti mengabaikan batas diri.",
        "relationships": "Bangun kedekatan lewat komunikasi timbal balik, bukan dengan menebak perasaan pasangan.",
        "prompt": "Apa yang ingin kusampaikan dengan jujur, meski terasa tidak nyaman?",
    },
    3: {
        "strengths": "Ekspresi, kreativitas, dan cara bercerita dapat membantu gagasan terasa hidup.",
        "growth": "Selesaikan satu hal sebelum berpindah ke hal baru dan beri ruang untuk percakapan yang serius.",
        "relationships": "Bagikan perasaan secara terbuka sekaligus sediakan waktu untuk mendengarkan.",
        "prompt": "Bagaimana aku bisa menyampaikan perasaan dengan lebih jelas dan utuh?",
    },
    4: {
        "strengths": "Konsistensi, ketelitian, dan kemampuan membangun kebiasaan dapat menciptakan rasa aman.",
        "growth": "Sisakan fleksibilitas ketika rencana berubah dan bedakan kehati-hatian dari kekakuan.",
        "relationships": "Tunjukkan kepedulian lewat tindakan, lalu bicarakan juga kebutuhan emosional secara langsung.",
        "prompt": "Bagian mana dari rencanaku yang bisa kubuat lebih lentur?",
    },
    5: {
        "strengths": "Rasa ingin tahu, kemampuan beradaptasi, dan keterbukaan pada pengalaman baru.",
        "growth": "Jaga komitmen yang sudah dipilih dan beri waktu pada keputusan sebelum mengejar perubahan berikutnya.",
        "relationships": "Bicarakan kebutuhan akan kebebasan bersama batas dan komitmen yang disepakati.",
        "prompt": "Perubahan apa yang sungguh kubutuhkan, dan mana yang hanya terasa menarik sesaat?",
    },
    6: {
        "strengths": "Perhatian, rasa tanggung jawab, dan kesediaan merawat hubungan.",
        "growth": "Hindari memikul semua beban atau menganggap dirimu bertanggung jawab atas pilihan orang lain.",
        "relationships": "Rawat kedekatan dengan saling memberi; ungkapkan kebutuhanmu, bukan hanya menebak kebutuhan pasangan.",
        "prompt": "Apa yang perlu kubagi atau kuminta agar hubungan terasa lebih seimbang?",
    },
    7: {
        "strengths": "Rasa ingin memahami, kebiasaan reflektif, dan perhatian pada makna di balik pengalaman.",
        "growth": "Jangan biarkan analisis menggantikan percakapan; bagikan pikiran sebelum menarik diri terlalu lama.",
        "relationships": "Jelaskan kapan kamu memerlukan waktu sendiri dan kapan siap kembali terhubung.",
        "prompt": "Hal apa yang sedang kupikirkan tetapi belum kubicarakan dengan orang terdekat?",
    },
    8: {
        "strengths": "Orientasi tujuan, ketegasan, dan kemampuan mengelola tanggung jawab.",
        "growth": "Periksa dampak ambisi pada istirahat, empati, dan kerja sama; keberhasilan tidak harus dikendalikan sendirian.",
        "relationships": "Sepakati tujuan bersama tanpa mengubah hubungan menjadi perlombaan atau transaksi.",
        "prompt": "Bagaimana aku bisa mengejar tujuan sambil tetap hadir bagi orang-orang penting?",
    },
    9: {
        "strengths": "Empati, kepedulian pada makna bersama, dan kemampuan melihat persoalan dari sudut yang luas.",
        "growth": "Tetapkan batas agar kepedulian tidak berubah menjadi kelelahan atau pengorbanan diri terus-menerus.",
        "relationships": "Berikan dukungan tanpa mengambil alih proses dan keputusan pasangan.",
        "prompt": "Di mana aku perlu menetapkan batas yang tetap penuh kepedulian?",
    },
    11: {
        "strengths": "Dalam numerologi, 11 sering dipakai sebagai simbol inspirasi dan kepekaan terhadap gagasan.",
        "growth": "Ubah intuisi menjadi langkah kecil yang bisa diperiksa; jangan tuntut diri untuk selalu punya jawaban.",
        "relationships": "Periksa asumsi lewat pertanyaan langsung dan beri ruang bagi kebutuhan yang berbeda.",
        "prompt": "Gagasan apa yang bisa kuterjemahkan menjadi tindakan realistis minggu ini?",
    },
    22: {
        "strengths": "Dalam numerologi, 22 sering dikaitkan dengan visi yang dibangun melalui rencana dan ketekunan.",
        "growth": "Pecah target besar menjadi langkah yang terukur dan terima bahwa kemajuan tidak selalu linear.",
        "relationships": "Bangun rencana bersama dengan pembagian tanggung jawab yang disepakati kedua pihak.",
        "prompt": "Apa satu langkah kecil yang bisa membuat rencana besar terasa lebih nyata?",
    },
    33: {
        "strengths": "Dalam numerologi, 33 sering dikaitkan dengan empati, dukungan, dan kepedulian.",
        "growth": "Jaga batas dan kebutuhan diri; membantu orang lain tidak berarti harus menyelesaikan semuanya.",
        "relationships": "Tawarkan dukungan sambil menghormati kemandirian dan pilihan masing-masing.",
        "prompt": "Bagaimana aku bisa peduli tanpa mengambil tanggung jawab yang bukan milikku?",
    },
}

MATRIX_DESTINY_READINGS = {
    1: ("Inisiatif", "Mencoba memulai dan mengarahkan langkah."),
    2: ("Kepekaan", "Mengamati, mendengar, dan membaca situasi."),
    3: ("Kreativitas", "Mengembangkan ide dan merawat hal yang penting."),
    4: ("Struktur", "Mencari batas, keteraturan, dan tanggung jawab."),
    5: ("Pembelajaran", "Membentuk pemahaman melalui nilai dan pengalaman."),
    6: ("Pilihan", "Menimbang nilai dan membangun hubungan yang selaras."),
    7: ("Arah", "Menjaga tekad sambil bergerak menuju tujuan."),
    8: ("Keseimbangan", "Mencari keberanian dan keseimbangan dalam bertindak."),
    9: ("Kebijaksanaan", "Memberi ruang untuk refleksi dan pemahaman diri."),
    10: ("Perubahan", "Beradaptasi saat keadaan dan kesempatan berubah."),
    11: ("Keteguhan", "Mengelola dorongan dengan kesabaran dan keberanian."),
    12: ("Sudut pandang", "Berhenti sejenak untuk melihat persoalan dari sisi lain."),
    13: ("Transformasi", "Menerima perubahan dan melepaskan pola yang tidak lagi berguna."),
    14: ("Harmoni", "Mencari ritme dan kompromi yang sehat."),
    15: ("Kesadaran", "Mengenali ambisi dan keterikatan agar pilihan tetap sadar."),
    16: ("Pembaruan", "Membangun kembali setelah asumsi atau rencana berubah."),
    17: ("Harapan", "Menjaga optimisme dan memberi ruang bagi inspirasi."),
    18: ("Intuisi", "Menghadapi ketidakpastian dengan kepekaan dan klarifikasi."),
    19: ("Vitalitas", "Membawa kehangatan, keterbukaan, dan semangat."),
    20: ("Evaluasi", "Meninjau pengalaman dan memberi kesempatan untuk memperbarui arah."),
    21: ("Integrasi", "Menghubungkan berbagai pengalaman menjadi pemahaman yang utuh."),
    22: ("Awal baru", "Bereksperimen dengan rasa ingin tahu sambil tetap memperhatikan batas."),
}

ZODIAC_ELEMENTS = {
    "Aries": ("Api", "berani dan berinisiatif"),
    "Leo": ("Api", "hangat dan ekspresif"),
    "Sagittarius": ("Api", "antusias dan suka menjelajah"),
    "Taurus": ("Bumi", "stabil dan praktis"),
    "Virgo": ("Bumi", "teliti dan teratur"),
    "Capricorn": ("Bumi", "tekun dan berorientasi tujuan"),
    "Gemini": ("Udara", "komunikatif dan ingin tahu"),
    "Libra": ("Udara", "diplomatis dan mencari keseimbangan"),
    "Aquarius": ("Udara", "mandiri dan berorientasi gagasan"),
    "Cancer": ("Air", "peduli dan peka"),
    "Scorpio": ("Air", "intens dan reflektif"),
    "Pisces": ("Air", "imajinatif dan empatik"),
}

ZODIAC_MODES = {
    "Aries": "Kardinal", "Cancer": "Kardinal", "Libra": "Kardinal", "Capricorn": "Kardinal",
    "Taurus": "Tetap", "Leo": "Tetap", "Scorpio": "Tetap", "Aquarius": "Tetap",
    "Gemini": "Mutable", "Virgo": "Mutable", "Sagittarius": "Mutable", "Pisces": "Mutable",
}

ZODIAC_ELEMENT_STYLES = {
    "Api": "inisiatif, semangat, dan aksi",
    "Bumi": "stabilitas, praktik, dan langkah konkret",
    "Udara": "ide, komunikasi, dan pertukaran perspektif",
    "Air": "emosi, intuisi, dan rasa aman",
}



MBTI_AXES = (
    ("Energi sosial (I/E)", 0, {
        "I": "lebih nyaman mengisi energi lewat waktu tenang atau interaksi terpilih",
        "E": "lebih nyaman mengisi energi lewat interaksi dan aktivitas bersama",
    }),
    ("Menerima informasi (S/N)", 1, {
        "S": "lebih memperhatikan fakta, pengalaman, dan detail konkret",
        "N": "lebih memperhatikan pola, hubungan ide, dan kemungkinan",
    }),
    ("Mengambil keputusan (T/F)", 2, {
        "T": "lebih mengutamakan konsistensi dan alasan saat menimbang pilihan",
        "F": "lebih mengutamakan nilai dan dampak pilihan pada orang saat menimbang",
    }),
    ("Gaya menjalani rencana (J/P)", 3, {
        "J": "lebih nyaman dengan rencana dan keputusan yang jelas",
        "P": "lebih nyaman menjaga opsi tetap terbuka dan beradaptasi",
    }),
)

MBTI_LETTER_NAMES = {
    "I": "Introversion", "E": "Extraversion",
    "S": "Sensing", "N": "Intuition",
    "T": "Thinking", "F": "Feeling",
    "J": "Judging", "P": "Perceiving",
}


def build_mbti_reflection(mbti):
    if not isinstance(mbti, str):
        return None
    mbti = mbti.strip().upper()
    if len(mbti) != 4 or any(letter not in MBTI_LETTER_NAMES for letter in mbti):
        return None

    return [
        {
            "label": label,
            "letter": mbti[index],
            "name": MBTI_LETTER_NAMES[mbti[index]],
            "description": descriptions[mbti[index]],
        }
        for label, index, descriptions in MBTI_AXES
    ]


def profile_identity_edit_state(existing_profile, submitted_values):
    if not existing_profile:
        return True, False

    edit_used = bool(existing_profile.get("identity_edit_used", False))
    identity_changed = any(
        existing_profile[field] != submitted_values[field]
        for field in ("nama", "tanggal_lahir", "golongan_darah")
    )
    if edit_used and identity_changed:
        return False, True
    return True, edit_used or identity_changed


def parse_birth_date(value):
    if not value:
        return None
    for date_format in ("%d-%m-%Y", "%Y-%m-%d", "%d-%m-%y"):
        try:
            return datetime.strptime(str(value).strip(), date_format)
        except ValueError:
            continue
    return None


def reduce_matrix_energy(value: int) -> int:
    while value > 22:
        value -= 22
    return value


def zodiac_sign_for_date(birth_date: datetime) -> str:
    month_day = (birth_date.month, birth_date.day)
    if (month_day >= (3, 21)) and (month_day <= (4, 19)):
        return "Aries"
    if (month_day >= (4, 20)) and (month_day <= (5, 20)):
        return "Taurus"
    if (month_day >= (5, 21)) and (month_day <= (6, 20)):
        return "Gemini"
    if (month_day >= (6, 21)) and (month_day <= (7, 22)):
        return "Cancer"
    if (month_day >= (7, 23)) and (month_day <= (8, 22)):
        return "Leo"
    if (month_day >= (8, 23)) and (month_day <= (9, 22)):
        return "Virgo"
    if (month_day >= (9, 23)) and (month_day <= (10, 22)):
        return "Libra"
    if (month_day >= (10, 23)) and (month_day <= (11, 21)):
        return "Scorpio"
    if (month_day >= (11, 22)) and (month_day <= (12, 21)):
        return "Sagittarius"
    if (month_day >= (12, 22)) or (month_day <= (1, 19)):
        return "Capricorn"
    if (month_day >= (1, 20)) and (month_day <= (2, 18)):
        return "Aquarius"
    return "Pisces"


def build_profile_insights(birth_date_value):
    birth_date = parse_birth_date(birth_date_value)
    if not birth_date:
        return None

    life_path = sum(int(digit) for digit in birth_date.strftime("%d%m%Y"))
    while life_path > 9 and life_path not in {11, 22, 33}:
        life_path = sum(int(digit) for digit in str(life_path))

    day_energy = reduce_matrix_energy(birth_date.day)
    month_energy = birth_date.month
    year_energy = reduce_matrix_energy(sum(int(digit) for digit in str(birth_date.year)))
    matrix_number = reduce_matrix_energy(day_energy + month_energy + year_energy)
    zodiac = zodiac_sign_for_date(birth_date)
    life_path_title, life_path_description = LIFE_PATH_READINGS[life_path]
    matrix_title, matrix_description = MATRIX_DESTINY_READINGS[matrix_number]
    zodiac_element, zodiac_description = ZODIAC_ELEMENTS[zodiac]
    matrix_components = [
        ("Hari", day_energy),
        ("Bulan", month_energy),
        ("Tahun", year_energy),
        ("Energi inti", matrix_number),
    ]

    return {
        "life_path": {
            "number": life_path,
            "title": life_path_title,
            "description": life_path_description,
            "guide": LIFE_PATH_GUIDES[life_path],
        },
        "matrix_destiny": {
            "number": matrix_number,
            "title": matrix_title,
            "description": matrix_description,
            "components": [
                {
                    "label": label,
                    "number": number,
                    "title": MATRIX_DESTINY_READINGS[number][0],
                    "description": MATRIX_DESTINY_READINGS[number][1],
                }
                for label, number in matrix_components
            ],
            "formula": "Energi hari yang direduksi + bulan + energi tahun (jumlah digit tahun yang direduksi); total di atas 22 dikurangi 22 sampai berada pada rentang 1–22.",
        },
        "zodiac": {
            "sign": zodiac,
            "element": zodiac_element,
            "mode": ZODIAC_MODES[zodiac],
            "description": zodiac_description,
        },
    }


def _compatibility_aspect(title, pair, summary, you, partner, strength, watchout,
                          question, note, rows=None):
    return {
        "title": title,
        "pair": pair,
        "summary": summary,
        "you": you,
        "partner": partner,
        "strength": strength,
        "watchout": watchout,
        "question": question,
        "note": note,
        "rows": rows or [],
    }


def build_zodiac_compatibility(owner_insights, partner_insights):
    owner = owner_insights.get("zodiac") if owner_insights else None
    partner = partner_insights.get("zodiac") if partner_insights else None
    if not owner or not partner:
        return _compatibility_aspect(
            "Zodiak", "Data belum lengkap",
            "Tanggal lahir salah satu profil belum tersedia untuk membaca pasangan zodiak.",
            "Zodiak belum tersedia.", "Zodiak belum tersedia.",
            "Lengkapi tanggal lahir yang valid pada profil.", "Jangan menyimpulkan kecocokan dari data yang belum lengkap.",
            "Informasi apa yang perlu kalian ketahui satu sama lain?",
            "Astrologi populer adalah bahan refleksi/hiburan, bukan metode ilmiah."
        )

    owner_element, partner_element = owner["element"], partner["element"]
    same_element = owner_element == partner_element
    same_mode = owner["mode"] == partner["mode"]
    if same_element:
        summary = (
            f"Keduanya berunsur {owner_element}; astrologi populer mengaitkannya dengan "
            f"{ZODIAC_ELEMENT_STYLES[owner_element]}."
        )
        strength = "Gaya dasar yang mirip bisa memudahkan kalian memahami ritme satu sama lain."
    else:
        summary = (
            f"Unsur {owner_element} ({ZODIAC_ELEMENT_STYLES[owner_element]}) bertemu "
            f"{partner_element} ({ZODIAC_ELEMENT_STYLES[partner_element]}): fokus dan cara "
            "mengekspresikan kebutuhan mungkin berbeda."
        )
        strength = "Perbedaan gaya dapat membuka sudut pandang baru bila dibicarakan dengan terbuka."
    if same_mode:
        watchout = (
            f"Keduanya bertipe {owner['mode']}; cara memulai atau mempertahankan ritme bisa serupa, "
            "jadi perhatikan agar kebutuhan yang sama-sama kuat tetap dinegosiasikan."
        )
    else:
        watchout = (
            f"Modalitas {owner['mode']} dan {partner['mode']} bisa membuat tempo mengambil inisiatif "
            "atau beradaptasi terasa berbeda."
        )
    return _compatibility_aspect(
        "Zodiak",
        f"{owner['sign']} ({owner_element}/{owner['mode']}) × {partner['sign']} ({partner_element}/{partner['mode']})",
        summary,
        f"{owner['sign']} dikaitkan secara populer dengan {owner['description']}.",
        f"{partner['sign']} dikaitkan secara populer dengan {partner['description']}.",
        strength,
        watchout,
        "Saat gaya kalian berbeda, bentuk dukungan seperti apa yang terasa paling nyaman?",
        "Unsur dan modalitas berasal dari astrologi populer; tidak menentukan perilaku atau keberhasilan hubungan."
    )


def build_mbti_compatibility(owner_mbti, partner_mbti):
    valid_mbti = lambda value: (
        isinstance(value, str) and len(value) == 4
        and all(letter.upper() in MBTI_LETTER_NAMES for letter in value)
    )
    if not valid_mbti(owner_mbti) or not valid_mbti(partner_mbti):
        return _compatibility_aspect(
            "MBTI", "Data belum lengkap",
            "Pilih tipe MBTI yang valid pada kedua profil untuk membandingkan preferensi.",
            f"Tipe kamu: {owner_mbti or 'belum tersedia'}.",
            f"Tipe kandidat: {partner_mbti or 'belum tersedia'}.",
            "Gunakan hasil sebagai pembuka percakapan tentang preferensi.", "Hindari memberi label tetap pada diri sendiri atau pasangan.",
            "Situasi apa yang paling menggambarkan cara kalian mengambil keputusan?",
            "MBTI menjelaskan preferensi yang dilaporkan, bukan diagnosis atau ukuran kecocokan."
        )

    owner_mbti, partner_mbti = owner_mbti.upper(), partner_mbti.upper()
    rows = []
    shared_axes = []
    different_axes = []
    for label, index, descriptions in MBTI_AXES:
        owner_letter, partner_letter = owner_mbti[index], partner_mbti[index]
        shared = owner_letter == partner_letter
        if shared:
            shared_axes.append(label)
            dynamic = (
                f"Kalian sama-sama cenderung {descriptions[owner_letter]}; "
                "pastikan kebutuhan masing-masing tetap ditanyakan, bukan diasumsikan."
            )
        else:
            different_axes.append(label)
            dynamic = (
                f"Kamu cenderung {descriptions[owner_letter]}, sedangkan kandidat "
                f"{descriptions[partner_letter]}; sepakati cara komunikasi yang nyaman untuk keduanya."
            )
        rows.append({
            "label": label,
            "you": f"{owner_letter} · {MBTI_LETTER_NAMES[owner_letter]}",
            "partner": f"{partner_letter} · {MBTI_LETTER_NAMES[partner_letter]}",
            "dynamic": dynamic,
        })

    shared_summary = ", ".join(shared_axes) if shared_axes else "tidak ada sumbu yang sama"
    different_summary = ", ".join(different_axes) if different_axes else "tidak ada sumbu yang berbeda"
    return _compatibility_aspect(
        "MBTI",
        f"{owner_mbti} × {partner_mbti}",
        f"Ada {len(shared_axes)} dari 4 preferensi yang sama; kesamaan: {shared_summary}.",
        f"Tipe kamu {owner_mbti}.",
        f"Tipe kandidat {partner_mbti}.",
        f"Kesamaan pada {shared_summary} bisa menjadi titik temu untuk menyusun kebiasaan bersama.",
        f"Perbedaan pada {different_summary} adalah hal yang perlu dikomunikasikan, bukan tanda tidak cocok.",
        "Ketika kalian punya preferensi berbeda, kompromi seperti apa yang terasa adil untuk berdua?",
        "Tiap sumbu MBTI adalah kecenderungan, bukan kemampuan mutlak. Orang dapat berperilaku berbeda menurut konteks.",
        rows
    )


def build_blood_type_compatibility(owner_blood_type, partner_blood_type):
    owner = str(owner_blood_type or "").strip().upper() or "belum tersedia"
    partner = str(partner_blood_type or "").strip().upper() or "belum tersedia"
    owner_profile = get_goldar_profile(owner)
    partner_profile = get_goldar_profile(partner)
    owner_description = (
        f"{owner_profile['title']}. Sifat: {owner_profile['traits']} "
        f"Gaya romantis: {owner_profile['romantic_style']}"
        if owner_profile else "Arketipe belum tersedia."
    )
    partner_description = (
        f"{partner_profile['title']}. Sifat: {partner_profile['traits']} "
        f"Gaya romantis: {partner_profile['romantic_style']}"
        if partner_profile else "Arketipe belum tersedia."
    )
    score_summary = (
        f"Skor fitur golongan darah untuk model: {get_goldar_compat(owner, partner)}."
        if owner_profile and partner_profile
        else "Skor fitur golongan darah belum tersedia karena data belum lengkap."
    )
    return _compatibility_aspect(
        "Golongan darah",
        f"{owner} × {partner}",
        f"{score_summary} Arketipe hiburan: {owner} ({owner_profile['title'] if owner_profile else 'belum tersedia'}) × "
        f"{partner} ({partner_profile['title'] if partner_profile else 'belum tersedia'}).",
        f"Tipe {owner}: {owner_description}",
        f"Tipe {partner}: {partner_description}",
        "Arketipe ini dapat menjadi ice-breaker untuk saling bercerita, bukan dasar menilai seseorang.",
        "Jangan menjadikan golongan darah dasar menilai watak, memilih pasangan, atau mengabaikan pengalaman nyata.",
        "Bagian arketipe mana yang terasa sesuai atau tidak sesuai dengan pengalamanmu sendiri?",
        "Teori kepribadian dan kecocokan golongan darah tidak didukung bukti ilmiah yang kuat; tidak ada skor pasangan yang valid."
    )


def build_life_path_compatibility(owner_insights, partner_insights):
    owner = owner_insights.get("life_path") if owner_insights else None
    partner = partner_insights.get("life_path") if partner_insights else None
    if not owner or not partner:
        return _compatibility_aspect(
            "Life Path", "Data belum lengkap",
            "Tanggal lahir kedua profil dibutuhkan untuk membandingkan Life Path.",
            "Life Path belum tersedia.", "Life Path belum tersedia.",
            "Lengkapi tanggal lahir valid di profil.", "Jangan menafsirkan data kosong sebagai ketidakcocokan.",
            "Apa nilai dan tujuan yang paling penting buat masing-masing?",
            "Numerologi adalah sistem kepercayaan/hiburan; bukan alat ukur ilmiah kepribadian."
        )

    same_number = owner["number"] == partner["number"]
    if same_number:
        summary = (
            f"Kalian sama-sama memiliki Life Path {owner['number']} ({owner['title']}), "
            "sehingga tema refleksinya beririsan."
        )
        strength = f"Tema {owner['title'].lower()} dapat menjadi bahasa bersama saat menetapkan prioritas."
        watchout = "Kemiripan juga dapat memperkuat blind spot yang sama; cari masukan dan sudut pandang lain."
    else:
        summary = (
            f"Life Path {owner['number']} ({owner['title']}) bertemu "
            f"{partner['number']} ({partner['title']}); narasi numerologi memberi dua tema refleksi berbeda."
        )
        strength = (
            f"Kamu membawa tema {owner['title'].lower()}, sementara kandidat membawa "
            f"{partner['title'].lower()}; perbedaan bisa memperluas cara melihat masalah."
        )
        watchout = "Hindari mengunci seseorang pada angka; tanyakan apakah deskripsi ini benar-benar terasa relevan."
    return _compatibility_aspect(
        "Life Path",
        f"{owner['number']} · {owner['title']} × {partner['number']} · {partner['title']}",
        summary,
        f"Angka {owner['number']} · {owner['title']}: {owner['description']}",
        f"Angka {partner['number']} · {partner['title']}: {partner['description']}",
        strength,
        watchout,
        "Tujuan atau rutinitas apa yang ingin kalian dukung satu sama lain?",
        "Angka dihitung dari jumlah digit tanggal lahir; angka master 11, 22, dan 33 dipertahankan. Interpretasi bukan prediksi ilmiah."
    )


def build_matrix_destiny_compatibility(owner_insights, partner_insights):
    owner = owner_insights.get("matrix_destiny") if owner_insights else None
    partner = partner_insights.get("matrix_destiny") if partner_insights else None
    if not owner or not partner:
        return _compatibility_aspect(
            "Matrix Destiny", "Data belum lengkap",
            "Tanggal lahir kedua profil dibutuhkan untuk menghitung energi inti.",
            "Energi Matrix belum tersedia.", "Energi Matrix belum tersedia.",
            "Lengkapi tanggal lahir valid di profil.", "Jangan menyimpulkan kecocokan dari perhitungan yang belum lengkap.",
            "Pola apa yang paling ingin kalian pahami dalam hubungan?",
            "Ini pembacaan ringkas energi tanggal lahir, bukan bagan Matrix Destiny lengkap atau penilaian ilmiah."
        )

    rows = []
    same_components = []
    for owner_component, partner_component in zip(owner["components"], partner["components"]):
        same = owner_component["number"] == partner_component["number"]
        if same:
            same_components.append(owner_component["label"])
            dynamic = f"Keduanya memiliki energi {owner_component['number']} pada posisi ini."
        else:
            dynamic = (
                f"Energi {owner_component['number']} dan {partner_component['number']} berbeda; "
                "gunakan sebagai pertanyaan refleksi, bukan penentu perilaku."
            )
        rows.append({
            "label": owner_component["label"],
            "you": f"{owner_component['number']} · {owner_component['title']}: {owner_component['description']}",
            "partner": f"{partner_component['number']} · {partner_component['title']}: {partner_component['description']}",
            "dynamic": dynamic,
        })

    core_same = owner["number"] == partner["number"]
    shared_text = ", ".join(same_components) if same_components else "belum ada posisi yang sama"
    if core_same:
        summary = f"Energi inti kalian sama-sama {owner['number']} · {owner['title']}."
        strength = "Tema inti bersama dapat menjadi titik refleksi untuk menyelaraskan arah."
        watchout = "Kesamaan simbolik bukan jaminan; tetap perhatikan kebutuhan dan tindakan nyata."
    else:
        summary = (
            f"Energi inti {owner['number']} · {owner['title']} bertemu "
            f"{partner['number']} · {partner['title']}."
        )
        strength = "Energi inti berbeda dapat memunculkan perspektif baru saat berdiskusi."
        watchout = "Jangan memaksa angka menjelaskan konflik; utamakan konteks, komunikasi, dan batas pribadi."
    return _compatibility_aspect(
        "Matrix Destiny",
        f"Inti {owner['number']} · {owner['title']} × {partner['number']} · {partner['title']}",
        f"{summary} Posisi yang angkanya sama: {shared_text}.",
        f"Profilmu: energi inti {owner['number']} · {owner['title']}.",
        f"Profil kandidat: energi inti {partner['number']} · {partner['title']}.",
        strength,
        watchout,
        "Nilai atau kebiasaan apa yang ingin kalian bangun bersama?",
        owner["formula"] + " Peta ini membandingkan energi hari, bulan, tahun, dan inti; bukan keseluruhan diagram 22 energi.",
        rows
    )


def build_compatibility_map(owner_profile, partner_profile):
    owner_insights = owner_profile.get("insights") if owner_profile else None
    partner_insights = partner_profile.get("insights") if partner_profile else None
    return {
        "aspects": [
            build_zodiac_compatibility(owner_insights, partner_insights),
            build_mbti_compatibility(
                owner_profile.get("mbti") if owner_profile else None,
                partner_profile.get("mbti") if partner_profile else None,
            ),
            build_blood_type_compatibility(
                owner_profile.get("blood_type") if owner_profile else None,
                partner_profile.get("blood_type") if partner_profile else None,
            ),
            build_life_path_compatibility(owner_insights, partner_insights),
            build_matrix_destiny_compatibility(owner_insights, partner_insights),
        ]
    }


def predict_match_percentage(owner_profile: dict, partner_profile: dict) -> float:
    owner_insights = build_profile_insights(owner_profile.get("tanggal_lahir"))
    partner_insights = build_profile_insights(partner_profile.get("tanggal_lahir"))
    features = build_match_features(
        owner_profile, partner_profile, owner_insights, partner_insights
    )
    feature_frame = pd.DataFrame(
        [[features[column] for column in FEATURE_COLUMNS]],
        columns=FEATURE_COLUMNS,
    )
    positive_class_index = list(model_ai.classes_).index(1)
    return float(model_ai.predict_proba(feature_frame)[0][positive_class_index] * 100)


def rank_candidates(owner_profile: dict, candidates: list):
    ranked_candidates = []
    for candidate in candidates:
        probability = predict_match_percentage(owner_profile, candidate)
        ranked_candidates.append((candidate, probability))
    return sorted(
        ranked_candidates,
        key=lambda result: (-result[1], result[0].get("sort_id", result[0]["id"]))
    )


def add_match_notification(cursor, user_id: int, match_id: int, partner_name: str):
    cursor.execute(
        "INSERT INTO notifications (user_id, match_id, message) VALUES (%s, %s, %s)",
        (user_id, match_id, f"Jendela Trial Match dengan {partner_name} telah dibuka selama 24 jam.")
    )


def send_match_email(recipient: str, username: str, partner_name: str, expires_at: datetime):
    host = os.getenv("SMTP_HOST")
    sender = os.getenv("SMTP_FROM")
    if not host or not sender:
        logger.info("SMTP belum dikonfigurasi; notifikasi lokal tersimpan untuk user %s.", username)
        return

    subject = "Jendela Trial Match Lament of Stars terbuka"
    safe_username = html.escape(username)
    safe_partner = html.escape(partner_name)
    expires_text = expires_at.strftime("%d-%m-%Y %H:%M")
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        f"Hai {username}, Trial Match dengan {partner_name} terbuka selama 24 jam "
        f"hingga {expires_text}. Buka halaman Chat Lament of Stars untuk memulai."
    )
    message.add_alternative(f"""
        <!doctype html>
        <html lang="id">
          <body style="margin:0;background:#0d0714;color:#fdf4ff;font-family:Arial,sans-serif;padding:32px">
            <main style="max-width:560px;margin:auto;background:#1e1226;border:1px solid #be3848;border-radius:16px;padding:28px">
              <p style="color:#ffd58a;letter-spacing:2px">LAMENT OF STARS</p>
              <h1 style="color:#fda4af">Satu bintang baru terhubung ✨</h1>
              <p>Hai {safe_username}, jendela Trial Match dengan <strong>{safe_partner}</strong> telah terbuka.</p>
              <p>Waktu trial berakhir pada <strong>{expires_text}</strong>.</p>
              <p><a href="{html.escape(os.getenv('APP_BASE_URL', 'http://127.0.0.1:8000').rstrip('/') + '/chat', quote=True)}"
                    style="display:inline-block;background:#be3848;color:white;padding:12px 18px;border-radius:8px;text-decoration:none">
                    Buka Chat
                 </a></p>
              <p style="color:#d3c9df">Jika SMTP belum tersedia di lingkungan lokal, notifikasi tetap muncul di aplikasi.</p>
            </main>
          </body>
        </html>
    """, subtype="html")

    try:
        port = int(os.getenv("SMTP_PORT", "587"))
        timeout = float(os.getenv("SMTP_TIMEOUT", "10"))
        if os.getenv("SMTP_USE_SSL", "false").lower() == "true":
            with smtplib.SMTP_SSL(host, port, timeout=timeout, context=ssl.create_default_context()) as server:
                if os.getenv("SMTP_USER"):
                    server.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD", ""))
                server.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=timeout) as server:
                server.ehlo()
                if os.getenv("SMTP_STARTTLS", "true").lower() == "true":
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                if os.getenv("SMTP_USER"):
                    server.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD", ""))
                server.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError):
        logger.exception("Gagal mengirim email Trial Match kepada user %s.", username)


def run_matching_for_profile(user_id: int):
    purge_expired_chats()
    conn = get_db()
    cursor = conn.cursor()
    emails_to_send = []
    try:
        cursor.execute(
            "SELECT user_id FROM user_profiles WHERE is_searching = TRUE AND user_id <> %s ORDER BY user_id",
            (user_id,)
        )
        candidate_user_ids = {row["user_id"] for row in cursor.fetchall()}
        lock_ids = sorted(candidate_user_ids | {user_id})
        placeholders = ", ".join(["%s"] * len(lock_ids))
        cursor.execute(
            f"SELECT id FROM users WHERE id IN ({placeholders}) ORDER BY id FOR UPDATE",
            tuple(lock_ids)
        )
        cursor.fetchall()
        cursor.execute("SELECT id, username, email FROM users WHERE id = %s", (user_id,))
        user = cursor.fetchone()
        cursor.execute(
            "SELECT * FROM user_profiles WHERE user_id = %s AND is_searching = TRUE FOR UPDATE",
            (user_id,)
        )
        profile = cursor.fetchone()
        if not user or not profile:
            conn.rollback()
            return

        cursor.execute("""
            SELECT id, nama, tanggal_lahir, mbti, golongan_darah, hobi, bio
            FROM candidates_pool ORDER BY id
        """)
        candidates = [
            {
                **row, "candidate_pool_id": row["id"], "candidate_user_id": None,
                "source": "pool", "sort_id": row["id"]
            }
            for row in cursor.fetchall()
        ]
        cursor.execute("""
            SELECT up.user_id AS id, up.nama, up.tanggal_lahir, up.mbti,
                   up.golongan_darah, up.hobi, up.ekspektasi, u.email, u.username
            FROM user_profiles up
            JOIN users u ON u.id = up.user_id
            WHERE up.user_id <> %s AND up.is_searching = TRUE
            ORDER BY up.user_id
        """, (user_id,))
        user_candidates = [
            row for row in cursor.fetchall() if row["id"] in candidate_user_ids
        ]
        candidates.extend({
            **row, "candidate_pool_id": None, "candidate_user_id": row["id"],
            "source": "user", "sort_id": row["id"]
        } for row in user_candidates)
        unique_candidates = {}
        for candidate in candidates:
            identity = profile_identity_key(
                candidate["nama"], candidate["mbti"], candidate["golongan_darah"]
            )
            previous = unique_candidates.get(identity)
            if previous is None or (
                candidate["candidate_user_id"] is not None
                and previous["candidate_user_id"] is None
            ):
                unique_candidates[identity] = candidate
        candidates = list(unique_candidates.values())

        ranked = rank_candidates(profile, candidates)

        cursor.execute("""
            SELECT candidate_pool_id, candidate_user_id, user_id,
                   matched_partner_name, matched_partner_mbti, matched_partner_goldar,
                   nama, mbti, golongan_darah
            FROM user_matches
            WHERE user_id = %s OR candidate_user_id = %s
        """, (user_id, user_id))
        existing_rows = cursor.fetchall()
        seen_pool_ids = {
            row["candidate_pool_id"] for row in existing_rows
            if row["user_id"] == user_id and row["candidate_pool_id"] is not None
        }
        seen_user_ids = {
            row["candidate_user_id"] for row in existing_rows
            if row["user_id"] == user_id and row["candidate_user_id"] is not None
        }
        seen_user_ids.update(
            row["user_id"] for row in existing_rows
            if row["candidate_user_id"] == user_id
        )
        seen_profile_keys = {
            profile_identity_key(
                row["matched_partner_name"], row["matched_partner_mbti"],
                row["matched_partner_goldar"]
            ) if row["user_id"] == user_id else profile_identity_key(
                row["nama"], row["mbti"], row["golongan_darah"]
            )
            for row in existing_rows
        }

        ranked_candidate_user_ids = sorted({
            candidate["candidate_user_id"]
            for candidate, _ in ranked
            if candidate["candidate_user_id"] is not None
        })
        candidate_counts = {}
        if ranked_candidate_user_ids:
            candidate_placeholders = ", ".join(["%s"] * len(ranked_candidate_user_ids))
            cursor.execute(f"""
                SELECT users.id,
                       (SELECT COUNT(*) FROM user_matches um
                        WHERE (um.user_id = users.id OR um.candidate_user_id = users.id)
                          AND um.match_status IN ('TRIAL', 'FIXED')) AS total
                FROM users
                WHERE users.id IN ({candidate_placeholders})
            """, tuple(ranked_candidate_user_ids))
            candidate_counts = {row["id"]: int(row["total"]) for row in cursor.fetchall()}

        current_count = active_connection_count(cursor, user_id)
        cursor.execute(
            "SELECT id FROM user_matches WHERE user_id = %s AND match_status = 'PENDING' "
            "ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE",
            (user_id,)
        )
        pending = cursor.fetchone()
        matched_count = 0

        if not ranked and not pending:
            cursor.execute("""
                INSERT INTO user_matches
                (profile_id, user_id, nama, tanggal_lahir, mbti, golongan_darah, hobi,
                 ekspektasi, foto_filename, matched_partner_name, matched_partner_mbti,
                 matched_partner_goldar, compatibility_score, match_status, connection_type)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'Menunggu kandidat',
                        %s, %s, 0, 'PENDING', 'trial')
            """, (
                profile["id"], user_id, profile["nama"], profile["tanggal_lahir"],
                profile["mbti"], profile["golongan_darah"], profile["hobi"],
                profile["ekspektasi"], profile["foto_filename"], profile["mbti"],
                profile["golongan_darah"]
            ))

        for candidate, score in ranked:
            if current_count >= 5:
                break
            candidate_identity = profile_identity_key(
                candidate["nama"], candidate["mbti"], candidate["golongan_darah"]
            )
            if candidate_identity in seen_profile_keys:
                continue
            if candidate["candidate_pool_id"] is not None:
                if candidate["candidate_pool_id"] in seen_pool_ids:
                    continue
            else:
                candidate_user_id = candidate["candidate_user_id"]
                if candidate_user_id in seen_user_ids or candidate_counts.get(candidate_user_id, 0) >= 5:
                    continue

            expires_at = datetime.now(timezone.utc) + timedelta(hours=24)
            if pending and matched_count == 0:
                cursor.execute("""
                    UPDATE user_matches
                    SET profile_id = %s, nama = %s, tanggal_lahir = %s, mbti = %s,
                        golongan_darah = %s, hobi = %s, ekspektasi = %s,
                        foto_filename = %s, matched_partner_name = %s,
                        matched_partner_mbti = %s, matched_partner_goldar = %s,
                        partner_tanggal_lahir = %s, partner_hobi = %s,
                        partner_bio = %s, partner_ekspektasi = %s,
                        compatibility_score = %s, match_status = 'TRIAL',
                        connection_type = 'trial', trial_expires_at = %s,
                        candidate_pool_id = %s, candidate_user_id = %s, created_at = NOW()
                    WHERE id = %s
                """, (
                    profile["id"], profile["nama"], profile["tanggal_lahir"], profile["mbti"],
                    profile["golongan_darah"], profile["hobi"], profile["ekspektasi"],
                    profile["foto_filename"], candidate["nama"], candidate["mbti"],
                    candidate["golongan_darah"], candidate["tanggal_lahir"],
                    candidate["hobi"], candidate.get("bio", ""),
                    candidate.get("ekspektasi", ""), round(score, 2), expires_at,
                    candidate["candidate_pool_id"], candidate["candidate_user_id"], pending["id"]
                ))
                match_id = pending["id"]
                pending = None
            else:
                cursor.execute("""
                    INSERT INTO user_matches
                    (profile_id, user_id, candidate_pool_id, candidate_user_id, nama,
                     tanggal_lahir, mbti, golongan_darah, hobi, ekspektasi, foto_filename,
                     matched_partner_name, matched_partner_mbti, matched_partner_goldar,
                     partner_tanggal_lahir, partner_hobi, partner_bio, partner_ekspektasi,
                     compatibility_score, match_status, connection_type, trial_expires_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, 'TRIAL', 'trial', %s)
                    RETURNING id
                """, (
                    profile["id"], user_id, candidate["candidate_pool_id"],
                    candidate["candidate_user_id"], profile["nama"], profile["tanggal_lahir"],
                    profile["mbti"], profile["golongan_darah"], profile["hobi"],
                    profile["ekspektasi"], profile["foto_filename"], candidate["nama"],
                    candidate["mbti"], candidate["golongan_darah"],
                    candidate["tanggal_lahir"], candidate["hobi"],
                    candidate.get("bio", ""), candidate.get("ekspektasi", ""),
                    round(score, 2), expires_at
                ))
                match_id = cursor.fetchone()["id"]

            add_match_notification(cursor, user_id, match_id, candidate["nama"])
            emails_to_send.append((user["email"], user["username"], candidate["nama"], expires_at))
            candidate_user_id = candidate["candidate_user_id"]
            if candidate_user_id is not None:
                add_match_notification(cursor, candidate_user_id, match_id, profile["nama"])
                emails_to_send.append((
                    candidate["email"], candidate["username"], profile["nama"], expires_at
                ))
                candidate_counts[candidate_user_id] = candidate_counts.get(candidate_user_id, 0) + 1
                seen_user_ids.add(candidate_user_id)
            else:
                seen_pool_ids.add(candidate["candidate_pool_id"])
            seen_profile_keys.add(candidate_identity)
            current_count += 1
            matched_count += 1

        conn.commit()
    except Exception:
        conn.rollback()
        logger.exception("Matching gagal untuk user_id=%s.", user_id)
        raise
    finally:
        cursor.close()
        conn.close()

    for recipient, username, partner_name, expires_at in emails_to_send:
        send_match_email(recipient, username, partner_name, expires_at)


# --- HALAMAN HOME (GOLDEN HOUR / SUNSET THEME) ---
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    user = request.session.get("user")
    return templates.TemplateResponse(request, "index.html", {"user": user, **nav_context(user)})

# --- AUTH: REGISTER & LOGIN ---
@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse(request, "register.html", {"user": None})

@app.post("/register")
async def register_post(request: Request, username: str = Form(...), email: str = Form(...), password: str = Form(...)):
    password_error = password_policy_error(password)
    if password_error:
        return templates.TemplateResponse(
            request,
            "register.html",
            {"user": None, "error": password_error, "username": username, "email": email},
            status_code=400
        )

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO users (username, email, password_hash, role) VALUES (%s, %s, %s, 'user')",
            (username, email, hash_password(password))
        )
        conn.commit()
        log_security_event(request, "REGISTER_SUCCESS", username, "Akun pengguna baru berhasil dibuat.", "INFO")
        return RedirectResponse(url="/login?msg=Registrasi berhasil! Silakan masuk.", status_code=303)
    except psycopg.errors.UniqueViolation:
        log_security_event(request, "REGISTER_FAILED", username, "Percobaan registrasi duplikat username/email.", "WARNING")
        return templates.TemplateResponse(request, "register.html", {"user": None, "error": "Username atau email sudah terdaftar."})
    finally:
        cursor.close()
        conn.close()

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, msg: str = None, error: str = None):
    return templates.TemplateResponse(request, "login.html", {"user": None, "msg": msg, "error": error})

@app.post("/login")
async def login_post(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    remember_me: Optional[str] = Form(None),
):
    # Deteksi pola injeksi sederhana untuk dicatat di Security Logs
    if any(char in username for char in ["'", '"', ";", "--"]):
        log_security_event(request, "SQLI_PROBE_DETECTED", username, "Terdeteksi karakter mencurigakan pada form login!", "CRITICAL")
        return RedirectResponse(url="/login?error=Input tidak valid terdeteksi sistem keamanan.", status_code=303)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE username = %s AND password_hash = %s", (username, hash_password(password)))
    user = cursor.fetchone()
    cursor.close()
    conn.close()

    if not user:
        log_security_event(request, "LOGIN_FAILED", username, "Percobaan login gagal (kredensial salah).", "WARNING")
        return RedirectResponse(url="/login?error=Username atau password salah!", status_code=303)

    request.session["user"] = {"id": user["id"], "username": user["username"], "role": user["role"]}
    request.session["remember_me"] = bool(remember_me)
    request.session["last_activity"] = int(time.time())
    log_security_event(request, "LOGIN_SUCCESS", username, f"Login berhasil sebagai {user['role']}.", "INFO")

    if user["role"] == "admin":
        return RedirectResponse(url="/admin", status_code=303)
    return RedirectResponse(url="/match", status_code=303)

@app.get("/logout")
async def logout(request: Request):
    user = request.session.get("user")
    if user:
        log_security_event(request, "LOGOUT", user["username"], "Pengguna keluar dari sesi.", "INFO")
    request.session.clear()
    return RedirectResponse(url="/login?msg=Kamu telah keluar.", status_code=303)

# --- HALAMAN MATCHMAKING USER (STARRY NIGHT & RAIN TRANSITION) ---
@app.get("/match", response_class=HTMLResponse)
async def match_page(
    request: Request,
    background_tasks: BackgroundTasks,
    error: str = None,
    msg: str = None
):
    user = request.session.get("user")
    if not user:
        return RedirectResponse(url="/login?error=Silakan login terlebih dahulu untuk mengakses ruang takdir.", status_code=303)
    if user.get("role") == "admin":
        return RedirectResponse(url="/admin", status_code=303)

    purge_expired_chats()

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM user_profiles WHERE user_id = %s", (user["id"],))
    profile = cursor.fetchone()
    cursor.execute(
        """
        SELECT um.*,
               COALESCE(up.nama, cp.nama, um.matched_partner_name) AS partner_name,
               COALESCE(up.tanggal_lahir, cp.tanggal_lahir) AS partner_birth_date,
               COALESCE(up.mbti, cp.mbti, um.matched_partner_mbti) AS partner_mbti,
               COALESCE(up.golongan_darah, cp.golongan_darah, um.matched_partner_goldar) AS partner_blood_type,
               up.foto_filename AS partner_photo_filename
        FROM user_matches um
        LEFT JOIN candidates_pool cp ON cp.id = um.candidate_pool_id
        LEFT JOIN user_profiles up ON up.user_id = um.candidate_user_id
        WHERE um.user_id = %s AND um.match_status IN ('PENDING', 'TRIAL', 'FIXED')
        ORDER BY um.created_at DESC, um.compatibility_score DESC
        """,
        (user["id"],)
    )
    matches = cursor.fetchall()
    mbti_types = get_mbti_types(cursor)
    total_slots = active_connection_count(cursor, user["id"])
    cursor.close()
    conn.close()

    owner_birth_date = profile.get("tanggal_lahir") if profile else (
        matches[0].get("tanggal_lahir") if matches else None
    )
    profile_analysis = build_profile_insights(owner_birth_date)
    owner_profile = profile or (matches[0] if matches else {})
    mbti_reflection = build_mbti_reflection(owner_profile.get("mbti"))
    blood_type = owner_profile.get("golongan_darah")
    for m in matches:
        m["owner_profile_analysis"] = profile_analysis
        m["partner_profile_analysis"] = build_profile_insights(m.get("partner_birth_date"))
        m["owner_goldar_profile"] = get_goldar_profile(blood_type)
        m["partner_goldar_profile"] = get_goldar_profile(m.get("partner_blood_type"))
        m["goldar_feature_score"] = (
            get_goldar_compat(blood_type, m["partner_blood_type"])
            if m["match_status"] != "PENDING"
            and m["owner_goldar_profile"]
            and m["partner_goldar_profile"]
            else None
        )

    has_connected_match = any(m["match_status"] in ("TRIAL", "FIXED") for m in matches)
    profile_values = {
        key: profile[key]
        for key in ("nama", "tanggal_lahir", "mbti", "golongan_darah", "hobi", "ekspektasi", "foto_filename")
    } if profile else {}
    if profile and total_slots < 5:
        background_tasks.add_task(run_matching_for_profile, user["id"])
    return templates.TemplateResponse(request, "match.html", {
        "user": user,
        "matches": matches,
        "profile": profile,
        "profile_analysis": profile_analysis,
        "mbti_reflection": mbti_reflection,
        "blood_type": blood_type,
        "goldar_profile": get_goldar_profile(blood_type),
        "profile_values": profile_values,
        "total_slots": total_slots,
        "has_connected_match": has_connected_match,
        "mbti_types": mbti_types,
        "error": error,
        "msg": msg,
        **nav_context(user)
    })

@app.post("/match/create")
async def create_match(
    request: Request,
    background_tasks: BackgroundTasks,
    nama: str = Form(...),
    tanggal_lahir: str = Form(...),
    mbti: str = Form(...),
    golongan_darah: str = Form(...),
    hobi: str = Form(...),
    ekspektasi: str = Form(...),
    foto: Optional[UploadFile] = File(None)
):
    user = request.session.get("user")
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    if user.get("role") == "admin":
        return RedirectResponse(url="/admin", status_code=303)

    nama = nama.strip()
    tanggal_lahir = tanggal_lahir.strip()
    mbti = mbti.strip().upper()
    golongan_darah = golongan_darah.strip().upper()
    hobi = hobi.strip()
    ekspektasi = ekspektasi.strip()
    if not all((nama, tanggal_lahir, mbti, golongan_darah, hobi, ekspektasi)):
        return RedirectResponse(url="/match?error=Semua%20kolom%20wajib%20diisi.", status_code=303)
    if len(nama) > 100 or len(hobi) > 100:
        return RedirectResponse(
            url="/match?error=Nama%20dan%20hobi%20maksimal%20100%20karakter.",
            status_code=303
        )

    try:
        datetime.strptime(tanggal_lahir, "%d-%m-%Y")
    except ValueError:
        return RedirectResponse(
            url="/match?error=Tanggal%20lahir%20harus%20valid%20dengan%20format%20DD-MM-YYYY.",
            status_code=303
        )

    conn = get_db()
    cursor = conn.cursor()
    stored_filename = None
    file_path = None
    try:
        cursor.execute("SELECT id FROM users WHERE id = %s FOR UPDATE", (user["id"],))
        if not cursor.fetchone():
            conn.rollback()
            return RedirectResponse(url="/login", status_code=303)
        mbti_types = get_mbti_types(cursor)
        if mbti not in mbti_types:
            return RedirectResponse(url="/match?error=Pilih%20tipe%20MBTI%20yang%20tersedia.", status_code=303)
        if golongan_darah not in {"A", "B", "AB", "O"}:
            return RedirectResponse(url="/match?error=Pilih%20golongan%20darah%20yang%20valid.", status_code=303)
        cursor.execute("SELECT * FROM user_profiles WHERE user_id = %s", (user["id"],))
        existing_profile = cursor.fetchone()
        identity_edit_allowed, identity_edit_used = profile_identity_edit_state(
            existing_profile,
            {
                "nama": nama,
                "tanggal_lahir": tanggal_lahir,
                "golongan_darah": golongan_darah,
            },
        )
        if not identity_edit_allowed:
            conn.rollback()
            return RedirectResponse(
                url="/match?error=Nama,%20tanggal%20lahir,%20dan%20golongan%20darah%20sudah%20dikunci.",
                status_code=303
            )

        if foto and foto.filename:
            original_filename = os.path.basename(foto.filename)
            extension = os.path.splitext(original_filename)[1].lower()
            if extension not in {".jpg", ".jpeg", ".png", ".gif", ".webp"} or foto.size == 0:
                return RedirectResponse(
                    url="/match?error=Unggah%20foto%20JPG,%20PNG,%20GIF,%20atau%20WEBP%20yang%20tidak%20kosong.",
                    status_code=303
                )
            foto_bytes = await foto.read()
            if not foto_bytes:
                return RedirectResponse(
                    url="/match?error=Unggah%20foto%20JPG,%20PNG,%20GIF,%20atau%20WEBP%20yang%20tidak%20kosong.",
                    status_code=303
                )
            if len(foto_bytes) > 5 * 1024 * 1024:
                return RedirectResponse(url="/match?error=Ukuran%20foto%20maksimal%205%20MB.", status_code=303)
            foto_mime_type = resolve_image_mime_type(foto, extension)
            stored_filename = f"{uuid.uuid4().hex}{extension}"
            file_path = str(UPLOAD_DIR / stored_filename)
            try:
                with open(file_path, "wb") as buffer:
                    buffer.write(foto_bytes)
            except OSError:
                file_path = None
        elif existing_profile:
            stored_filename = existing_profile["foto_filename"]
            foto_bytes = existing_profile.get("foto_data")
            foto_mime_type = existing_profile.get("foto_mime_type")
        else:
            return RedirectResponse(url="/match?error=Foto%20wajah%20wajib%20diunggah%20untuk%20profil%20pertama.", status_code=303)

        cursor.execute("""
            INSERT INTO user_profiles
            (user_id, nama, tanggal_lahir, mbti, golongan_darah, hobi, ekspektasi,
             foto_filename, foto_data, foto_mime_type, is_searching, identity_edit_used)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                nama = EXCLUDED.nama, tanggal_lahir = EXCLUDED.tanggal_lahir,
                mbti = EXCLUDED.mbti, golongan_darah = EXCLUDED.golongan_darah,
                hobi = EXCLUDED.hobi, ekspektasi = EXCLUDED.ekspektasi,
                foto_filename = EXCLUDED.foto_filename,
                foto_data = COALESCE(EXCLUDED.foto_data, user_profiles.foto_data),
                foto_mime_type = COALESCE(EXCLUDED.foto_mime_type, user_profiles.foto_mime_type),
                is_searching = TRUE,
                identity_edit_used = EXCLUDED.identity_edit_used,
                updated_at = CURRENT_TIMESTAMP
        """, (
            user["id"], nama, tanggal_lahir, mbti, golongan_darah, hobi,
            ekspektasi, stored_filename, foto_bytes, foto_mime_type, identity_edit_used
        ))
        conn.commit()
    except Exception:
        conn.rollback()
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
        raise
    finally:
        cursor.close()
        conn.close()

    background_tasks.add_task(run_matching_for_profile, user["id"])
    return RedirectResponse(url="/match?msg=Profil%20tersimpan%20permanen.%20AI%20sedang%20mencari%20kecocokan.", status_code=303)

@app.get("/profile", response_class=HTMLResponse)
async def profile_page(request: Request):
    user = request.session.get("user")
    if not user:
        return RedirectResponse(
            url="/login?error=Silakan%20login%20untuk%20melihat%20profil.",
            status_code=303
        )
    if user.get("role") == "admin":
        return RedirectResponse(url="/admin", status_code=303)

    context = nav_context(user)
    return templates.TemplateResponse(request, "profile.html", {
        "user": user,
        "profile": context["nav_profile"],
        **context
    })

# --- CHAT HUB: TRIAL MATCH DAN FIXED MATCH ---
@app.get("/chat", response_class=HTMLResponse)
async def chat_page(request: Request, background_tasks: BackgroundTasks, msg: str = None):
    user = request.session.get("user")
    if not user:
        return RedirectResponse(url="/login?error=Silakan%20login%20untuk%20membuka%20Chat.", status_code=303)
    if user.get("role") == "admin":
        return RedirectResponse(url="/admin", status_code=303)

    purge_expired_chats()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT um.*, owner.username AS owner_username,
               partner.username AS candidate_username
        FROM user_matches um
        JOIN users owner ON owner.id = um.user_id
        LEFT JOIN users partner ON partner.id = um.candidate_user_id
        WHERE (um.user_id = %s OR um.candidate_user_id = %s)
          AND um.match_status IN ('TRIAL', 'FIXED')
        ORDER BY um.created_at DESC, um.compatibility_score DESC
    """, (user["id"], user["id"]))
    matches = cursor.fetchall()
    cursor.execute("""
        SELECT id, message, created_at
        FROM notifications
        WHERE user_id = %s AND is_read = FALSE
        ORDER BY created_at DESC LIMIT 10
    """, (user["id"],))
    notification_rows = cursor.fetchall()
    notifications = []
    seen_notification_messages = set()
    for notification in notification_rows:
        if notification["message"] in seen_notification_messages:
            continue
        seen_notification_messages.add(notification["message"])
        notifications.append(notification)
    if notifications:
        cursor.execute(
            "UPDATE notifications SET is_read = TRUE WHERE user_id = %s AND is_read = FALSE",
            (user["id"],)
        )
        conn.commit()

    active_count = active_connection_count(cursor, user["id"])
    cursor.execute("SELECT id FROM user_profiles WHERE user_id = %s AND is_searching = TRUE", (user["id"],))
    has_profile = cursor.fetchone() is not None
    cursor.close()
    conn.close()

    unique_matches = {}
    for match in matches:
        viewer_is_owner = match["user_id"] == user["id"]
        match["partner_name"] = match["matched_partner_name"] if viewer_is_owner else match["nama"]
        match["partner_mbti"] = match["matched_partner_mbti"] if viewer_is_owner else match["mbti"]
        match["partner_goldar"] = match["matched_partner_goldar"] if viewer_is_owner else match["golongan_darah"]
        match["viewer_is_owner"] = viewer_is_owner
        identity = profile_identity_key(
            match["partner_name"], match["partner_mbti"], match["partner_goldar"]
        )
        previous = unique_matches.get(identity)
        if previous is None or (
            previous["connection_type"] == "trial"
            and match["connection_type"] == "fixed"
        ):
            unique_matches[identity] = match

    trial_matches = []
    fixed_matches = []
    for match in unique_matches.values():
        if match["connection_type"] == "trial":
            trial_matches.append(match)
        else:
            fixed_matches.append(match)

    if has_profile and active_count < 5:
        background_tasks.add_task(run_matching_for_profile, user["id"])

    return templates.TemplateResponse(request, "chat.html", {
        "user": user,
        "trial_matches": trial_matches,
        "fixed_matches": fixed_matches,
        "active_count": active_count,
        "notifications": notifications,
        "msg": msg,
        "has_connections": bool(matches),
        **nav_context(user)
    })


def accessible_match(cursor, match_id: int, user_id: int, lock: bool = False):
    lock_clause = " FOR UPDATE" if lock else ""
    cursor.execute(f"""
        SELECT * FROM user_matches
        WHERE id = %s AND (user_id = %s OR candidate_user_id = %s)
        {lock_clause}
    """, (match_id, user_id, user_id))
    return cursor.fetchone()


@app.get("/api/chat/{match_id}")
async def get_chat_history(match_id: int, request: Request):
    user = request.session.get("user")
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})
    if user.get("role") == "admin":
        return JSONResponse(status_code=403, content={"error": "Chat tidak tersedia untuk akun administrator."})

    purge_expired_chats()
    conn = get_db()
    cursor = conn.cursor()
    match = accessible_match(cursor, match_id, user["id"])
    if not match or match["match_status"] not in ("TRIAL", "FIXED"):
        cursor.close()
        conn.close()
        return JSONResponse(status_code=404, content={"error": "Match tidak ditemukan atau sudah berakhir"})
    cursor.execute("""
        SELECT sender_role, sender_user_id, message, encryption_version,
               TO_CHAR(created_at, 'HH24:MI') AS time
        FROM chat_messages WHERE match_id = %s ORDER BY id ASC
    """, (match_id,))
    messages = cursor.fetchall()
    try:
        for item in messages:
            if item["encryption_version"] != 1:
                raise ChatEncryptionError("Chat row has not been encrypted.")
            item["message"] = decrypt_message(item["message"])
            if item["sender_user_id"] is not None:
                item["sender_role"] = "me" if item["sender_user_id"] == user["id"] else "partner"
            else:
                item["sender_role"] = "partner" if item["sender_role"] == "partner" else "me"
            item.pop("sender_user_id", None)
    except ChatEncryptionError:
        logger.exception("Riwayat chat tidak dapat didekripsi.")
        cursor.close()
        conn.close()
        return JSONResponse(
            status_code=503,
            content={"error": "Chat belum terenkripsi atau kunci enkripsi tidak valid."},
        )
    cursor.close()
    conn.close()
    return JSONResponse(content={"messages": messages})


@app.post("/api/chat/{match_id}")
async def post_chat_message(match_id: int, request: Request):
    user = request.session.get("user")
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})
    if user.get("role") == "admin":
        return JSONResponse(status_code=403, content={"error": "Chat tidak tersedia untuk akun administrator."})

    data = await request.json()
    user_msg = data.get("message", "").strip()
    if not user_msg:
        return JSONResponse(status_code=400, content={"error": "Pesan kosong"})
    if len(user_msg) > 4000:
        return JSONResponse(status_code=413, content={"error": "Pesan maksimal 4000 karakter"})
    try:
        encrypted_user_message = encrypt_message(user_msg)
    except ChatEncryptionError:
        logger.exception("Enkripsi chat tidak tersedia; pesan tidak disimpan.")
        return JSONResponse(
            status_code=503,
            content={"error": "Enkripsi chat belum dikonfigurasi; pesan tidak disimpan."},
        )

    purge_expired_chats()
    conn = get_db()
    cursor = conn.cursor()
    try:
        match = accessible_match(cursor, match_id, user["id"], lock=True)
        if not match or match["match_status"] not in ("TRIAL", "FIXED"):
            conn.rollback()
            return JSONResponse(status_code=404, content={"error": "Match tidak ditemukan atau sudah berakhir"})
        if match["connection_type"] == "trial" and (
            not match["trial_expires_at"]
            or match["trial_expires_at"] <= datetime.now(timezone.utc)
        ):
            conn.rollback()
            return JSONResponse(status_code=410, content={"error": "Waktu Trial Match telah berakhir"})

        cursor.execute("""
            INSERT INTO chat_messages
                (match_id, sender_user_id, sender_role, message, encryption_version)
            VALUES (%s, %s, 'user', %s, 1)
        """, (match_id, user["id"], encrypted_user_message))

        bot_reply = None
        if match["candidate_user_id"] is None:
            replies = [
                f"Hai! Sebagai seorang {match['matched_partner_mbti']}, aku senang banget dapat pesanmu.",
                "Wah, kita sefrekuensi! Cerita lebih banyak yuk.",
                "Rasanya pilihan mak comblang AI kali ini tidak meleset ya."
            ]
            bot_reply = random.choice(replies)
            cursor.execute(
                "INSERT INTO chat_messages "
                "(match_id, sender_role, message, encryption_version) "
                "VALUES (%s, 'partner', %s, 1)",
                (match_id, encrypt_message(bot_reply))
            )
        conn.commit()
        return JSONResponse(content={
            "reply": bot_reply,
            "time": datetime.now().strftime("%H:%M"),
            "sender_role": "me"
        })
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@app.post("/api/match/{match_id}/promote")
async def promote_match(match_id: int, request: Request):
    user = request.session.get("user")
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})
    if user.get("role") == "admin":
        return JSONResponse(status_code=403, content={"error": "Fitur koneksi tidak tersedia untuk akun administrator."})

    conn = get_db()
    cursor = conn.cursor()
    try:
        match = accessible_match(cursor, match_id, user["id"], lock=True)
        if not match:
            conn.rollback()
            return JSONResponse(status_code=404, content={"error": "Match tidak ditemukan"})
        if match["match_status"] != "TRIAL" or match["connection_type"] != "trial":
            conn.rollback()
            return JSONResponse(status_code=409, content={"error": "Hanya Trial Match aktif yang dapat dipromosikan"})
        if (
            not match["trial_expires_at"]
            or match["trial_expires_at"] <= datetime.now(timezone.utc)
        ):
            conn.rollback()
            return JSONResponse(status_code=410, content={"error": "Waktu Trial Match telah berakhir"})
        cursor.execute("""
            UPDATE user_matches
            SET connection_type = 'fixed', match_status = 'FIXED',
                trial_expires_at = NULL
            WHERE id = %s
        """, (match_id,))
        conn.commit()
        return JSONResponse(content={"status": "fixed", "id": match_id})
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@app.post("/api/match/{match_id}/contact")
async def reveal_match_contact(match_id: int, request: Request):
    user = request.session.get("user")
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})
    if user.get("role") == "admin":
        return JSONResponse(status_code=403, content={"error": "Fitur koneksi tidak tersedia untuk akun administrator."})

    conn = get_db()
    cursor = conn.cursor()
    try:
        match = accessible_match(cursor, match_id, user["id"], lock=True)
        if not match:
            conn.rollback()
            return JSONResponse(status_code=404, content={"error": "Match tidak ditemukan"})
        if match["match_status"] != "FIXED":
            conn.rollback()
            return JSONResponse(status_code=409, content={"error": "Kontak hanya dapat dibagikan pada Fixed Match"})
        if match["candidate_user_id"] is None:
            conn.rollback()
            return JSONResponse(status_code=409, content={"error": "Kandidat pool tidak memiliki akun kontak"})

        field = "owner_shared_contact" if match["user_id"] == user["id"] else "candidate_shared_contact"
        cursor.execute(f"UPDATE user_matches SET {field} = TRUE WHERE id = %s", (match_id,))
        cursor.execute("""
            SELECT owner_shared_contact, candidate_shared_contact, user_id, candidate_user_id
            FROM user_matches WHERE id = %s
        """, (match_id,))
        consent = cursor.fetchone()
        contact_email = None
        shared = consent["owner_shared_contact"] and consent["candidate_shared_contact"]
        if shared:
            other_user_id = (
                consent["candidate_user_id"] if consent["user_id"] == user["id"]
                else consent["user_id"]
            )
            cursor.execute("SELECT email FROM users WHERE id = %s", (other_user_id,))
            contact_email = cursor.fetchone()["email"]
        conn.commit()
        return JSONResponse(content={
            "shared": shared,
            "contact_email": contact_email,
            "message": "Kontak dibagikan setelah kedua pihak menyetujui."
            if shared else "Persetujuan tersimpan. Kontak akan terbuka setelah pasangan menyetujui."
        })
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

# --- API MATCH PROFILE (READ, UPDATE, PARTIAL UPDATE, DELETE) ---
@app.get("/api/match/{match_id}")
async def api_get_match(match_id: int, request: Request):
    user = request.session.get("user")
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    conn = get_db()
    cursor = conn.cursor()
    if user["role"] == "admin":
        cursor.execute("SELECT * FROM user_matches WHERE id = %s", (match_id,))
    else:
        cursor.execute(
            "SELECT * FROM user_matches WHERE id = %s AND user_id = %s",
            (match_id, user["id"])
        )
    match = cursor.fetchone()
    cursor.close()
    conn.close()
    if not match:
        return JSONResponse(status_code=404, content={"error": "Match tidak ditemukan"})
    return match


def update_match_profile(match_id: int, user: dict, values: dict):
    conn = get_db()
    cursor = conn.cursor()
    try:
        if user["role"] == "admin":
            cursor.execute("SELECT id FROM user_matches WHERE id = %s", (match_id,))
        else:
            cursor.execute(
                "SELECT id FROM user_matches WHERE id = %s AND user_id = %s",
                (match_id, user["id"])
            )
        if not cursor.fetchone():
            return JSONResponse(status_code=404, content={"error": "Match tidak ditemukan"})

        updates = ", ".join(f"{field} = %s" for field in values)
        params = list(values.values()) + [match_id]
        cursor.execute(
            f"UPDATE user_matches SET {updates} WHERE id = %s",
            tuple(params)
        )
        conn.commit()
        return JSONResponse(content={"status": "updated", "id": match_id})
    finally:
        cursor.close()
        conn.close()


def validate_match_profile_values(values: dict):
    if not values or any(value is None or not value.strip() for value in values.values()):
        return JSONResponse(
            status_code=422,
            content={"error": "Profil harus berisi nilai teks yang tidak kosong"}
        )
    return None


@app.put("/api/match/{match_id}")
async def api_replace_match(match_id: int, profile: MatchProfile, request: Request):
    user = request.session.get("user")
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    values = profile.dict()
    validation_error = validate_match_profile_values(values)
    if validation_error:
        return validation_error
    return update_match_profile(match_id, user, values)


@app.patch("/api/match/{match_id}")
async def api_patch_match(match_id: int, profile: MatchProfilePatch, request: Request):
    user = request.session.get("user")
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    values = profile.dict(exclude_unset=True)
    validation_error = validate_match_profile_values(values)
    if validation_error:
        return validation_error
    return update_match_profile(match_id, user, values)


@app.options("/api/match/{match_id}")
async def api_match_options(match_id: int):
    return Response(
        status_code=204,
        headers={
            "Allow": "GET, PUT, PATCH, DELETE, OPTIONS",
            "Accept-Patch": "application/json"
        }
    )


# --- DELETE MATCH (USER & ADMIN) ---
@app.delete("/api/match/{match_id}")
async def api_delete_match(match_id: int, request: Request, background_tasks: BackgroundTasks):
    user = request.session.get("user")
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    conn = get_db()
    cursor = conn.cursor()
    try:
        if user["role"] == "admin":
            cursor.execute("DELETE FROM user_matches WHERE id = %s", (match_id,))
            conn.commit()
            log_security_event(
                request, "ADMIN_DELETE_CARD", user["username"],
                f"Admin menghapus kartu match ID #{match_id}.", "INFO"
            )
            return JSONResponse(content={"status": "deleted"})

        match = accessible_match(cursor, match_id, user["id"], lock=True)
        if not match:
            conn.rollback()
            return JSONResponse(status_code=404, content={"error": "Match tidak ditemukan"})
        affected_users = {match["user_id"]}
        if match["candidate_user_id"] is not None:
            affected_users.add(match["candidate_user_id"])
        cursor.execute(
            "DELETE FROM chat_messages WHERE match_id = %s",
            (match_id,)
        )
        cursor.execute("""
            UPDATE user_matches
            SET match_status = 'REJECTED', trial_expires_at = NULL
            WHERE id = %s
        """, (match_id,))
        conn.commit()
        for affected_user_id in affected_users:
            background_tasks.add_task(run_matching_for_profile, affected_user_id)
        return JSONResponse(content={"status": "deleted"})
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

# --- DASHBOARD ADMIN (RBAC: KELOLA SEMUA CARD + SECURITY AUDIT LOGS) ---
@app.get("/admin", response_class=HTMLResponse)
async def admin_dashboard(request: Request):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        # Catat upaya akses ilegal ke panel admin di security_logs!
        actor = user["username"] if user else "Anonymous"
        log_security_event(request, "UNAUTHORIZED_ADMIN_ACCESS", actor, "Percobaan akses tidak sah ke halaman Admin Dashboard!", "CRITICAL")
        return RedirectResponse(url="/login?error=Akses ditolak! Halaman ini khusus Administrator.", status_code=303)

    purge_expired_chats()
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT um.*, u.username as owner_username
        FROM user_matches um
        JOIN users u ON um.user_id = u.id
        ORDER BY um.created_at DESC
    """)
    all_matches = cursor.fetchall()
    trial_match_count = sum(match["match_status"] == "TRIAL" for match in all_matches)
    fixed_match_count = sum(match["match_status"] == "FIXED" for match in all_matches)

    cursor.execute("SELECT id, username, role FROM users WHERE role = 'user'")
    all_users = cursor.fetchall()
    mbti_types = get_mbti_types(cursor)

    cursor.close()
    conn.close()

    return templates.TemplateResponse(request, "admin.html", {
        "user": user,
        "all_matches": all_matches,
        "trial_match_count": trial_match_count,
        "fixed_match_count": fixed_match_count,
        "all_users": all_users,
        "mbti_types": mbti_types,
        **nav_context(user)
    })


def valid_log_severity(severity):
    return severity is None or severity in {"INFO", "WARNING", "CRITICAL"}


@app.get("/admin/logs", response_class=HTMLResponse)
async def admin_security_logs_page(
    request: Request,
    severity: Optional[str] = None,
    page: int = 1,
):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        return RedirectResponse(url="/login?error=Akses%20ditolak.", status_code=303)
    if not valid_log_severity(severity):
        return JSONResponse(status_code=422, content={"error": "Filter severity tidak valid."})

    page_size = 50
    page = max(1, page)
    where_clause = " WHERE severity = %s" if severity else ""
    params = (severity,) if severity else ()
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT COUNT(*) AS total FROM security_logs{where_clause}", params)
        total_logs = int(cursor.fetchone()["total"])
        page_count = max(1, (total_logs + page_size - 1) // page_size)
        page = min(page, page_count)
        cursor.execute(
            "SELECT id, created_at, severity, event_type, ip_address, "
            "username_attempt, description FROM security_logs"
            f"{where_clause} ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
            (*params, page_size, (page - 1) * page_size),
        )
        logs = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()

    return templates.TemplateResponse(request, "admin_logs.html", {
        "user": user,
        "logs": logs,
        "severity": severity,
        "total_logs": total_logs,
        "page": page,
        "page_count": page_count,
        **nav_context(user)
    })


def _csv_safe_cell(value):
    text = "" if value is None else str(value)
    if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{text}"
    return text


@app.get("/admin/logs/export")
async def export_admin_security_logs(request: Request, severity: Optional[str] = None):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        return RedirectResponse(url="/login?error=Akses%20ditolak.", status_code=303)
    if not valid_log_severity(severity):
        return JSONResponse(status_code=422, content={"error": "Filter severity tidak valid."})

    where_clause = " WHERE severity = %s" if severity else ""
    params = (severity,) if severity else ()
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id, created_at, severity, event_type, ip_address, "
            "username_attempt, description FROM security_logs"
            f"{where_clause} ORDER BY created_at DESC, id DESC",
            params,
        )
    except Exception:
        cursor.close()
        conn.close()
        raise

    def csv_rows():
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow([
            "id", "created_at", "severity", "event_type",
            "ip_address", "username_attempt", "description",
        ])
        yield "\ufeff" + buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)
        try:
            while rows := cursor.fetchmany(500):
                for row in rows:
                    writer.writerow([
                        _csv_safe_cell(row[field])
                        for field in (
                            "id", "created_at", "severity", "event_type",
                            "ip_address", "username_attempt", "description",
                        )
                    ])
                    yield buffer.getvalue()
                    buffer.seek(0)
                    buffer.truncate(0)
        finally:
            cursor.close()
            conn.close()

    return StreamingResponse(
        csv_rows(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="security-logs.csv"'},
    )


@app.get("/admin/profiles", response_class=HTMLResponse)
async def admin_profiles_page(request: Request):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        return RedirectResponse(url="/login?error=Akses%20ditolak.", status_code=303)

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT up.*, u.username, u.email,
                   (SELECT COUNT(*) FROM user_matches um
                    WHERE um.user_id = u.id
                      AND um.match_status IN ('PENDING', 'TRIAL', 'FIXED')) AS active_matches
            FROM user_profiles up
            JOIN users u ON u.id = up.user_id
            WHERE u.role = 'user'
            ORDER BY up.updated_at DESC, up.id DESC
        """)
        profiles = cursor.fetchall()
        cursor.execute("""
            SELECT u.id, u.username
            FROM users u
            LEFT JOIN user_profiles up ON up.user_id = u.id
            WHERE u.role = 'user' AND up.id IS NULL
            ORDER BY u.username
        """)
        users_without_profile = cursor.fetchall()
        mbti_types = get_mbti_types(cursor)
    finally:
        cursor.close()
        conn.close()

    return templates.TemplateResponse(request, "admin_profiles.html", {
        "user": user,
        "profiles": profiles,
        "users_without_profile": users_without_profile,
        "mbti_types": mbti_types,
        **nav_context(user)
    })


@app.get("/admin/ai-predictions", response_class=HTMLResponse)
async def admin_ai_predictions_page(
    request: Request,
    user_id: Optional[int] = None,
    user_a_id: Optional[int] = None,
    user_b_id: Optional[int] = None,
):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        return RedirectResponse(url="/login?error=Akses%20ditolak.", status_code=303)

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT up.user_id AS id, u.username, up.nama, up.tanggal_lahir,
                   up.mbti, up.golongan_darah, up.hobi, up.ekspektasi
            FROM user_profiles up
            JOIN users u ON u.id = up.user_id
            WHERE u.role = 'user' AND up.is_searching = TRUE
            ORDER BY up.nama, u.username
        """)
        profiles = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()

    owner_profile = next(
        (profile for profile in profiles if profile["id"] == user_id),
        None,
    ) if user_id is not None else (profiles[0] if profiles else None)
    if user_id is not None and owner_profile is None:
        raise HTTPException(status_code=404, detail="Profil aktif tidak ditemukan.")

    predictions = []
    if owner_profile:
        for candidate in profiles:
            if candidate["id"] == owner_profile["id"]:
                continue
            prediction = dict(candidate)
            prediction["percentage"] = round(
                predict_match_percentage(owner_profile, candidate), 1
            )
            prediction["goldar_feature_score"] = get_goldar_compat(
                owner_profile["golongan_darah"], candidate["golongan_darah"]
            )
            candidate_goldar_profile = get_goldar_profile(candidate["golongan_darah"])
            prediction["goldar_archetype"] = (
                candidate_goldar_profile["title"] if candidate_goldar_profile else ""
            )
            predictions.append(prediction)
        predictions.sort(
            key=lambda result: (
                -result["percentage"],
                result["nama"].casefold(),
                result["id"],
            )
        )

    pair_prediction = None
    if user_a_id is not None and user_b_id is not None:
        user_a = next((profile for profile in profiles if profile["id"] == user_a_id), None)
        user_b = next((profile for profile in profiles if profile["id"] == user_b_id), None)
        if user_a and user_b:
            pair_percentage = round(predict_match_percentage(user_a, user_b), 1)
            pair_prediction = {
                "user_a": user_a,
                "user_b": user_b,
                "percentage": pair_percentage,
                "is_compatible": pair_percentage >= 50.0,
                "goldar_score": get_goldar_compat(user_a["golongan_darah"], user_b["golongan_darah"]),
            }

    return templates.TemplateResponse(request, "admin_ai_predictions.html", {
        "user": user,
        "profiles": profiles,
        "owner_profile": owner_profile,
        "predictions": predictions,
        "pair_prediction": pair_prediction,
        "user_a_id": user_a_id,
        "user_b_id": user_b_id,
        **nav_context(user)
    })


@app.get("/admin/card-list", response_class=HTMLResponse)
async def admin_pending_cards_page(request: Request):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        return RedirectResponse(url="/login?error=Akses%20ditolak.", status_code=303)

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT um.id AS match_id, um.user_id, u.username, u.email,
                   COALESCE(up.nama, um.nama) AS nama,
                   COALESCE(up.tanggal_lahir, um.tanggal_lahir) AS tanggal_lahir,
                   COALESCE(up.mbti, um.mbti) AS mbti,
                   COALESCE(up.golongan_darah, um.golongan_darah) AS golongan_darah,
                   COALESCE(up.hobi, um.hobi) AS hobi,
                   COALESCE(up.ekspektasi, um.ekspektasi) AS ekspektasi,
                   COALESCE(up.foto_filename, um.foto_filename) AS foto_filename,
                   up.is_searching, um.created_at AS queued_at
            FROM user_matches um
            JOIN users u ON u.id = um.user_id
            LEFT JOIN user_profiles up ON up.user_id = um.user_id
            WHERE um.match_status = 'PENDING' AND u.role = 'user'
            ORDER BY um.created_at DESC, um.id DESC
        """)
        pending_cards = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()

    return templates.TemplateResponse(request, "card_list.html", {
        "user": user,
        "pending_cards": pending_cards,
        **nav_context(user)
    })


def validate_admin_profile_values(values: dict):
    if not values:
        return JSONResponse(status_code=422, content={"error": "Tidak ada data profil untuk diperbarui."})
    for field, value in values.items():
        if value is None:
            return JSONResponse(status_code=422, content={"error": "Nilai profil tidak boleh kosong."})
        if field == "is_searching":
            continue
        if not value.strip():
            return JSONResponse(status_code=422, content={"error": "Nilai profil tidak boleh kosong."})
        if field == "nama" and len(value.strip()) > 100:
            return JSONResponse(status_code=422, content={"error": "Nama maksimal 100 karakter."})
        if field == "hobi" and len(value.strip()) > 100:
            return JSONResponse(status_code=422, content={"error": "Hobi maksimal 100 karakter."})
        if field == "ekspektasi" and len(value.strip()) > 2000:
            return JSONResponse(status_code=422, content={"error": "Tipe ideal maksimal 2000 karakter."})
        if field == "tanggal_lahir":
            try:
                datetime.strptime(value.strip(), "%d-%m-%Y")
            except ValueError:
                return JSONResponse(status_code=422, content={"error": "Tanggal lahir harus berformat DD-MM-YYYY."})
    return None


@app.post("/admin/profiles/create")
async def admin_create_profile(
    request: Request,
    background_tasks: BackgroundTasks,
    target_user_id: int = Form(...),
    nama: str = Form(...),
    tanggal_lahir: str = Form(...),
    mbti: str = Form(...),
    golongan_darah: str = Form(...),
    hobi: str = Form(...),
    ekspektasi: str = Form(...),
    foto: UploadFile = File(...)
):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        return JSONResponse(status_code=403, content={"error": "Akses khusus administrator."})

    values = {
        "nama": nama.strip(),
        "tanggal_lahir": tanggal_lahir.strip(),
        "mbti": mbti.strip().upper(),
        "golongan_darah": golongan_darah.strip().upper(),
        "hobi": hobi.strip(),
        "ekspektasi": ekspektasi.strip(),
    }
    validation_error = validate_admin_profile_values(values)
    if validation_error:
        return validation_error
    if not foto.filename:
        return JSONResponse(status_code=422, content={"error": "Foto profil wajib diunggah."})
    extension = os.path.splitext(os.path.basename(foto.filename))[1].lower()
    if extension not in {".jpg", ".jpeg", ".png", ".gif", ".webp"} or not foto.size:
        return JSONResponse(status_code=422, content={"error": "Unggah foto JPG, PNG, GIF, atau WEBP yang tidak kosong."})
    if foto.size > 5 * 1024 * 1024:
        return JSONResponse(status_code=413, content={"error": "Ukuran foto maksimal 5 MB."})

    conn = get_db()
    cursor = conn.cursor()
    file_path = None
    try:
        cursor.execute(
            "SELECT id, username FROM users WHERE id = %s AND role = 'user' FOR UPDATE",
            (target_user_id,)
        )
        target = cursor.fetchone()
        if not target:
            conn.rollback()
            return JSONResponse(status_code=404, content={"error": "Akun pengguna tidak ditemukan."})
        cursor.execute("SELECT id FROM user_profiles WHERE user_id = %s FOR UPDATE", (target_user_id,))
        if cursor.fetchone():
            conn.rollback()
            return JSONResponse(status_code=409, content={"error": "Akun tersebut sudah memiliki profil."})
        if values["mbti"] not in get_mbti_types(cursor):
            conn.rollback()
            return JSONResponse(status_code=422, content={"error": "Pilih tipe MBTI yang tersedia."})
        if values["golongan_darah"] not in {"A", "B", "AB", "O"}:
            conn.rollback()
            return JSONResponse(status_code=422, content={"error": "Pilih golongan darah yang valid."})

        foto_bytes = await foto.read()
        if not foto_bytes:
            conn.rollback()
            return JSONResponse(status_code=422, content={"error": "Unggah foto yang tidak kosong."})
        foto_mime_type = resolve_image_mime_type(foto, extension)
        stored_filename = f"{uuid.uuid4().hex}{extension}"
        file_path = str(UPLOAD_DIR / stored_filename)
        try:
            with open(file_path, "wb") as buffer:
                buffer.write(foto_bytes)
        except OSError:
            file_path = None
        cursor.execute("""
            INSERT INTO user_profiles
            (user_id, nama, tanggal_lahir, mbti, golongan_darah, hobi, ekspektasi,
             foto_filename, foto_data, foto_mime_type, is_searching, identity_edit_used)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, FALSE)
        """, (
            target_user_id, values["nama"], values["tanggal_lahir"], values["mbti"],
            values["golongan_darah"], values["hobi"], values["ekspektasi"],
            stored_filename, foto_bytes, foto_mime_type
        ))
        conn.commit()
    except Exception:
        conn.rollback()
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
        raise
    finally:
        cursor.close()
        conn.close()

    log_security_event(
        request, "ADMIN_CREATE_PROFILE", user["username"],
        f"Admin membuat kartu profil untuk {target['username']}.", "INFO"
    )
    background_tasks.add_task(run_matching_for_profile, target_user_id)
    return JSONResponse(status_code=201, content={"status": "created"})


@app.patch("/api/admin/profiles/{profile_id}")
async def admin_update_profile(profile_id: int, profile: AdminProfilePatch, request: Request, background_tasks: BackgroundTasks):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        return JSONResponse(status_code=403, content={"error": "Akses khusus administrator."})

    if hasattr(profile, "model_dump"):
        values = profile.model_dump(exclude_unset=True)
    else:
        values = profile.dict(exclude_unset=True)
    validation_error = validate_admin_profile_values(values)
    if validation_error:
        return validation_error
    for field, value in values.items():
        if isinstance(value, str):
            values[field] = value.strip()

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT user_id FROM user_profiles WHERE id = %s FOR UPDATE", (profile_id,))
        profile_row = cursor.fetchone()
        if not profile_row:
            conn.rollback()
            return JSONResponse(status_code=404, content={"error": "Profil pengguna tidak ditemukan."})
        if "mbti" in values and values["mbti"] not in get_mbti_types(cursor):
            conn.rollback()
            return JSONResponse(status_code=422, content={"error": "Pilih tipe MBTI yang tersedia."})
        if "golongan_darah" in values and values["golongan_darah"] not in {"A", "B", "AB", "O"}:
            conn.rollback()
            return JSONResponse(status_code=422, content={"error": "Pilih golongan darah yang valid."})

        updates = ", ".join(f"{field} = %s" for field in values)
        cursor.execute(
            f"UPDATE user_profiles SET {updates}, updated_at = CURRENT_TIMESTAMP WHERE id = %s",
            (*values.values(), profile_id)
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    log_security_event(
        request, "ADMIN_UPDATE_PROFILE", user["username"],
        f"Admin memperbarui profil ID #{profile_id}.", "INFO"
    )
    background_tasks.add_task(run_matching_for_profile, profile_row["user_id"])
    return JSONResponse(content={"status": "updated", "id": profile_id})


@app.delete("/api/admin/profiles/{profile_id}")
async def admin_delete_profile(profile_id: int, request: Request):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        return JSONResponse(status_code=403, content={"error": "Akses khusus administrator."})

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT up.user_id, u.username
            FROM user_profiles up
            JOIN users u ON u.id = up.user_id
            WHERE up.id = %s
            FOR UPDATE
        """, (profile_id,))
        profile_row = cursor.fetchone()
        if not profile_row:
            conn.rollback()
            return JSONResponse(status_code=404, content={"error": "Profil pengguna tidak ditemukan."})
        cursor.execute("DELETE FROM user_profiles WHERE id = %s", (profile_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    log_security_event(
        request, "ADMIN_DELETE_PROFILE", user["username"],
        f"Admin menghapus kartu profil milik {profile_row['username']}.", "WARNING"
    )
    return JSONResponse(content={"status": "deleted", "id": profile_id})


@app.post("/admin/card/create")
async def admin_create_card(
    request: Request,
    background_tasks: BackgroundTasks,
    target_user_id: int = Form(...),
    nama: str = Form(...),
    tanggal_lahir: str = Form(...),
    mbti: str = Form(...),
    golongan_darah: str = Form(...),
    hobi: str = Form(...),
    ekspektasi: str = Form(...),
    partner_name: str = Form(...),
    partner_tanggal_lahir: str = Form(...),
    partner_mbti: str = Form(...),
    partner_goldar: str = Form(...),
    partner_hobi: str = Form(...),
    partner_bio: str = Form(...)
):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        return RedirectResponse(url="/login", status_code=303)

    try:
        score = round(predict_match_percentage(
            {
                "tanggal_lahir": tanggal_lahir,
                "mbti": mbti,
                "golongan_darah": golongan_darah,
                "hobi": hobi,
                "ekspektasi": ekspektasi,
            },
            {
                "tanggal_lahir": partner_tanggal_lahir,
                "mbti": partner_mbti,
                "golongan_darah": partner_goldar,
                "hobi": partner_hobi,
                "bio": partner_bio,
            },
        ), 2)
    except ValueError:
        return RedirectResponse(
            url="/admin?error=Data%20profil%20pasangan%20tidak%20valid%20untuk%20prediksi%20AI.",
            status_code=303,
        )

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id, username, email, role FROM users WHERE id = %s FOR UPDATE", (target_user_id,))
        target = cursor.fetchone()
        if not target or target["role"] != "user":
            conn.rollback()
            return RedirectResponse(url="/admin?error=Akun%20tujuan%20harus%20merupakan%20akun%20pengguna.", status_code=303)
        if active_connection_count(cursor, target_user_id) >= 5:
            conn.rollback()
            return RedirectResponse(url="/admin?error=Pengguna%20sudah%20memiliki%205%20koneksi%20aktif.", status_code=303)
        cursor.execute("SELECT id FROM user_profiles WHERE user_id = %s", (target_user_id,))
        profile_row = cursor.fetchone()
        cursor.execute("""
            INSERT INTO user_matches
            (profile_id, user_id, nama, tanggal_lahir, mbti, golongan_darah, hobi, ekspektasi,
             foto_filename, matched_partner_name, matched_partner_mbti, matched_partner_goldar,
             partner_tanggal_lahir, partner_hobi, partner_bio, partner_ekspektasi,
             compatibility_score, match_status, connection_type, trial_expires_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'admin_injected.jpg',
                    %s, %s, %s, %s, %s, %s, %s, %s,
                    'TRIAL', 'trial', CURRENT_TIMESTAMP + INTERVAL '24 hours')
            RETURNING id
        """, (
            profile_row["id"] if profile_row else None, target_user_id, nama, tanggal_lahir,
            mbti.upper(), golongan_darah.upper(), hobi, ekspektasi, partner_name,
            partner_mbti.upper(), partner_goldar.upper(), partner_tanggal_lahir,
            partner_hobi, partner_bio, "", score
        ))
        match_id = cursor.fetchone()["id"]
        add_match_notification(cursor, target_user_id, match_id, partner_name)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    log_security_event(request, "ADMIN_CREATE_CARD", user["username"], f"Admin menambahkan kartu takdir baru untuk User ID #{target_user_id}.", "INFO")
    background_tasks.add_task(
        send_match_email, target["email"], target["username"], partner_name,
        datetime.now(timezone.utc) + timedelta(hours=24)
    )
    return RedirectResponse(url="/admin", status_code=303)

@app.get("/contact", response_class=HTMLResponse)
async def contact(request: Request):
    user = request.session.get("user")
    return templates.TemplateResponse(request, "contact.html", {"user": user, **nav_context(user)})


def ensure_contact_messages_table(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS contact_messages (
            id SERIAL PRIMARY KEY,
            session_key VARCHAR(128) NOT NULL,
            sender_name VARCHAR(100) NOT NULL,
            sender_role VARCHAR(20) NOT NULL DEFAULT 'user',
            message TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)


def resolve_contact_session_key(request: Request, user: dict | None) -> str:
    if user:
        return f"user:{user['id']}"
    guest_key = request.session.get("contact_guest_key")
    if not guest_key:
        guest_key = f"guest:{uuid.uuid4().hex}"
        request.session["contact_guest_key"] = guest_key
    return guest_key


@app.get("/api/contact-chat")
async def get_contact_chat(request: Request):
    user = request.session.get("user")
    session_key = resolve_contact_session_key(request, user)
    conn = get_db()
    cursor = conn.cursor()
    try:
        ensure_contact_messages_table(cursor)
        conn.commit()
        if user and user.get("role") == "admin":
            cursor.execute("""
                SELECT id, session_key, sender_name, sender_role, message, created_at
                FROM contact_messages
                ORDER BY id DESC
                LIMIT 100
            """)
            rows = list(reversed(cursor.fetchall()))
        else:
            cursor.execute("""
                SELECT id, session_key, sender_name, sender_role, message, created_at
                FROM contact_messages
                WHERE session_key = %s
                ORDER BY id ASC
            """, (session_key,))
            rows = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()

    return JSONResponse(content={
        "messages": [
            {
                "id": row["id"],
                "session_key": row["session_key"],
                "sender_name": row["sender_name"],
                "sender_role": row["sender_role"],
                "message": row["message"],
                "created_at": row["created_at"].isoformat() if row.get("created_at") else "",
            }
            for row in rows
        ]
    })


@app.post("/api/contact-chat")
async def post_contact_chat(request: Request):
    user = request.session.get("user")
    payload = await request.json()
    message = str(payload.get("message") or "").strip()
    if not message:
        return JSONResponse(status_code=422, content={"error": "Pesan tidak boleh kosong."})
    if len(message) > 1000:
        return JSONResponse(status_code=422, content={"error": "Pesan maksimal 1000 karakter."})

    is_admin = bool(user and user.get("role") == "admin")
    if is_admin:
        target_key = str(payload.get("session_key") or "").strip()
        if not target_key:
            return JSONResponse(status_code=422, content={"error": "Pilih percakapan pengguna yang ingin dibalas."})
        sender_name = f"Admin ({user['username']})"
        sender_role = "admin"
        session_key = target_key
    else:
        session_key = resolve_contact_session_key(request, user)
        sender_name = user["username"] if user else str(payload.get("sender_name") or "Pengunjung").strip()[:100] or "Pengunjung"
        sender_role = "user"

    conn = get_db()
    cursor = conn.cursor()
    try:
        ensure_contact_messages_table(cursor)
        cursor.execute("""
            INSERT INTO contact_messages (session_key, sender_name, sender_role, message)
            VALUES (%s, %s, %s, %s)
            RETURNING id, session_key, sender_name, sender_role, message, created_at
        """, (session_key, sender_name, sender_role, message))
        row = cursor.fetchone()
        conn.commit()
    finally:
        cursor.close()
        conn.close()

    return JSONResponse(status_code=201, content={
        "message": {
            "id": row["id"],
            "session_key": row["session_key"],
            "sender_name": row["sender_name"],
            "sender_role": row["sender_role"],
            "message": row["message"],
            "created_at": row["created_at"].isoformat() if row.get("created_at") else "",
        }
    })