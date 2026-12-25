"""Tests for JsonLoader specifics beyond the ConfigLoader contract."""

import copy
import json
import multiprocessing
import re
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from reade.config import JsonLoader, PostgresConfig, load_config
from reade.core.errors import ConfigError

if TYPE_CHECKING:
    from collections.abc import Callable

# Every made-up URI part after the scheme carries this marker, so one search
# finds a leak.
INVENTED = "invented"
SCHEME = "postgresql"
LOGIN = f"{INVENTED}-user:{INVENTED}-pass"
QUOTE_LOGIN = f'{INVENTED}-user:{INVENTED}"pass'
BACKSLASH_LOGIN = f"{INVENTED}-user:{INVENTED}\\pass"
UNICODE_LOGIN = f"{INVENTED}-user:{INVENTED}\\upass"
TAB_LOGIN = f"{INVENTED}-user:{INVENTED}\tpass"
NEWLINE_LOGIN = f"{INVENTED}-user:{INVENTED}\npass"
PLACE = f"{INVENTED}-host/{INVENTED}-db"
URI = f"{SCHEME}://{LOGIN}@{PLACE}"
BEFORE = '{\n  "sslmode": "require",\n'
AFTER = '  "charset": "utf8"\n}\n'
FILE_WORDS = (INVENTED, SCHEME, "sslmode", "require", "charset", "utf8")
VALID = f'{BEFORE}  "uri": "{URI}",\n{AFTER}'

# The parser's own error text ends in "line 3 column 19 (char 30)".
COLUMN_OR_CHARACTER_NUMBER = re.compile(r"(column|char) -?\d")


def _on_line_3(line: str) -> str:
    return f"{BEFORE}  {line}\n{AFTER}"


# One file per kind of JSON mistake. Where the error must point is not listed:
# the tests ask the parser, because Python versions differ on trailing commas.
BROKEN = {
    # Quotes.
    "unclosed-value-quote": _on_line_3(f'"uri": "{URI},'),
    "unclosed-value-quote-at-end-of-file": f'{BEFORE}  "uri": "{URI}',
    "unclosed-key-quote": _on_line_3(f'"uri: {URI},'),
    "quote-inside-value": _on_line_3(f'"uri": "{SCHEME}://{QUOTE_LOGIN}@{PLACE}",'),
    "single-quoted-value": _on_line_3(f"\"uri\": '{URI}',"),
    "single-quoted-key": _on_line_3(f"'uri': \"{URI}\","),
    "unquoted-value": _on_line_3(f'"uri": {URI},'),
    "unquoted-key": _on_line_3(f'uri: "{URI}",'),
    # Characters that a JSON text value cannot hold as they are.
    "bad-escape": _on_line_3(f'"uri": "{SCHEME}://{BACKSLASH_LOGIN}@{PLACE}",'),
    "bad-unicode-escape": _on_line_3(f'"uri": "{SCHEME}://{UNICODE_LOGIN}@{PLACE}",'),
    "tab-in-value": _on_line_3(f'"uri": "{SCHEME}://{TAB_LOGIN}@{PLACE}",'),
    "newline-in-value": _on_line_3(f'"uri": "{SCHEME}://{NEWLINE_LOGIN}@{PLACE}",'),
    # Commas and colons.
    "missing-comma": _on_line_3(f'"uri": "{URI}"'),
    "double-comma": _on_line_3(f'"uri": "{URI}",,'),
    "trailing-comma-in-object": f'{BEFORE}  "uri": "{URI}",\n}}\n',
    "trailing-comma-in-list": _on_line_3(f'"uri": ["{URI}",\n  ],'),
    "missing-colon": _on_line_3(f'"uri" "{URI}",'),
    "equals-sign-for-colon": _on_line_3(f'"uri" = "{URI}",'),
    # Brackets.
    "missing-closing-brace": f'{BEFORE}  "uri": "{URI}"\n',
    "missing-closing-bracket": _on_line_3(f'"uri": ["{URI}"'),
    "wrong-closing-bracket": f'{BEFORE}  "uri": "{URI}"\n]\n',
    "extra-closing-brace": f"{VALID}}}\n",
    # Values that JSON does not have.
    "missing-value": f'{BEFORE}  "uri": "{URI}",\n  "port": ,\n{AFTER}',
    "python-constant": f'{BEFORE}  "uri": "{URI}",\n  "port": None,\n{AFTER}',
    "leading-zero-number": f'{BEFORE}  "uri": "{URI}",\n  "port": 05432,\n{AFTER}',
    # Text that is not part of the document.
    "comment": _on_line_3(f'"uri": "{URI}", // {INVENTED}'),
    "text-before-document": f"{INVENTED}\n{VALID}",
    "second-document": f"{VALID}{VALID}",
    "byte-order-mark": f"\ufeff{VALID}",
    "yaml-in-json-file": f"sslmode: require\nuri: {URI}\n",
    # A mistake on another line must not show the URI, nor its own line.
    "mistake-on-another-line": (
        f'{BEFORE}  "uri": "{URI}",\n  "password": "{INVENTED}\\-secret",\n{AFTER}'
    ),
    "whole-file-on-one-line": f'{{"uri": "{SCHEME}://{BACKSLASH_LOGIN}@{PLACE}"}}',
    # Nothing to show, but still a syntax error.
    "empty-file": "",
    "blank-file": "\n  \n",
}


