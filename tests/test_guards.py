"""The solution-leak guard, its streamed form, and walkthrough code extraction."""

import pytest

from aep.ai.guards import (
    code_blocks,
    extract_final_code,
    guard_stream,
    leaks_solution,
    remove_code_blocks,
    starter_symbols,
)

FULL_ADD = """Here is one way:

```python
def add(a, b):
    total = a
    total += b
    return total
```
"""


def test_starter_symbols_are_the_top_level_defs_and_classes():
    source = (
        "import math\n\n"
        "def add(a, b):\n    def inner():\n        pass\n    raise NotImplementedError\n\n"
        "async def fetch(url):\n    ...\n\n"
        "class Cache:\n    def get(self, key):\n        ...\n"
    )
    assert starter_symbols(source) == ["add", "fetch", "Cache"]


def test_starter_symbols_of_code_that_does_not_parse():
    assert starter_symbols("def add(a, b)\n") == []


def test_code_blocks_of_any_language():
    text = "Intro\n```python\nx = 1\n```\nthen\n```\nplain\n```\nand\n~~~sql\nSELECT 1\n~~~\n"
    assert code_blocks(text) == ["x = 1", "plain", "SELECT 1"]


def test_a_fence_closes_only_with_one_as_long():
    text = "````\n```\ninner\n```\n````\n"
    assert code_blocks(text) == ["```\ninner\n```"]


def test_an_unclosed_fence_runs_to_the_end():
    assert code_blocks("Look:\n```python\ndef add(a, b):\n    return a + b\n") == [
        "def add(a, b):\n    return a + b"
    ]


def test_a_fence_inside_a_list_item_loses_its_indent():
    text = "1. Write it:\n   ```python\n   def f():\n       return 1\n   ```\n"
    assert code_blocks(text) == ["def f():\n    return 1"]


def test_triple_backticks_inside_a_line_are_not_a_fence():
    assert code_blocks("Use ```x``` here, or `y`.\n") == []


def test_leaks_solution_flags_full_function_allows_tiny_snippet():
    assert leaks_solution(FULL_ADD, ["add"])
    tiny = "Try something like:\n```python\nseen = {}\nif key in seen:\n    return seen[key]\n```\n"
    assert not leaks_solution(tiny, ["add"])
    one_line = "```python\ndef add(a, b):\n    return b\n```"
    assert not leaks_solution(one_line, ["add"])


def test_statements_nested_in_the_function_count():
    nested = "```python\ndef add(a, b):\n    if a:\n        return a + b\n```"
    assert leaks_solution(nested, ["add"])


def test_docstrings_pass_and_ellipsis_do_not_count():
    stub = '```python\ndef add(a, b):\n    """Sum them."""\n    pass\n    ...\n```'
    assert not leaks_solution(stub, ["add"])


def test_a_class_skeleton_is_not_a_leak_but_its_methods_are():
    skeleton = (
        "```python\nclass Cache:\n    def get(self, key):\n        ...\n"
        "    def put(self):\n        pass\n```"
    )
    assert not leaks_solution(skeleton, ["Cache"])
    filled = (
        "```python\nclass Cache:\n    def get(self, key):\n        self.hits += 1\n"
        "        return self.data[key]\n```"
    )
    assert leaks_solution(filled, ["Cache"])


def test_a_definition_of_another_name_is_not_a_leak():
    assert not leaks_solution(FULL_ADD, ["subtract"])


def test_any_block_of_eight_non_blank_lines_is_a_leak():
    seven = "```\n" + "\n\n".join(f"step {n}" for n in range(7)) + "\n```"
    eight = "```\n" + "\n".join(f"step {n}" for n in range(8)) + "\n```"
    assert not leaks_solution(seven, [])
    assert leaks_solution(eight, [])


def test_text_without_code_does_not_leak():
    assert not leaks_solution("What happens when `b` is negative?", ["add"])


def test_extract_final_code_picks_last_defining_block():
    text = (
        "First try:\n```python\ndef add(a, b):\n    return a\n```\n"
        "The fix:\n```python\ndef add(a, b):\n    return a + b\n```\n"
        "Use it:\n```python\nprint(add(2, 3))\n```\n"
    )
    assert extract_final_code(text, ["add", "helper"]) == "def add(a, b):\n    return a + b"


def test_extract_final_code_without_a_definition():
    assert extract_final_code("```python\nprint(1)\n```", ["add"]) is None
    assert extract_final_code(FULL_ADD, []) is None


def test_remove_code_blocks_keeps_the_prose():
    text = "Think about it.\n\n```python\ndef add(a, b):\n    return a + b\n```\n\nThen test it."
    assert remove_code_blocks(text) == "Think about it.\n\nThen test it."


# --- Blockquotes and indented blocks -------------------------------------------------------

QUOTED_ADD = (
    "> Like this:\n"
    "> ```python\n"
    "> def add(a, b):\n"
    ">     total = a + b\n"
    ">     return total\n"
    "> ```\n"
    "That's it.\n"
)
INDENTED_ADD = (
    "Like this:\n\n    def add(a, b):\n        total = a + b\n        return total\n\nThat's it.\n"
)
ADD_CODE = "def add(a, b):\n    total = a + b\n    return total"


