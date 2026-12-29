import copy

import pytest
from solution import flatten


def test_flattens_deeply_nested_dicts():
    config = {
        "app": {"name": "billing", "db": {"primary": {"pool": {"min": 2, "max": 8}}}},
        "debug": False,
        "owner": None,
    }
    assert flatten(config) == {
        "app.name": "billing",
        "app.db.primary.pool.min": 2,
        "app.db.primary.pool.max": 8,
        "debug": False,
        "owner": None,
    }


def test_flattens_a_config_nested_100_dicts_deep():
    config: dict = {"leaf": 1}
    for _ in range(99):
        config = {"n": config}
    assert flatten(config) == {"n." * 99 + "leaf": 1}


def test_custom_separator_is_used_at_every_depth():
    config = {"a": {"b": {"c": 1}}, "d": 2}
    assert flatten(config, sep="__") == {"a__b__c": 1, "d": 2}
    assert flatten(config, "/") == {"a/b/c": 1, "d": 2}


def test_empty_nested_dict_is_kept():
    config = {"plugins": {}, "cache": {"redis": {}, "ttl": 30}}
    assert flatten(config) == {"plugins": {}, "cache.redis": {}, "cache.ttl": 30}
    assert flatten({}) == {}


def test_keys_that_are_not_strings_are_written_with_str():
    config = {8080: {True: "on", None: "off"}, "retry": {2.5: {1: "slow"}}, 7: "seven"}
    assert flatten(config) == {
        "8080.True": "on",
        "8080.None": "off",
        "retry.2.5.1": "slow",
        "7": "seven",
    }


def test_lists_are_left_as_values():
    config = {"hosts": ["a", "b"], "rules": {"allow": [{"port": 22}], "deny": []}}
    assert flatten(config) == {
        "hosts": ["a", "b"],
        "rules.allow": [{"port": 22}],
        "rules.deny": [],
    }


@pytest.mark.parametrize(
    ("config", "sep"),
    [
        ({"a.b": 1, "a": {"b": 2}}, "."),
        ({"a": {"b": 1}, "a.b": 1}, "."),
        ({"x": {"y/z": 1, "y": {"z": 2}}}, "/"),
        ({"a": {1: "int", "1": "str"}}, "."),
        ({"a.b": "value", "a": {"b": {}}}, "."),
    ],
)
def test_two_entries_with_the_same_key_raise_value_error(config, sep):
    with pytest.raises(ValueError):
        flatten(config, sep)


def test_key_containing_the_separator_is_fine_without_a_collision():
    assert flatten({"a.b": 1, "a": {"c": 2}}) == {"a.b": 1, "a.c": 2}
    assert flatten({"a.b": 1, "a": {"b": 2}}, sep="/") == {"a.b": 1, "a/b": 2}


def test_does_not_change_the_input():
    config = {"a": {"b": {"c": [1, 2]}}, "empty": {}, 3: {"d": 4}}
    original = copy.deepcopy(config)
    flatten(config)
    assert config == original


def test_each_call_starts_from_nothing():
    assert flatten({"first": {"x": 1}}) == {"first.x": 1}
    assert flatten({"second": {"y": 2}}) == {"second.y": 2}
