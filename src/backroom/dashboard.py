"""
Parts for a home page of your own. Point ``BACKROOM["HOME"]`` at a function::

    def home(request):
        return [
            Number("Open orders", Order.objects.filter(status="open").count()),
            Chart("Orders a week", labels=weeks, series={"Orders": counts}),
            Table("Low stock", ["Product", "Left"], rows),
        ]

They appear above the list of models. Return a response instead of a list to
replace the page altogether.

To make your own part, give an object a ``template``. It is rendered with the
object as ``part``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

__all__ = ["Chart", "Number", "Table"]


@dataclass
class Number:
    """One figure. ``note`` puts it in context, such as "12 more than last week"."""

    label: Any
    value: Any
    note: Any = ""
    url: str = ""

    template = "backroom/dashboard/number.html"
    width = "small"


@dataclass
class Chart:
    """
    ``kind`` is "line" for change over time, "column" for a few periods, or
    "bar" for named things. The numbers are also available as a table.
    """

    title: Any
    labels: Sequence
    series: Mapping[str, Sequence]
    kind: str = "line"
    note: Any = ""
    url: str = ""
    width: str = "half"
    rows: list = field(init=False, repr=False)

    template = "backroom/dashboard/chart.html"
    KINDS = ("line", "column", "bar")
    # More colours than this can't be told apart.
    MAX_SERIES = 8

    def __post_init__(self):
        self.labels = [str(label) for label in self.labels]
        self.series = {str(name): list(v) for name, v in self.series.items()}
        if self.kind not in self.KINDS:
            raise ValueError(f"A chart's kind is one of {', '.join(self.KINDS)}.")
        if len(self.series) > self.MAX_SERIES:
            raise ValueError(f"A chart has room for {self.MAX_SERIES} series.")
        for name, values in self.series.items():
            if len(values) != len(self.labels):
                raise ValueError(f"{name!r} needs one value for each label.")
        self.rows = list(zip(self.labels, *self.series.values()))


@dataclass
class Table:
    """
    ``rows`` are lists of cells. A cell can be a ``(text, url)`` pair, and one with ``None``
    stays empty.
    """

    title: Any
    headers: Sequence
    rows: Sequence
    empty: Any = ""
    url: str = ""
    width: str = "half"

    template = "backroom/dashboard/table.html"

    @property
    def cells(self):
        return [
            [
                cell if isinstance(cell, tuple) else ("" if cell is None else cell, "")
                for cell in row
            ]
            for row in self.rows
        ]
