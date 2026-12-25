"""Tests for YamlLoader specifics beyond the ConfigLoader contract."""

import traceback
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import pytest
import yaml

from reade.config import JsonLoader, PostgresConfig, YamlLoader, load_config
from reade.core.errors import ConfigError

if TYPE_CHECKING:
    from collections.abc import Callable


class TestYamlLoader:
    def test_load_empty_yaml_returns_empty_dict(self, empty_yaml_file: Path) -> None:
        assert YamlLoader().load(empty_yaml_file) == {}

    def test_load_accepts_yml_suffix(self, tmp_path: Path) -> None:
        file_path = tmp_path / "config.yml"
        file_path.write_text("key: value\n")

        assert YamlLoader().load(file_path) == {"key": "value"}

    def test_non_mapping_yaml_raises_config_error_with_cause(
        self, tmp_path: Path
    ) -> None:
        file_path = tmp_path / "list.yaml"
        file_path.write_text("- item1\n- item2\n")

        with pytest.raises(ConfigError) as exc_info:
            YamlLoader().load(file_path)

        assert isinstance(exc_info.value.__cause__, TypeError)


# Every made-up URI part after the scheme carries this marker, so one search
# finds a leak.
INVENTED = "invented"
SCHEME = "postgresql"
LOGIN = f"{INVENTED}-user:{INVENTED}-pass"
QUOTE_LOGIN = f'{INVENTED}-user:{INVENTED}"pass'
BACKSLASH_LOGIN = f"{INVENTED}-user:{INVENTED}\\pass"
COLON_SPACE_LOGIN = f"{INVENTED}-user: {INVENTED}-pass"
CONTROL_LOGIN = f"{INVENTED}-user:{INVENTED}\x07pass"
PLACE = f"{INVENTED}-host/{INVENTED}-db"
URI = f"{SCHEME}://{LOGIN}@{PLACE}"
BEFORE = "sslmode: require\n"
AFTER = "charset: utf8\nssl_ca: x\n"
FILE_WORDS = (INVENTED, SCHEME, "sslmode", "require", "charset", "utf8", "ssl_ca")

HINT = "put a value with special characters in single quotes"
NO_LINE = "(the parser gave no line)"


class Broken(NamedTuple):
    """A file with one YAML mistake, and where its error must point."""

    text: str
    where: str


def _uri_on_line_2(line: str) -> str:
    return f"{BEFORE}{line}\n{AFTER}"


BROKEN = {
    # The parser notices a missing end quote only at the end of the file.
    "unclosed-double-quote": Broken(
        _uri_on_line_2(f'uri: "{URI}'), "at line 5 (the broken part starts at line 2)"
    ),
    "unclosed-single-quote": Broken(
        _uri_on_line_2(f"uri: '{URI}"), "at line 5 (the broken part starts at line 2)"
    ),
    "text-after-closing-quote": Broken(
        _uri_on_line_2(f'uri: "{URI}" {INVENTED}'),
        "at line 2 (the broken part starts at line 1)",
    ),
    "quote-inside-quotes": Broken(
        _uri_on_line_2(f'uri: "{SCHEME}://{QUOTE_LOGIN}@{PLACE}"'),
        "at line 2 (the broken part starts at line 1)",
    ),
    "bad-escape": Broken(
        _uri_on_line_2(f'uri: "{SCHEME}://{BACKSLASH_LOGIN}@{PLACE}"'),
        "at line 2",
    ),
    "colon-and-space-in-value": Broken(
        _uri_on_line_2(f"uri: {SCHEME}://{COLON_SPACE_LOGIN}@{PLACE}"), "at line 2"
    ),
    "starts-with-bracket": Broken(
        _uri_on_line_2(f"uri: [{URI}"), "at line 3 (the broken part starts at line 2)"
    ),
    "starts-with-brace": Broken(
        _uri_on_line_2(f"uri: {{{URI}"), "at line 3 (the broken part starts at line 2)"
    ),
    "starts-with-percent": Broken(_uri_on_line_2(f"uri: %{URI}"), "at line 2"),
    "starts-with-at": Broken(_uri_on_line_2(f"uri: @{URI}"), "at line 2"),
    "starts-with-star": Broken(_uri_on_line_2(f"uri: *{URI}"), "at line 2"),
    "starts-with-bang": Broken(_uri_on_line_2(f"uri: !{URI}"), "at line 2"),
    "starts-with-pipe": Broken(_uri_on_line_2(f"uri: |{URI}"), "at line 2"),
    "starts-with-greater-than": Broken(_uri_on_line_2(f"uri: >{URI}"), "at line 2"),
    "starts-with-backtick": Broken(_uri_on_line_2(f"uri: `{URI}"), "at line 2"),
    "starts-with-tab": Broken(_uri_on_line_2(f"uri: \t{URI}"), "at line 2"),
    "no-space-after-colon": Broken(
        _uri_on_line_2(f"uri:{URI}"), "at line 3 (the broken part starts at line 2)"
    ),
    "no-colon": Broken(
        _uri_on_line_2(f"uri {URI}"), "at line 3 (the broken part starts at line 2)"
    ),
    "no-space-after-colon-on-first-line": Broken(f"uri:{URI}\n{AFTER}", "at line 2"),
    "no-colon-on-first-line": Broken(f"uri {URI}\n{AFTER}", "at line 2"),
    "wrong-indent": Broken(_uri_on_line_2(f"  uri: {URI}"), "at line 2"),
    "second-document": Broken(
        f"uri: {URI}\n---\n{AFTER}", "at line 2 (the broken part starts at line 1)"
    ),
    # The parser stops on these with an error that is not a YAML error.
    "bool-tag": Broken(_uri_on_line_2(f"uri: !!bool {URI}"), NO_LINE),
    "int-tag": Broken(_uri_on_line_2(f"uri: !!int {URI}"), NO_LINE),
    "float-tag": Broken(_uri_on_line_2(f"uri: !!float {URI}"), NO_LINE),
    "nested-too-deep": Broken(_uri_on_line_2(f"uri: {'[' * 3000}{URI}"), NO_LINE),
    # The parser gives an offset for this one, not a line.
    "control-character": Broken(
        _uri_on_line_2(f"uri: {SCHEME}://{CONTROL_LOGIN}@{PLACE}"),
        "at line 2",
    ),
    # A mistake on another line must not show the URI, nor its own line.
    "mistake-on-password-line": Broken(
        f'uri: {URI}\npassword: "{INVENTED}-secret\n{AFTER}',
        "at line 5 (the broken part starts at line 2)",
    ),
    "mistake-on-option-line": Broken(
        f"uri: {URI}\nsslmode: require: x\n{AFTER}", "at line 2"
    ),
}


