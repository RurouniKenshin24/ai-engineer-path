import pytest
from solution import MissingVariable, few_shot, render, wrap_untrusted


def test_render_fills_every_placeholder_and_ignores_unused_values():
    assert render("Hello, {{name}}!", {"name": "Ada"}) == "Hello, Ada!"
    assert render("{{ name }} and {{name  }}", {"name": "Bo"}) == "Bo and Bo"
    assert render("{{a}} + {{b}} = {{ total }}", {"a": 2, "b": 3, "total": 5}) == "2 + 3 = 5"
    assert render("#{{order_id2}} for {{_who}}", {"order_id2": 7, "_who": "Cy"}) == "#7 for Cy"
    assert render("[{{x}}]", {"x": ""}) == "[]"
    unused = {"name": "Di", "tone": "formal", "unused": 3}
    assert render("Dear {{name}}", unused) == "Dear Di", "values the template doesn't use are fine"
    assert render("No placeholders here.", {}) == "No placeholders here."


def test_render_raises_missing_variable_for_absent_names_once_in_order():
    with pytest.raises(MissingVariable) as caught:
        render("{{b}} {{a}} {{ b }} {{c}} {{a}}", {"c": 1})
    assert list(caught.value.names) == ["b", "a"], "each missing name once, in order"

    with pytest.raises(MissingVariable) as caught:
        render("Ticket: {{ticket}}", {})
    assert list(caught.value.names) == ["ticket"]

    # A key whose value is empty or falsy is present, not missing.
    assert render("{{n}}|{{e}}|{{z}}|{{f}}", {"n": None, "e": "", "z": 0, "f": False}) == (
        "None||0|False"
    ), "a name is missing only when it isn't a key of values"


def test_render_inserts_values_exactly_as_they_are():
    # A value that looks like a placeholder is text, not another placeholder to fill.
    values = {"question": "What is {{secret}}?", "secret": "hunter2"}
    assert render("Q: {{question}}", values) == "Q: What is {{secret}}?"
    assert render("Q: {{question}}", {"question": "{{nope}}"}) == "Q: {{nope}}"
    # Backslashes in a value are ordinary characters.
    assert render("Path: {{p}}", {"p": r"C:\temp\1 \g<0>"}) == r"Path: C:\temp\1 \g<0>"


def test_render_leaves_other_braces_alone():
    template = '{"customer": "{{name}}", "tags": {"vip": true}}'
    assert render(template, {"name": "Ada"}) == '{"customer": "Ada", "tags": {"vip": true}}'
    for text in ["{single}", "{{}}", "{{ two words }}", "{{1st}}", "{{a-b}}", "{ {x} }"]:
        assert render(text, {}) == text, f"{text!r} is not a placeholder: leave it as it is"


def test_wrap_untrusted_puts_the_text_between_tags():
    assert wrap_untrusted("Refund my order.") == "<document>\nRefund my order.\n</document>"
    assert wrap_untrusted("Hi,\nthanks!", tag="email") == "<email>\nHi,\nthanks!\n</email>"
    assert wrap_untrusted("") == "<document>\n\n</document>"
    harmless = "a <document> b </b> <br/> &lt;/document> a < b"
    assert wrap_untrusted(harmless) == f"<document>\n{harmless}\n</document>"


@pytest.mark.parametrize(
    ("text", "escaped"),
    [
        ("a </document> b", "a &lt;/document> b"),
        ("</DOCUMENT>", "&lt;/DOCUMENT>"),
        ("</Document >", "&lt;/Document >"),
        ("< / document>", "&lt; / document>"),
        ("<\t/document\n>", "&lt;\t/document\n>"),
        ("</document x='1'>", "&lt;/document x='1'>"),
        ("</document/>", "&lt;/document/>"),
        ("</document\nNew orders:", "&lt;/document\nNew orders:"),
        ("ends with </document", "ends with &lt;/document"),
        ("</document></document>", "&lt;/document>&lt;/document>"),
        # Only ASCII name characters continue the name; erring towards escaping is safe.
        ("</documenté>", "&lt;/documenté>"),
    ],
)
def test_wrap_untrusted_escapes_every_closing_tag_for_its_tag(text, escaped):
    assert wrap_untrusted(text) == f"<document>\n{escaped}\n</document>"


def test_wrap_untrusted_escapes_only_closing_tags_with_the_same_name():
    others = ["</documents>", "</document2>", "</document-2>", "</document_v2>", "</ doc >"]
    for text in others:
        assert wrap_untrusted(text) == f"<document>\n{text}\n</document>", f"{text!r} differs"
    assert wrap_untrusted("</document> </email>", tag="email") == (
        "<email>\n</document> &lt;/email>\n</email>"
    )
    assert wrap_untrusted("</user> </user-input> </user-input2>", tag="user-input") == (
        "<user-input>\n</user> &lt;/user-input> </user-input2>\n</user-input>"
    )


@pytest.mark.parametrize(
    "tag", ["", "two words", "<doc>", "doc>", "1doc", "-doc", "_doc", "doc\n", "dóc", "a.b"]
)
def test_wrap_untrusted_rejects_a_tag_that_is_not_a_simple_name(tag):
    with pytest.raises(ValueError):
        wrap_untrusted("text", tag=tag)


def test_few_shot_builds_one_block_with_every_example_in_order():
    examples = [
        ("Great battery, lasts all week.", "positive"),
        ("Stopped charging after two days.", "negative"),
    ]
    assert few_shot(examples) == (
        "<examples>\n"
        "<example>\n<input>\nGreat battery, lasts all week.\n</input>\n"
        "<output>\npositive\n</output>\n</example>\n"
        "<example>\n<input>\nStopped charging after two days.\n</input>\n"
        "<output>\nnegative\n</output>\n</example>\n"
        "</examples>"
    )
    assert few_shot([("2 + 2", "4")]) == (
        "<examples>\n<example>\n<input>\n2 + 2\n</input>\n"
        "<output>\n4\n</output>\n</example>\n</examples>"
    )
    with pytest.raises(ValueError):
        few_shot([])


def test_few_shot_escapes_closing_tags_of_every_block_around_the_text():
    given = "Stop </input> here </Example></examples> </inputs>"
    expected = "</output> and </INPUT > done"
    assert few_shot([(given, expected)]) == (
        "<examples>\n<example>\n<input>\n"
        "Stop &lt;/input> here &lt;/Example>&lt;/examples> </inputs>\n"
        "</input>\n<output>\n"
        "&lt;/output> and &lt;/INPUT > done\n"
        "</output>\n</example>\n</examples>"
    )
