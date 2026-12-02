GOLDAR_COMPATIBILITY = {
    ("A", "A"): 8,
    ("A", "AB"): 8,
    ("A", "B"): 5,
    ("A", "O"): 7,
    ("AB", "AB"): 7,
    ("AB", "B"): 8,
    ("AB", "O"): 7,
    ("B", "B"): 7,
    ("B", "O"): 8,
    ("O", "O"): 8,
}

GOLDAR_PROFILES = {
    "A": {
        "title": "The Harmonizer / Perfectionist",
        "traits": (
            "Terstruktur, peka, bertanggung jawab, cenderung introvert atau "
            "menjaga image, dan memikirkan detail sebelum bertindak."
        ),
        "romantic_style": (
            "Setia dan perhatian lewat hal-hal kecil; kadang overthinking "
            "atau memendam perasaan jika belum merasa aman."
        ),
    },
    "B": {
        "title": "The Free Spirit / Maverick",
        "traits": (
            "Spontan, kreatif, jujur apa adanya, antusias pada hal yang "
            "menarik, dan tidak suka dikekang aturan kaku."
        ),
        "romantic_style": (
            "Hangat dan seru saat sedang tertarik; bisa terlihat tidak "
            "terduga atau kehilangan fokus jika suasana monoton."
        ),
    },
    "AB": {
        "title": "The Enigma / Dreamer",
        "traits": (
            "Analitis sekaligus intuitif, rasional tetapi puitis atau sensitif, "
            "adaptif, dan sering memiliki sisi yang kontras."
        ),
        "romantic_style": (
            "Unik dan mendalam, menghargai ruang pribadi, serta mencari "
            "koneksi pikiran dan perasaan yang nyambung."
        ),
    },
    "O": {
        "title": "The Anchoring Leader / Warm Realist",
        "traits": (
            "Tegas, suportif, pragmatis, mudah bergaul, dan punya insting "
            "melindungi orang terdekat."
        ),
        "romantic_style": (
            "Protektif, berorientasi tindakan, dan loyal; kadang bisa keras "
            "kepala atau terlalu terus terang."
        ),
    },
}


def _normalize_blood_type(value):
    return value.strip().upper() if isinstance(value, str) else ""


def get_goldar_compat(g1: str, g2: str) -> int:
    pair = tuple(sorted((_normalize_blood_type(g1), _normalize_blood_type(g2))))
    return GOLDAR_COMPATIBILITY.get(pair, 6)


def get_goldar_profile(blood_type: str):
    return GOLDAR_PROFILES.get(_normalize_blood_type(blood_type))
