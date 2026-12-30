"""outside_json counts nesting itself, so a very deep answer is refused on
every Python (some read it, some raise RecursionError)."""

from __future__ import annotations

import pytest

from arcadarr import outside_json


def test_a_normal_answer_is_read():
    assert outside_json.loads(b'{"items": [{"name": "[[[ not nesting {{{"}], "n": 2}') == {
        "items": [{"name": "[[[ not nesting {{{"}],
        "n": 2,
    }


def test_brackets_inside_strings_dont_count():
    text = '{"a": "' + "[" * 1000 + '\\"' + "{" * 1000 + '"}'
    assert outside_json.depth(text) == 1
    assert outside_json.loads(text)["a"].startswith("[[[")


@pytest.mark.parametrize("raw", [b"[" * 100_000 + b"]" * 100_000, b'{"a":' * 65 + b"1" + b"}" * 65])
def test_too_deep_is_refused_as_a_value_error(raw):
    with pytest.raises(ValueError):
        outside_json.loads(raw)


def test_right_at_the_limit_is_read():
    raw = b"[" * outside_json.MAX_DEPTH + b"]" * outside_json.MAX_DEPTH
    assert outside_json.loads(raw) is not None


def test_bad_json_is_still_a_value_error():
    with pytest.raises(ValueError):
        outside_json.loads(b"{")
