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
