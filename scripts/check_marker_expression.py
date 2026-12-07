"""Validate the diagnostic inputs before they reach pytest (5.1, R-STATE-01).

The marker expression may contain only `and`, `or`, `not`, parentheses, and markers registered
in `pytest.ini`; `registration` and `order_confirmation` are refused because the diagnostic
suite never contains them (4.4); the workflow additionally appends
`and not registration and not order_confirmation` to the validated expression. Values are read
from environment variables, never from shell interpolation. The error text never echoes the input.

Usage: python -m scripts.check_marker_expression [--marker-env NAME] [--browser-env NAME]
"""

import argparse
import configparser
import os
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final

from config.settings import PROJECT_ROOT

OPERATORS: Final = frozenset({"and", "or", "not"})
FORBIDDEN_MARKERS: Final = frozenset({"registration", "order_confirmation"})
BROWSERS: Final = frozenset({"chromium", "firefox", "webkit"})
MAX_LENGTH: Final = 200
_TOKEN: Final = re.compile(r"\s*(?:([A-Za-z_][A-Za-z0-9_]*)|(\()|(\)))")


class InvalidInputError(ValueError):
    pass


def registered_markers(pytest_ini: Path = PROJECT_ROOT / "pytest.ini") -> frozenset[str]:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(pytest_ini, encoding="utf-8")
    lines = parser.get("pytest", "markers", fallback="").splitlines()
    return frozenset(line.split(":", 1)[0].strip() for line in lines if ":" in line)


def validate_marker_expression(expression: str, markers: frozenset[str]) -> None:
    if not expression.strip():
        raise InvalidInputError("the marker expression is empty")
    if len(expression) > MAX_LENGTH:
        raise InvalidInputError(f"the marker expression is longer than {MAX_LENGTH} characters")
    position = 0
    depth = 0
    expect_operand = True
    while position < len(expression.rstrip()):
        match = _TOKEN.match(expression, position)
        if match is None:
            raise InvalidInputError(f"unexpected character at position {position}")
        word, opening, _closing = match.groups()
        position = match.end()
        if opening:
            if not expect_operand:
                raise InvalidInputError(f"unexpected parenthesis before position {position}")
            depth += 1
        elif word is None:
            depth -= 1
            if depth < 0 or expect_operand:
                raise InvalidInputError(f"unbalanced parenthesis before position {position}")
        elif word in OPERATORS:
            if word == "not":
                if not expect_operand:
                    raise InvalidInputError(f"unexpected operator before position {position}")
            elif expect_operand:
                raise InvalidInputError(f"unexpected operator before position {position}")
            else:
                expect_operand = True
        else:
            if word in FORBIDDEN_MARKERS:
                raise InvalidInputError(
                    f"a state-changing marker is not allowed (R-STATE-04): {word}"
                )
            if word not in markers:
                raise InvalidInputError(f"unregistered marker before position {position}")
            if not expect_operand:
                raise InvalidInputError(f"missing operator before position {position}")
            expect_operand = False
    if depth != 0 or expect_operand:
        raise InvalidInputError("the marker expression is incomplete")


def validate_browser(browser: str) -> None:
    if browser not in BROWSERS:
        raise InvalidInputError("the browser must be chromium, firefox, or webkit")


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--marker-env", default="MARKER_EXPRESSION")
    parser.add_argument("--browser-env", default="BROWSER")
    args = parser.parse_args(argv)
    env = os.environ if environ is None else environ
    try:
        validate_marker_expression(env.get(args.marker_env, ""), registered_markers())
        validate_browser(env.get(args.browser_env, ""))
    except InvalidInputError as error:
        sys.stderr.write(f"Invalid diagnostic input: {error}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
