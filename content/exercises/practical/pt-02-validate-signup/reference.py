import re

_USERNAME = re.compile(r"[a-z0-9_]{3,20}")


def _valid_username(value: object) -> bool:
    return isinstance(value, str) and _USERNAME.fullmatch(value) is not None


def _valid_email(value: object) -> bool:
    if not isinstance(value, str) or value.count("@") != 1:
        return False
    return "." in value.partition("@")[2]


def _valid_age(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 13 <= value <= 120


_FIELDS = {
    "username": (_valid_username, "must be 3 to 20 characters from a-z, 0-9 and _"),
    "email": (_valid_email, "must be a valid email address"),
    "age": (_valid_age, "must be an integer from 13 to 120"),
}


def validate_signup(payload: dict) -> list[str]:
    """Return every problem with a signup payload as sorted messages; [] if it is valid."""
    errors = [f"{field}: not allowed" for field in payload if field not in _FIELDS]
    for field, (is_valid, message) in _FIELDS.items():
        if field not in payload:
            errors.append(f"{field}: required")
        elif not is_valid(payload[field]):
            errors.append(f"{field}: {message}")
    return sorted(errors)