def _load_as_dict(path: Path) -> None:
    JsonLoader().load(path)


def _load_as_model(path: Path) -> None:
    load_config(path, model=PostgresConfig, environ={})


def _parsers_own_error(text: str) -> json.JSONDecodeError:
    with pytest.raises(json.JSONDecodeError) as exc_info:
        json.loads(text)
    return exc_info.value


def _attached_errors(error: BaseException) -> list[BaseException]:
    """Every error reachable through cause or context, hidden ones included."""
    found: list[BaseException] = []
    waiting = [error.__cause__, error.__context__]
    while waiting:
        current = waiting.pop()
        if current is None or any(current is known for known in found):
            continue
        found.append(current)
        waiting += [current.__cause__, current.__context__]
    return found


def _all_text(value: object) -> str:
    """The text of a value and of everything it holds."""
    if isinstance(value, str):
        return value
    if isinstance(value, list | tuple | set | frozenset):
        return " ".join(_all_text(item) for item in value)
    held = " ".join(_all_text(item) for item in getattr(value, "__dict__", {}).values())
    return f"{value!r} {held}"


def _text_of_every_attribute(error: BaseException) -> str:
    names = [name for name in dir(error) if not name.startswith("__")]
    values = [getattr(error, name) for name in names]
    return _all_text([str(error), values, getattr(error, "__notes__", [])])


@pytest.mark.parametrize(
    "load",
    [
        pytest.param(_load_as_dict, id="loader"),
        pytest.param(_load_as_model, id="load-config"),
    ],
)
@pytest.mark.parametrize(
    "text", [pytest.param(text, id=name) for name, text in BROKEN.items()]
)
class TestJsonMistakeShowsNothingFromTheFile:
    """A JSON mistake is located without repeating any of the file."""

    def test_message_is_the_path_the_reason_and_the_line(
        self, text: str, load: "Callable[[Path], None]", tmp_path: Path
    ) -> None:
        file_path = tmp_path / "db.json"
        file_path.write_text(text, encoding="utf-8")
        parsers = _parsers_own_error(text)

        with pytest.raises(ConfigError) as exc_info:
            load(file_path)

        assert str(exc_info.value) == (
            f"Failed to parse {file_path}: not valid JSON: "
            f"{parsers.msg}: line {parsers.lineno}"
        )

    def test_attached_error_is_a_json_error_with_only_reason_and_line(
        self, text: str, load: "Callable[[Path], None]", tmp_path: Path
    ) -> None:
        file_path = tmp_path / "db.json"
        file_path.write_text(text, encoding="utf-8")
        parsers = _parsers_own_error(text)

        with pytest.raises(ConfigError) as exc_info:
            load(file_path)

        [attached] = _attached_errors(exc_info.value)
        assert isinstance(attached, json.JSONDecodeError)
        assert (attached.msg, attached.lineno) == (parsers.msg, parsers.lineno)
        assert (attached.doc, attached.colno, attached.pos) == ("", -1, -1)
        assert str(attached) == f"{parsers.msg}: line {parsers.lineno}"
        assert attached.args == (str(attached),)

    def test_no_attribute_of_any_error_holds_file_text(
        self, text: str, load: "Callable[[Path], None]", tmp_path: Path
    ) -> None:
        file_path = tmp_path / "db.json"
        file_path.write_text(text, encoding="utf-8")

        with pytest.raises(ConfigError) as exc_info:
            load(file_path)

        errors = [exc_info.value, *_attached_errors(exc_info.value)]
        held = " ".join(_text_of_every_attribute(error) for error in errors)
        assert [word for word in FILE_WORDS if word in held] == []

    def test_full_uncaught_text_shows_no_file_text(
        self, text: str, load: "Callable[[Path], None]", tmp_path: Path
    ) -> None:
        file_path = tmp_path / "db.json"
        file_path.write_text(text, encoding="utf-8")

        with pytest.raises(ConfigError) as exc_info:
            load(file_path)

        shown = "".join(traceback.format_exception(exc_info.value))
        assert [word for word in FILE_WORDS if word in shown] == []

    def test_full_uncaught_text_gives_the_line_and_no_closer_place(
        self, text: str, load: "Callable[[Path], None]", tmp_path: Path
    ) -> None:
        file_path = tmp_path / "db.json"
        file_path.write_text(text, encoding="utf-8")
        parsers = _parsers_own_error(text)

        with pytest.raises(ConfigError) as exc_info:
            load(file_path)

        shown = "".join(traceback.format_exception(exc_info.value))
        assert f"{parsers.msg}: line {parsers.lineno}\n" in shown
        assert COLUMN_OR_CHARACTER_NUMBER.findall(shown) == []


