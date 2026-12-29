"""Keep solution code out of hints and answers, and find the code in a walkthrough.

The prompts already ask for no solution code; these checks catch a reply that has some anyway.
Code is looked for wherever Markdown shows it as code:

- **Fenced blocks** (``` or ~~~). A fence opens with three or more backticks or tildes and
  closes with at least as many of the same. A fence that is never closed runs to the end of
  the text. A fence inside a blockquote (lines starting with ">") counts too, and ends with
  the blockquote.
- **Indented blocks.** A run of lines indented by four or more spaces (or a tab) that starts
  after a blank line, at the start of the text or right after another block. Blank lines
  inside the run belong to it.
"""

import ast
import re
import textwrap
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass

# Any indentation, since a fence inside a list item is indented with it.
_FENCE = re.compile(r"(?P<indent>[ \t]*)(?P<fence>`{3,}|~{3,})(?P<info>.*)")
_QUOTE = re.compile(r" {0,3}>[ \t]?")  # one blockquote marker; four spaces would make it code
_CODE_INDENT = 4
_LEAK_LINES = 8  # a block this long gives too much away, whatever it holds
_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


@dataclass(frozen=True)
class _Block:
    start: int  # its first line
    end: int  # the line after its last
    code: str
    open: bool  # it reaches the last line, so more lines could still belong to it


def starter_symbols(starter_source: str) -> list[str]:
    """The names of the starter's top-level functions and classes."""
    try:
        tree = ast.parse(starter_source)
    except (SyntaxError, ValueError):
        return []
    return [node.name for node in tree.body if isinstance(node, _DEFINITIONS)]


def code_blocks(markdown: str) -> list[str]:
    """The code inside each block, in order, without fences, quote marks or the indent."""
    return [block.code for block in _scan(markdown.splitlines())]


def leaks_solution(text: str, symbols: Sequence[str]) -> bool:
    """Whether a code block gives too much of the solution away.

    That is a block of 8 or more non-blank lines, or one that defines a starter symbol
    with 2 or more statements in it. Statements nested in the definition count; docstrings,
    `pass`, `...` and the def and class lines of nested definitions don't. So a stub or a
    one-line snippet passes.
    """
    return any(_leaks(code, symbols) for code in code_blocks(text))


def extract_final_code(text: str, symbols: Sequence[str]) -> str | None:
    """The last code block that defines symbols[0]: the walkthrough's final code."""
    if not symbols:
        return None
    for code in reversed(code_blocks(text)):
        tree = _parse(code)
        if tree is not None and any(_definitions(tree, symbols[:1])):
            return textwrap.dedent(code)
    return None


def remove_code_blocks(markdown: str) -> str:
    """The text with every code block, fences and all, taken out."""
    lines = markdown.splitlines()
    for block in reversed(_scan(lines)):
        del lines[block.start : block.end]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def guard_stream(chunks: Iterable[str], symbols: Sequence[str], note: str) -> Iterator[str]:
    """The streamed text, with every code block that leaks_solution would flag replaced by note.

    A code block is held back until it is complete, then sent whole or replaced. Text outside
    code is sent as it arrives, except a line that could still open a block, which waits for
    its end. However the text is split into chunks, the chunks sent join up to the same text.
    """
    verdicts: dict[str, bool] = {}

    def leaky(code: str) -> bool:
        if code not in verdicts:
            verdicts[code] = _leaks(code, symbols)
        return verdicts[code]

    text = ""
    sent = 0
    for chunk in chunks:
        text += chunk
        ready = _guarded(text, leaky, note, complete=False)
        if len(ready) > sent:
            yield ready[sent:]
            sent = len(ready)
    rest = _guarded(text, leaky, note, complete=True)[sent:]
    if rest:
        yield rest


def _guarded(text: str, leaky: Callable[[str], bool], note: str, *, complete: bool) -> str:
    """The text with leaking blocks replaced. Until it is complete, only the part that more
    text can't change: up to any block still open, or a last line that could still open one."""
    lines = text.splitlines(keepends=True)
    partial = ""
    if not complete and lines and _bare(lines[-1]) == lines[-1]:  # its line break hasn't come
        partial = lines.pop()
    blocks = _scan([_bare(line) for line in lines])
    held = len(lines)
    if not complete and blocks and blocks[-1].open:
        held, partial = blocks[-1].start, ""
    parts: list[str] = []
    index = 0
    for block in blocks:
        if block.start >= held:
            break
        parts += lines[index : block.start]
        if leaky(block.code):
            last = lines[block.end - 1]
            parts.append(note + last[len(_bare(last)) :])  # with the block's last line break
        else:
            parts += lines[block.start : block.end]
        index = block.end
    parts += lines[index:held]
    if partial and not _may_open_block(partial):
        parts.append(partial)
    return "".join(parts)


