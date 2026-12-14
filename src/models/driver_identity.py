"""Conservative repair of UTF-8 names decoded as Windows-1252 or Latin-1."""
import unicodedata


def clean_driver_name(value):
    if not isinstance(value, str):
        return ""
    text = value.strip()
    for _ in range(2):
        if not any(marker in text for marker in ("Ã", "Â", "â", "ð")):
            break
        for encoding in ("cp1252", "latin-1"):
            try:
                fixed = text.encode(encoding).decode("utf-8")
            except UnicodeError:
                continue
            if fixed != text and not any(ord(c) < 32 or 127 <= ord(c) < 160 for c in fixed):
                text = fixed
                break
        else:
            break
    return unicodedata.normalize("NFC", text)


def driver_identity(value):
    return clean_driver_name(value).casefold()


def decode_driver_name(raw):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    return clean_driver_name(text)