class TestJsonSyntaxError:
    def test_message_example(self, tmp_path: Path) -> None:
        file_path = tmp_path / "db.json"
        file_path.write_text(BROKEN["bad-escape"], encoding="utf-8")

        with pytest.raises(ConfigError) as exc_info:
            JsonLoader().load(file_path)

        assert str(exc_info.value) == (
            f"Failed to parse {file_path}: not valid JSON: Invalid \\escape: line 3"
        )

    def test_unknown_reason_is_dropped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The pure-Python parser, and any later version, can quote the file
        # in its reason.
        def fail(content: str) -> object:
            raise json.JSONDecodeError(f"Bad text {content!r}", content, len(BEFORE))

        file_path = tmp_path / "db.json"
        file_path.write_text(VALID, encoding="utf-8")
        monkeypatch.setattr(json, "loads", fail)

        with pytest.raises(ConfigError) as exc_info:
            JsonLoader().load(file_path)

        assert str(exc_info.value) == (
            f"Failed to parse {file_path}: not valid JSON: No reason given: line 3"
        )
        [attached] = _attached_errors(exc_info.value)
        assert isinstance(attached, json.JSONDecodeError)
        assert (attached.msg, attached.lineno) == ("No reason given", 3)
        assert str(attached) == "No reason given: line 3"
        held = _text_of_every_attribute(attached)
        assert [word for word in FILE_WORDS if word in held] == []

    def test_copied_or_pickled_attached_error_keeps_the_line(
        self, tmp_path: Path
    ) -> None:
        file_path = tmp_path / "db.json"
        file_path.write_text(BROKEN["bad-escape"], encoding="utf-8")
        with pytest.raises(ConfigError) as exc_info:
            JsonLoader().load(file_path)
        attached = exc_info.value.__cause__

        # A pipe pickles what it carries, as when a worker process fails.
        receiver, sender = multiprocessing.Pipe(duplex=False)
        with receiver, sender:
            sender.send(attached)
            pickled = receiver.recv()

        for twin in (copy.copy(attached), copy.deepcopy(attached), pickled):
            assert twin is not attached
            assert isinstance(twin, json.JSONDecodeError)
            assert (twin.msg, twin.lineno) == ("Invalid \\escape", 3)
            assert (twin.doc, twin.colno, twin.pos) == ("", -1, -1)
            assert str(twin) == "Invalid \\escape: line 3"
            assert twin.args == (str(twin),)


@pytest.mark.parametrize(
    ("text", "error_type"),
    [
        pytest.param("[" * 100_000, RecursionError, id="nested-too-deep"),
        pytest.param(f'{{"port": {"9" * 5000}}}', ValueError, id="number-too-long"),
        pytest.param(f'["{URI}"]', TypeError, id="not-an-object"),
    ],
)
def test_failures_that_are_not_syntax_errors_are_unchanged(
    text: str, error_type: type[Exception], tmp_path: Path
) -> None:
    file_path = tmp_path / "db.json"
    file_path.write_text(text, encoding="utf-8")

    with pytest.raises(ConfigError) as exc_info:
        JsonLoader().load(file_path)

    assert str(exc_info.value) == f"Failed to parse {file_path}"
    assert type(exc_info.value.__cause__) is error_type
