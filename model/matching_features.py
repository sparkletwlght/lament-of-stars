import re

if __package__:
    from .goldar_compat import get_goldar_compat
else:
    from goldar_compat import get_goldar_compat


FEATURE_COLUMNS = (
    "mbti_compat",
    "goldar_compat",
    "zodiac_compat",
    "lifepath_compat",
    "matrix_diff",
    "hobi_sim",
    "ideal_type_sim",
)

_WORD_PATTERN = re.compile(r"[a-z0-9]+")
_STOP_WORDS = {
    "aku", "anda", "atau", "bagaimana", "bagi", "bisa", "dalam", "dan",
    "dari", "dia", "di", "dengan", "ini", "itu", "jadi", "karena", "ke",
    "kita", "lebih", "mereka", "oleh", "pada", "para", "saya", "sebagai",
    "seorang", "suka", "supaya", "the", "untuk", "yang",
}
_VALID_MBTI = {
    "INTJ", "INTP", "ENTJ", "ENTP", "INFJ", "INFP", "ENFJ", "ENFP",
    "ISTJ", "ISFJ", "ESTJ", "ESFJ", "ISTP", "ISFP", "ESTP", "ESFP",
}
_VALID_BLOOD_TYPES = {"A", "B", "AB", "O"}


def _tokens(value):
    if not value:
        return set()
    return {
        token for token in _WORD_PATTERN.findall(str(value).casefold())
        if token not in _STOP_WORDS
    }


def _jaccard_similarity(first, second):
    first_tokens = _tokens(first)
    second_tokens = _tokens(second)
    union = first_tokens | second_tokens
    return len(first_tokens & second_tokens) / len(union) if union else 0.0


def _profile_description(profile):
    return " ".join(
        str(value) for value in (profile.get("bio"), profile.get("hobi"), profile.get("mbti"))
        if value
    )


def _single_digit_life_path(number):
    while number > 9:
        number = sum(int(digit) for digit in str(number))
    return number


def build_match_features(owner, partner, owner_insights, partner_insights):
    """Build ordered v2 inputs from transparent pairwise compatibility heuristics.

    MBTI uses shared axes, blood type uses a compatibility matrix, zodiac uses
    element and mode, Life Path uses digit-root distance, Matrix uses capped
    core-number distance, and text features use Jaccard similarity. These are
    not scientific measures of relationship success.
    """
    owner_mbti = str(owner.get("mbti", "")).upper()
    partner_mbti = str(partner.get("mbti", "")).upper()
    if owner_mbti not in _VALID_MBTI or partner_mbti not in _VALID_MBTI:
        raise ValueError("Kedua profil harus memiliki tipe MBTI yang valid.")

    owner_blood = str(owner.get("golongan_darah", "")).strip().upper()
    partner_blood = str(partner.get("golongan_darah", "")).strip().upper()
    if owner_blood not in _VALID_BLOOD_TYPES or partner_blood not in _VALID_BLOOD_TYPES:
        raise ValueError("Kedua profil harus memiliki golongan darah yang valid.")

    if not owner_insights or not partner_insights:
        raise ValueError("Tanggal lahir kedua profil harus valid.")

    mbti_shared_axes = sum(
        first == second for first, second in zip(owner_mbti, partner_mbti)
    )
    owner_zodiac = owner_insights["zodiac"]
    partner_zodiac = partner_insights["zodiac"]
    same_element = owner_zodiac["element"] == partner_zodiac["element"]
    same_mode = owner_zodiac["mode"] == partner_zodiac["mode"]
    if same_element and same_mode:
        zodiac_compat = 10
    elif same_element:
        zodiac_compat = 8
    elif same_mode:
        zodiac_compat = 7
    else:
        zodiac_compat = 5

    owner_life_path = _single_digit_life_path(owner_insights["life_path"]["number"])
    partner_life_path = _single_digit_life_path(partner_insights["life_path"]["number"])
    owner_description = _profile_description(owner)
    partner_description = _profile_description(partner)
    ideal_similarities = [
        _jaccard_similarity(owner.get("ekspektasi"), partner_description)
    ]
    if partner.get("ekspektasi"):
        ideal_similarities.append(
            _jaccard_similarity(partner.get("ekspektasi"), owner_description)
        )

    return {
        "mbti_compat": round(1 + mbti_shared_axes * 9 / 4),
        "goldar_compat": get_goldar_compat(owner_blood, partner_blood),
        "zodiac_compat": zodiac_compat,
        "lifepath_compat": 10 - abs(owner_life_path - partner_life_path),
        "matrix_diff": min(
            9,
            abs(
                owner_insights["matrix_destiny"]["number"]
                - partner_insights["matrix_destiny"]["number"]
            ),
        ),
        "hobi_sim": round(
            _jaccard_similarity(owner.get("hobi"), partner.get("hobi")), 4
        ),
        "ideal_type_sim": round(sum(ideal_similarities) / len(ideal_similarities), 4),
    }
