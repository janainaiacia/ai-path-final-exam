"""Spec 010: the session language. The first message sets it, and it changes only when the
person clearly switches, or asks for a language.

lingua-py runs on this machine, calls no model, and gives the same answer every time.
"""

from lingua import Language, LanguageDetectorBuilder

# The languages I care about. The model can still name another one for the first message.
KNOWN = ("en", "es", "pt")
DEFAULT = "en"
# A switch needs this many words: "ok" and "Lasagna" never change the language.
MIN_WORDS = 4
# lingua must be at least this sure. Full sentences score 0.93 to 0.98; short ones much less.
MIN_CONFIDENCE = 0.9

_detector = LanguageDetectorBuilder.from_languages(Language.ENGLISH, Language.SPANISH, Language.PORTUGUESE).build()


def detect(text: str) -> tuple[str, float]:
    """The most likely known language of a text, with how sure lingua is (0 to 1)."""
    values = _detector.compute_language_confidence_values(text)
    if not values:
        return DEFAULT, 0.0
    return values[0].language.iso_code_639_1.name.lower(), values[0].value


def code(value) -> str:
    """A two-letter code in small letters, or ""."""
    value = value.strip().lower() if isinstance(value, str) else ""
    return value[:2] if len(value) >= 2 and value[:2].isalpha() else ""


def next_language(current: str | None, read: str, asked: str, message: str) -> str:
    """The session language after this message.

    - The first message sets it.
    - "In English, please" changes it, even with fewer than 4 words.
    - Otherwise it changes only when the message has at least 4 words, the model says it is
      another language, and lingua finds the same language with high confidence.
    """
    read, asked = code(read), code(asked)
    if not current:
        return asked or read or DEFAULT
    if asked:
        return asked
    if read and read != current and len(message.split()) >= MIN_WORDS:
        found, confidence = detect(message)
        if found == read and confidence >= MIN_CONFIDENCE:
            return read
    return current
