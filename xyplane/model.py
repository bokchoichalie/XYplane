import uuid
from dataclasses import dataclass, field

import numpy as np

ROLES = ("X", "Y", "Z", "YErr", "Label")


def new_id():
    return uuid.uuid4().hex


@dataclass
class Column:
    name: str
    values: np.ndarray = field(default_factory=lambda: np.empty(0))
    long_name: str = ""
    unit: str = ""
    role: str = "Y"
    comments: str = ""
    formula: str = ""
    id: str = field(default_factory=new_id)
    decimals: int | None = None

    def __post_init__(self):
        if self.role not in ROLES:
            raise ValueError(f"unknown column role: {self.role!r}")
        if self.decimals is not None and not (isinstance(self.decimals, int) and 0 <= self.decimals <= 15):
            raise ValueError(f"decimals must be None or an integer from 0 to 15: {self.decimals!r}")
        values = np.asarray(self.values)
        if values.ndim != 1:
            raise ValueError("column values must be one-dimensional")
        if values.dtype.kind in "biuf":
            values = values.astype(np.float64)
        else:
            values = values.astype(str)
        self.values = values

    @property
    def is_numeric(self):
        return self.values.dtype == np.float64


def legend_text(col):
    """The legend entry of a column: its Legend row (the comments field), else its Title, else its name."""
    return col.comments or col.long_name or col.name


def column_letter(index):
    """The letter of the column at `index` in its sheet: A to Z, then AA."""
    letters, n = "", index + 1
    while n:
        n, rest = divmod(n - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def x_for(columns, col, pool=None):
    """The X column of `col`: the nearest X to its left in `columns` (the sheet order). `pool` limits the choice
    to some columns, such as a selection. Without an X on the left, the first X of the pool."""
    xs = [c for c in (columns if pool is None else pool) if c.role == "X" and c.is_numeric]
    order = {c.id: n for n, c in enumerate(columns)}
    at = order.get(col.id, 1 << 30)
    left = [c for c in xs if order.get(c.id, 1 << 30) < at]
    if left:
        return max(left, key=lambda c: order[c.id])
    return min(xs, key=lambda c: order.get(c.id, 1 << 30), default=None)


# Roles that take the number of their X when a sheet has more than one X.
NUMBERED_ROLES = ("X", "Y", "YErr")


def role_tags(columns):
    """The role chip text of each column. With two or more X columns, X columns are numbered in order (X1, X2)
    and a Y or YErr takes the number of the X on its left (Y1, YErr2), so the pairs read at a glance."""
    xs = [c for c in columns if c.role == "X"]
    if len(xs) < 2:
        return [c.role for c in columns]
    tags, n = [], 0
    for c in columns:
        if c.role == "X":
            n += 1
        tags.append(f"{c.role}{n}" if c.role in NUMBERED_ROLES and n else c.role)
    return tags


@dataclass
class Sheet:
    name: str
    columns: list = field(default_factory=list)
    id: str = field(default_factory=new_id)
    origin: dict | None = None  # {"owner": id, "record": id} of the analysis record that wrote this result sheet


@dataclass
class Book:
    name: str
    sheets: list = field(default_factory=list)
    id: str = field(default_factory=new_id)
    meta: dict = field(default_factory=dict)  # JSON-safe data of features that belong to the book, e.g. "analyses"


@dataclass
class Graph:
    name: str
    settings: dict = field(default_factory=dict)
    id: str = field(default_factory=new_id)


@dataclass
class Board:
    name: str
    settings: dict = field(default_factory=dict)
    id: str = field(default_factory=new_id)


@dataclass
class Note:
    name: str
    text: str = ""
    id: str = field(default_factory=new_id)


@dataclass
class Folder:
    name: str
    children: list = field(default_factory=list)
    id: str = field(default_factory=new_id)


@dataclass
class Project:
    root: Folder = field(default_factory=lambda: Folder("Project"))


def _all_names(folder):
    for child in folder.children:
        yield child.name
        if isinstance(child, Folder):
            yield from _all_names(child)


def keep_items_in_folders(project):
    """Shape the tree the way the Project tree keeps it: only folders right under the project. A single top
    folder that holds only folders, as the old starter project had (Project1), is taken out; items that lie
    loose under the project go into a new folder at the place of the first of them. Returns the project."""
    root = project.root
    if (len(root.children) == 1 and isinstance(root.children[0], Folder) and root.children[0].children
            and all(isinstance(c, Folder) for c in root.children[0].children)):
        root.children[:] = root.children[0].children
    loose = [c for c in root.children if not isinstance(c, Folder)]
    if loose:
        names = set(_all_names(root))
        number = 1
        while f"Folder {number}" in names:
            number += 1
        place = root.children.index(loose[0])
        folders = [c for c in root.children if isinstance(c, Folder)]
        before = sum(1 for c in root.children[:place] if isinstance(c, Folder))
        root.children[:] = folders[:before] + [Folder(f"Folder {number}", loose)] + folders[before:]
    return project
