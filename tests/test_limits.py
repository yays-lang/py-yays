# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §13.4: limits are documented (DESIGN.md) and exceeding one is an error."""

from __future__ import annotations

import pytest

import yays
from helpers import dump, load, rejects
from yays.parser import MAX_DEPTH


@pytest.mark.parametrize(
    "make",
    [
        lambda n: "[" * n + "]" * n,
        lambda n: "{a: " * n + "x" + "}" * n,
        lambda n: "".join(" " * i + "a:\n" for i in range(n)) + " " * n + "x",
        lambda n: "".join(" " * (2 * i) + "-\n" for i in range(n)) + " " * (2 * n) + "x",
    ],
    ids=["flow sequences", "flow mappings", "block mappings", "block sequences"],
)
def test_nesting_limit_on_load(make):
    assert load(make(MAX_DEPTH)) is not None
    rejects(
        make(MAX_DEPTH + 1), r"nested more than 127 levels deep, py-yays's limit \(SPEC §13\.4\)"
    )


def test_nesting_limit_on_dump():
    data: object = "x"
    for _ in range(MAX_DEPTH):
        data = [data]
    assert load(dump(data)) == data
    with pytest.raises(yays.RepresenterError, match=r"nested more than 127 levels deep"):
        dump([data])
