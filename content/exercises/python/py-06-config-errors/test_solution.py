import json

import pytest
from solution import ConfigError, InvalidValueError, MissingKeysError, load_config

REQUIRED = {"host": str, "port": int}


def test_returns_a_good_config_including_extra_keys():
    text = '{"host": "db1", "port": 5432, "region": "eu", "tags": ["a"]}'
    assert load_config(text, REQUIRED) == {
        "host": "db1",
        "port": 5432,
        "region": "eu",
        "tags": ["a"],
    }


def test_accepts_each_kind_of_required_type():
    text = '{"s": "", "i": 0, "f": 0.5, "b": false, "l": [], "d": {}}'
    required = {"s": str, "i": int, "f": float, "b": bool, "l": list, "d": dict}
    assert load_config(text, required) == json.loads(text)


@pytest.mark.parametrize("text", ['{"host": "db1",', "", "{'host': 'db1'}", "host=db1"])
def test_invalid_json_raises_config_error_caused_by_the_decode_error(text):
    with pytest.raises(ConfigError) as caught:
        load_config(text, REQUIRED)
    assert isinstance(caught.value.__cause__, json.JSONDecodeError)


@pytest.mark.parametrize("text", ["[1, 2]", '["host", "port"]', '"host port"', "42", "null"])
def test_top_level_that_is_not_an_object_raises_config_error(text):
    with pytest.raises(ConfigError):
        load_config(text, REQUIRED)
    with pytest.raises(ConfigError):
        load_config(text, {})


def test_all_missing_keys_are_reported_sorted():
    required = {"user": str, "port": int, "host": str, "name": str}
    with pytest.raises(MissingKeysError) as caught:
        load_config('{"host": "db1", "extra": 1}', required)
    assert caught.value.keys == ["name", "port", "user"]


def test_missing_keys_are_reported_before_wrong_types():
    with pytest.raises(MissingKeysError) as caught:
        load_config('{"host": 7}', REQUIRED)
    assert caught.value.keys == ["port"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [('"5432"', int), ("54.5", int), ("null", str), ("7", str), ("5", float), ("{}", list)],
)
def test_wrong_type_raises_invalid_value_error_naming_the_key(value, expected):
    with pytest.raises(InvalidValueError) as caught:
        load_config(f'{{"setting": {value}}}', {"setting": expected})
    assert caught.value.key == "setting"


@pytest.mark.parametrize("value", ["true", "false"])
def test_bool_is_rejected_where_an_int_is_required(value):
    with pytest.raises(InvalidValueError) as caught:
        load_config(f'{{"host": "db1", "port": {value}}}', REQUIRED)
    assert caught.value.key == "port"


def test_the_first_wrong_key_in_required_order_is_named():
    text = '{"alpha": 1, "zulu": 2}'
    with pytest.raises(InvalidValueError) as caught:
        load_config(text, {"zulu": str, "alpha": str})
    assert caught.value.key == "zulu"


def test_every_error_can_be_caught_as_config_error():
    for text in ('{"host": "db1"}', '{"host": "db1", "port": "x"}'):
        with pytest.raises(ConfigError):
            load_config(text, REQUIRED)