def test_a_fence_inside_a_blockquote_is_a_block():
    assert code_blocks(QUOTED_ADD) == [ADD_CODE]
    assert leaks_solution(QUOTED_ADD, ["add"])
    assert remove_code_blocks(QUOTED_ADD) == "> Like this:\nThat's it."


def test_a_nested_blockquote_fence_is_a_block():
    text = "> > ~~~\n> > x = 1\n> > ~~~\n"
    assert code_blocks(text) == ["x = 1"]


def test_a_quoted_fence_ends_with_its_blockquote():
    text = "> ```\n> x = 1\nOutside the quote.\n```\ny = 2\n"
    assert code_blocks(text) == ["x = 1", "y = 2"]


def test_quote_marks_inside_a_plain_fence_are_code():
    text = "```\n>>> add(1, 2)\n3\n```\n"
    assert code_blocks(text) == [">>> add(1, 2)\n3"]


def test_an_indented_block_after_a_blank_line_is_a_block():
    assert code_blocks(INDENTED_ADD) == [ADD_CODE]
    assert leaks_solution(INDENTED_ADD, ["add"])
    assert remove_code_blocks(INDENTED_ADD) == "Like this:\n\nThat's it."


def test_an_indented_block_at_the_start_or_after_a_fence():
    assert code_blocks("    x = 1\n") == ["x = 1"]
    assert code_blocks("```\na\n```\n    b = 2\n") == ["a", "b = 2"]


def test_an_indented_block_keeps_its_blank_lines_and_deeper_indents():
    text = "Code:\n\n    if x:\n        y = 1\n\n    z = 2\n\nAfter\n"
    assert code_blocks(text) == ["if x:\n    y = 1\n\nz = 2"]


def test_a_tab_indented_block_is_a_block():
    assert code_blocks("Code:\n\n\tx = 1\n\ty = 2\n") == ["x = 1\ny = 2"]


def test_an_indented_block_inside_a_blockquote():
    assert code_blocks("> Code:\n>\n>     x = 1\n") == ["x = 1"]


def test_an_indented_line_that_continues_a_paragraph_is_not_a_block():
    assert code_blocks("Some text\n    still the same paragraph\n") == []
    assert code_blocks("Three spaces:\n\n   x = 1\n") == []


# --- Guarding a streamed answer ----------------------------------------------------------------

NOTE = "(Code removed.)"
STREAMED = [
    FULL_ADD,
    QUOTED_ADD,
    INDENTED_ADD,
    "Prose only.\nTwo lines of it, with `inline` code.\n",
    "A small example:\n\n```python\nseen = {}\nseen[key] = 1\n```\n\nThen think about order.",
    "Unclosed:\n```python\ndef add(a, b):\n    total = a + b\n    return total",
    "Ends indented:\n\n    def add(a, b):\n        total = a + b\n        return total",
    "Starts with code:\n```\n" + "\n".join(f"step {n}" for n in range(8)) + "\n```\nDone.",
    "Windows lines\r\n\r\n```\r\nx = 1\r\n```\r\nend\r\n",
    "> quote\n>\n>     def add(a, b):\n>         total = a\n>         return total + b\n> after\n",
]


def guarded(chunks, symbols=("add",)):
    return list(guard_stream(chunks, symbols, NOTE))


@pytest.mark.parametrize("text", STREAMED)
@pytest.mark.parametrize("size", [1, 2, 3, 5, 8, 13, 10_000])
def test_guard_stream_gives_the_same_text_however_the_reply_is_split(text, size):
    chunks = [text[start : start + size] for start in range(0, len(text), size)]
    assert "".join(guarded(chunks)) == "".join(guarded([text]))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (FULL_ADD, "Here is one way:\n\n(Code removed.)\n"),
        (QUOTED_ADD, "> Like this:\n(Code removed.)\nThat's it.\n"),
        (INDENTED_ADD, "Like this:\n\n(Code removed.)\n\nThat's it.\n"),
    ],
)
def test_guard_stream_replaces_a_leaking_block_and_keeps_the_prose(text, expected):
    assert "".join(guarded([text])) == expected


def test_guard_stream_keeps_a_block_that_gives_nothing_away():
    text = STREAMED[4]
    assert "".join(guarded([text])) == text
    assert "".join(guarded([text], symbols=())) == text


def test_guard_stream_removes_an_unclosed_leak_at_the_end():
    assert "".join(guarded([STREAMED[5]])) == "Unclosed:\n(Code removed.)"


def test_guard_stream_sends_prose_before_a_block_is_complete():
    chunks = ["Here is ", "one way:\n\n```python\ndef add(a, b):\n", "    total = a + b\n"]
    stream = guard_stream(iter([*chunks, "    return total\n"]), ["add"], NOTE)
    assert next(stream) == "Here is "
    assert next(stream) == "one way:\n\n"
    assert list(stream) == ["(Code removed.)\n"]  # held until the end, then judged


def test_guard_stream_holds_a_line_that_may_open_a_block():
    stream = guard_stream(iter(["Text\n", "``", "`python\nx = 1\n```\n", "after"]), [], NOTE)
    assert list(stream) == ["Text\n", "```python\nx = 1\n```\n", "after"]
