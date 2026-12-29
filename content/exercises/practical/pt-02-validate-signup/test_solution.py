import pytest
from solution import validate_signup

VALID = {"username": "mira_k", "email": "mira@example.org", "age": 34}

USERNAME_ERROR = "username: must be 3 to 20 characters from a-z, 0-9 and _"
EMAIL_ERROR = "email: must be a valid email address"
AGE_ERROR = "age: must be an integer from 13 to 120"


def test_valid_payload_has_no_errors():
    assert validate_signup(VALID) == []


@pytest.mark.parametrize(
    "change",
    [
        {"username": "abc"},
        {"username": "z_9" + "q" * 17},
        {"username": "___"},
        {"age": 13},
        {"age": 120},
        {"email": "first.last+news@mail.example.co.uk"},
    ],
)
def test_values_at_the_limits_are_accepted(change):
    assert validate_signup(VALID | change) == []


@pytest.mark.parametrize(
    "username",
    ["ab", "q" * 21, "", "     ", " mira ", "mira_k\n", "Mira", "mira-k", "josé_w", None, 12345],
)
def test_bad_username_is_reported(username):
    assert validate_signup(VALID | {"username": username}) == [USERNAME_ERROR]


@pytest.mark.parametrize(
    "email",
    ["mira.example.org", "mira@@example.org", "a@b@example.org", "mira.k@localhost", "", None, 7],
)
def test_bad_email_is_reported(email):
    assert validate_signup(VALID | {"email": email}) == [EMAIL_ERROR]


@pytest.mark.parametrize("age", [12, 121, -30, True, False, 34.0, "34", None])
def test_bad_age_is_reported(age):
    assert validate_signup(VALID | {"age": age}) == [AGE_ERROR]


def test_every_missing_field_is_required():
    assert validate_signup({}) == ["age: required", "email: required", "username: required"]


def test_unknown_fields_are_not_allowed():
    payload = VALID | {"is_admin": True, "Age": 34}
    assert validate_signup(payload) == ["Age: not allowed", "is_admin: not allowed"]


def test_all_errors_are_reported_at_once_in_alphabetical_order():
    payload = {"zip": "78626", "username": "x", "age": 7, "coupon": "SPRING"}
    assert validate_signup(payload) == [
        AGE_ERROR,
        "coupon: not allowed",
        "email: required",
        USERNAME_ERROR,
        "zip: not allowed",
    ]


def test_payload_is_not_changed():
    payload = {"username": "  Mira  ", "age": "34", "extra": 1}
    before = dict(payload)
    validate_signup(payload)
    assert payload == before
