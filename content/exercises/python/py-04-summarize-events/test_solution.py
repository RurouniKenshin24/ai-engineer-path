from solution import EventSummary, summarize_events


def test_counts_valid_events_by_type():
    lines = [
        '{"type": "login", "ts": "2026-03-02T09:00:00Z", "user": "u1"}',
        '{"type": "page_view", "ts": "2026-03-02T09:00:05Z", "user": "u1"}',
        '{"type": "page_view", "ts": "2026-03-02T09:01:40Z", "user": "u2"}',
    ]
    assert summarize_events(lines) == EventSummary(
        counts={"login": 1, "page_view": 2},
        invalid_lines=[],
        first_ts="2026-03-02T09:00:00Z",
        last_ts="2026-03-02T09:01:40Z",
    )


def test_blank_lines_are_skipped_but_still_numbered():
    lines = ['{"type": "login"}\n', "\n", "   \n", "", "not json\n", '{"type": "logout"}\n']
    summary = summarize_events(lines)
    assert summary.invalid_lines == [5]
    assert summary.counts == {"login": 1, "logout": 1}


def test_lines_that_are_not_valid_json_are_invalid():
    lines = ['{"type": "login"', '{"type": "login"}', "{'type': 'login'}", "login"]
    summary = summarize_events(lines)
    assert summary.invalid_lines == [1, 3, 4]
    assert summary.counts == {"login": 1}


def test_json_that_is_not_an_object_is_invalid():
    lines = ["[1, 2]", '"type"', '["type"]', "42", "null", '{"type": "logout"}']
    summary = summarize_events(lines)
    assert summary.invalid_lines == [1, 2, 3, 4, 5]
    assert summary.counts == {"logout": 1}


def test_missing_or_non_string_type_is_invalid():
    lines = [
        '{"ts": "2026-03-02T09:00:00Z"}',
        '{"type": 7}',
        '{"type": null}',
        '{"type": ["login"]}',
        '{"Type": "login"}',
        '{"type": "login"}',
    ]
    summary = summarize_events(lines)
    assert summary.invalid_lines == [1, 2, 3, 4, 5]
    assert summary.counts == {"login": 1}


def test_timestamps_out_of_order_give_earliest_and_latest():
    lines = [
        '{"type": "sync", "ts": "2026-03-02T12:00:00Z"}',
        '{"type": "sync", "ts": "2026-03-02T08:30:00Z"}',
        '{"type": "sync", "ts": "2026-03-03T00:00:00Z"}',
        '{"type": "sync", "ts": "2026-03-02T23:59:59Z"}',
    ]
    summary = summarize_events(lines)
    assert summary.first_ts == "2026-03-02T08:30:00Z"
    assert summary.last_ts == "2026-03-03T00:00:00Z"


def test_invalid_lines_do_not_affect_counts_or_timestamps():
    lines = [
        '{"type": "login", "ts": "2026-03-02T09:00:00Z"}',
        '{"ts": "2026-01-01T00:00:00Z"}',
        '{"type": 3, "ts": "2026-12-31T23:59:59Z"}',
        '{"type": "login", "ts": "2026-12-31T23:59:59Z"',
    ]
    assert summarize_events(lines) == EventSummary(
        counts={"login": 1},
        invalid_lines=[2, 3, 4],
        first_ts="2026-03-02T09:00:00Z",
        last_ts="2026-03-02T09:00:00Z",
    )


def test_events_without_a_string_ts_still_count():
    lines = [
        '{"type": "crash"}',
        '{"type": "crash", "ts": 1772442000}',
        '{"type": "crash", "ts": null}',
    ]
    assert summarize_events(lines) == EventSummary(
        counts={"crash": 3}, invalid_lines=[], first_ts=None, last_ts=None
    )


def test_empty_input():
    assert summarize_events([]) == EventSummary(
        counts={}, invalid_lines=[], first_ts=None, last_ts=None
    )


def test_reads_a_one_shot_iterator():
    lines = iter(
        [
            '{"type": "purchase", "ts": "2026-03-02T10:00:00Z"}',
            "oops",
            '{"type": "purchase", "ts": "2026-03-02T09:00:00Z"}',
        ]
    )
    assert summarize_events(lines) == EventSummary(
        counts={"purchase": 2},
        invalid_lines=[2],
        first_ts="2026-03-02T09:00:00Z",
        last_ts="2026-03-02T10:00:00Z",
    )