def _load_as_dict(path: Path) -> None:
    YamlLoader().load(path)


def _load_as_model(path: Path) -> None:
    load_config(path, model=PostgresConfig, environ={})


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
    """The text of a value and of everything it holds.

    ``repr`` is not enough: the parser's position object holds the whole
    file text and does not show it.
    """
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
    "case", [pytest.param(case, id=name) for name, case in BROKEN.items()]
)
class TestYamlMistakeShowsNothingFromTheFile:
    """A YAML mistake is located without repeating any of the file."""

    def test_message_is_the_path_the_line_and_a_hint(
        self, case: Broken, load: "Callable[[Path], None]", tmp_path: Path
    ) -> None:
        file_path = tmp_path / "db.yaml"
        file_path.write_text(case.text, encoding="utf-8")

        with pytest.raises(ConfigError) as exc_info:
            load(file_path)

        assert str(exc_info.value) == (
            f"Failed to parse {file_path}: not valid YAML {case.where}; {HINT}"
        )

    def test_attached_error_is_a_yaml_error_with_only_the_line(
        self, case: Broken, load: "Callable[[Path], None]", tmp_path: Path
    ) -> None:
        file_path = tmp_path / "db.yaml"
        file_path.write_text(case.text, encoding="utf-8")

        with pytest.raises(ConfigError) as exc_info:
            load(file_path)

        attached = _attached_errors(exc_info.value)
        assert [str(error) for error in attached] == [f"not valid YAML {case.where}"]
        assert isinstance(attached[0], yaml.YAMLError)

    def test_no_attribute_of_any_error_holds_file_text(
        self, case: Broken, load: "Callable[[Path], None]", tmp_path: Path
    ) -> None:
        file_path = tmp_path / "db.yaml"
        file_path.write_text(case.text, encoding="utf-8")

        with pytest.raises(ConfigError) as exc_info:
            load(file_path)

        errors = [exc_info.value, *_attached_errors(exc_info.value)]
        held = " ".join(_text_of_every_attribute(error) for error in errors)
        assert [word for word in FILE_WORDS if word in held] == []

    def test_full_uncaught_text_shows_no_file_text(
        self, case: Broken, load: "Callable[[Path], None]", tmp_path: Path
    ) -> None:
        file_path = tmp_path / "db.yaml"
        file_path.write_text(case.text, encoding="utf-8")

        with pytest.raises(ConfigError) as exc_info:
            load(file_path)

        text = "".join(traceback.format_exception(exc_info.value))
        assert [word for word in FILE_WORDS if word in text] == []


class TestOtherParseFailuresAreUnchanged:
    def test_lone_uri_line_without_a_space_is_still_not_a_mapping(
        self, tmp_path: Path
    ) -> None:
        # Valid YAML: the whole line is one plain text value.
        file_path = tmp_path / "db.yaml"
        file_path.write_text(f"uri:{URI}\n", encoding="utf-8")

        with pytest.raises(ConfigError) as exc_info:
            YamlLoader().load(file_path)

        assert str(exc_info.value) == f"Failed to parse {file_path}"
        assert isinstance(exc_info.value.__cause__, TypeError)
        text = "".join(traceback.format_exception(exc_info.value))
        assert [word for word in FILE_WORDS if word in text] == []

    def test_json_message_has_no_quoting_hint(self, tmp_path: Path) -> None:
        # The base class builds the message for both formats.
        file_path = tmp_path / "db.json"
        file_path.write_text('{"uri": ', encoding="utf-8")

        with pytest.raises(ConfigError) as exc_info:
            JsonLoader().load(file_path)

        assert str(exc_info.value) == (
            f"Failed to parse {file_path}: not valid JSON: Expecting value: line 1"
        )