def _bare(line: str) -> str:
    """The line without its line break."""
    return line.splitlines()[0] if line else line


def _may_open_block(start: str) -> bool:
    """Whether a line that starts like this could open a code block, once it is complete."""
    content, _ = _unquote(start)
    rest = content.lstrip(" \t")
    return not rest or rest[0] in "`~" or _indent(content) >= _CODE_INDENT


def _scan(lines: Sequence[str]) -> list[_Block]:
    """Each code block in the lines, which have no line breaks."""
    blocks: list[_Block] = []
    index = 0
    after_blank = True  # the start of the text counts as a blank line before it
    while index < len(lines):
        content, depth = _unquote(lines[index])
        opening = _FENCE.fullmatch(content)
        # Backticks in the rest of the line make it inline code, as in ```x```.
        if opening is not None and not (opening["fence"][0] == "`" and "`" in opening["info"]):
            block = _fenced(lines, index, depth, opening["fence"], len(opening["indent"]))
        elif after_blank and content.strip() and _indent(content) >= _CODE_INDENT:
            block = _indented(lines, index, depth)
        else:
            after_blank = not content.strip()
            index += 1
            continue
        blocks.append(block)
        index = block.end
        after_blank = True  # nothing for an indented line after a block to continue
    return blocks


def _fenced(lines: Sequence[str], start: int, depth: int, fence: str, indent: int) -> _Block:
    """The fenced block opening at lines[start], inside `depth` blockquotes."""
    body: list[str] = []
    for end in range(start + 1, len(lines)):
        content, found = _unquote(lines[end], depth)
        if found < depth:  # the blockquote has ended, and the block with it
            return _Block(start, end, "\n".join(body), open=False)
        if _closes(content, fence):
            return _Block(start, end + 1, "\n".join(body), open=False)
        body.append(_unindent(content, indent))
    return _Block(start, len(lines), "\n".join(body), open=True)


def _indented(lines: Sequence[str], start: int, depth: int) -> _Block:
    """The indented block starting at lines[start], without the blank lines after it."""
    last = start
    end = start + 1
    while end < len(lines):
        content, found = _unquote(lines[end], depth)
        if found < depth or (content.strip() and _indent(content) < _CODE_INDENT):
            break
        if content.strip():
            last = end
        end += 1
    code = [_unindent(_unquote(line, depth)[0], _CODE_INDENT) for line in lines[start : last + 1]]
    return _Block(start, last + 1, "\n".join(code), open=end == len(lines))


def _unquote(line: str, limit: int | None = None) -> tuple[str, int]:
    """The line without its blockquote markers (at most `limit` of them), and how many it had."""
    found = 0
    while limit is None or found < limit:
        marker = _QUOTE.match(line)
        if marker is None:
            break
        line = line[marker.end() :]
        found += 1
    return line, found


def _indent(line: str) -> int:
    """The width of the line's leading whitespace, a tab counting as four spaces."""
    return len(line[: len(line) - len(line.lstrip(" \t"))].expandtabs(_CODE_INDENT))


def _closes(line: str, fence: str) -> bool:
    mark = line.strip()
    return len(mark) >= len(fence) and set(mark) == {fence[0]}


def _unindent(line: str, indent: int) -> str:
    """The line without the block's indentation, or as much of it as the line has."""
    spaces = len(line) - len(line.lstrip(" \t"))
    return line[min(spaces, indent) :]


def _leaks(code: str, symbols: Sequence[str]) -> bool:
    if sum(1 for line in code.splitlines() if line.strip()) >= _LEAK_LINES:
        return True
    tree = _parse(code)
    return tree is not None and any(
        _statement_count(node) >= 2 for node in _definitions(tree, symbols)
    )


def _parse(code: str) -> ast.Module | None:
    try:
        return ast.parse(textwrap.dedent(code))
    except (SyntaxError, ValueError):  # ValueError: a null byte in the code
        return None


def _definitions(tree: ast.AST, symbols: Sequence[str]) -> list[ast.AST]:
    """The functions and classes in the tree, at any depth, named in symbols."""
    return [
        node for node in ast.walk(tree) if isinstance(node, _DEFINITIONS) and node.name in symbols
    ]


def _statement_count(definition: ast.AST) -> int:
    return sum(
        1
        for node in ast.walk(definition)
        if isinstance(node, ast.stmt)
        and not isinstance(node, _DEFINITIONS)
        and not _is_filler(node)
    )


def _is_filler(node: ast.stmt) -> bool:
    """A docstring, `pass` or `...`: nothing that solves anything."""
    if isinstance(node, ast.Pass):
        return True
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and (isinstance(node.value.value, str) or node.value.value is Ellipsis)
    )
