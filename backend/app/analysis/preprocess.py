import re
import unicodedata
from dataclasses import dataclass

MAX_MESSAGE_CHARS = 8_000
FEATURE_VERSION = "normalized-url-private-v1"
# Candidates are bounded to 2 KiB, and parsing them has no network side effects.
URL = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"“”]{1,2048}")
PRIVATE = re.compile(
    r"(?i)\b[\w.+-]{1,64}@[\w.-]{1,100}\.[a-z]{2,15}\b|"
    r"(?<!\w)\+?\d(?:[ .-]?\d){6,17}(?!\w)|"
    r"\b(otp|(?:upi|atm)\s+pin|pin|cvv|password|passcode|recovery code|token)"
    r"\s*(?::|=|\bis\b)\s*[^\s,;]{1,128}"
)
HINDI_ROMAN = re.compile(
    r"\b(?:paise bhejo|jaldi bhejo|otp batao|kisi ko mat batao|turant bhejo)\b"
)
TELUGU_ROMAN = re.compile(r"\b(?:dabbu pampu|ventane pampu|otp cheppu|evariki cheppaku)\b")
ENGLISH_WORDS = frozenset(
    (
        "a an and are at bank be can call claim click code come did do for from "
        "get have hello here hi "
        "how i if in is it just know later link me money my never no not now of on one or our pay "
        "payment please reminder reply see send share stop tell thanks that the then there this "
        "time to today tomorrow transfer urgent verify was we what when "
        "where will with would you your"
    ).split()
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(char for char in text if unicodedata.category(char) not in {"Cf", "Cs"})
    return " ".join(text.split())


def model_text(text: str) -> str:
    text = URL.sub(" urltoken ", normalize(text))
    return PRIVATE.sub(lambda match: f"{match[1] or ''} privatetoken ", text)


@dataclass(frozen=True)
class Language:
    code: str
    coverage: str
    scripts: tuple[str, ...]


def detect_language(text: str, hint: str = "auto") -> Language:
    hints = set()
    other = False
    latin = False
    for char in URL.sub(" ", text):
        if not char.isalpha():
            continue
        if "\u0900" <= char <= "\u097f":
            hints.add("hi")
        elif "\u0c00" <= char <= "\u0c7f":
            hints.add("te")
        elif "LATIN" in unicodedata.name(char, ""):
            latin = True
        else:
            other = True
    if other:
        return Language("unknown" if not hints else "mixed", "limited", tuple(sorted(hints)))
    lower = text.casefold()
    if HINDI_ROMAN.search(lower):
        hints.add("hi")
    if TELUGU_ROMAN.search(lower):
        hints.add("te")
    # Common English words provide evidence for English, not proof of the language.
    english = ENGLISH_WORDS.intersection(re.findall(r"[a-z]+", URL.sub(" ", lower)))
    if len(english) >= 2 or (latin and not hints and hint == "en" and english):
        hints.add("en")
    if len(hints) > 1:
        return Language("mixed", "limited", tuple(sorted(hints)))
    if len(hints) == 1:
        code = next(iter(hints))
        coverage = "usable" if code == "en" else "limited"
        if hint not in {"auto", code}:
            return Language("mixed", "limited", tuple(sorted(hints | {hint})))
        return Language(code, coverage, (code,))
    return Language("unknown", "limited", ())
