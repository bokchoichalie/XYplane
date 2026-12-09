import ast
import re
import warnings

import numpy as np


class FormulaError(Exception):
    pass


def _round(x, digits=0.0):
    return np.round(x, int(digits))


def _where(cond, a, b):
    return np.where(np.asarray(cond, dtype=bool), a, b)


# Each function has a fixed argument count. numpy ufuncs take `out` as their next
# positional argument, so `sin(A, B)` would otherwise write into column B.
FUNCTIONS = {
    "sin": (np.sin, 1), "cos": (np.cos, 1), "tan": (np.tan, 1),
    "asin": (np.arcsin, 1), "acos": (np.arccos, 1), "atan": (np.arctan, 1), "atan2": (np.arctan2, 2),
    "sinh": (np.sinh, 1), "cosh": (np.cosh, 1), "tanh": (np.tanh, 1),
    "exp": (np.exp, 1), "log": (np.log, 1), "log10": (np.log10, 1), "log2": (np.log2, 1),
    "sqrt": (np.sqrt, 1), "abs": (np.abs, 1), "floor": (np.floor, 1), "ceil": (np.ceil, 1),
    "sign": (np.sign, 1), "isnan": (np.isnan, 1), "round": (_round, (1, 2)), "where": (_where, 3),
    "mean": (np.nanmean, 1), "std": (lambda x: np.nanstd(x, ddof=1), 1), "median": (np.nanmedian, 1),
    "sum": (np.nansum, 1), "min": (np.nanmin, 1), "max": (np.nanmax, 1),
}
CONSTANTS = {"pi": np.pi, "e": np.e, "nan": np.nan, "inf": np.inf}

_BINARY = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.true_divide,
           ast.Pow: np.power, ast.Mod: np.mod}
_COMPARE = {ast.Lt: np.less, ast.LtE: np.less_equal, ast.Gt: np.greater, ast.GtE: np.greater_equal,
            ast.Eq: np.equal, ast.NotEq: np.not_equal}
_BRACED = re.compile(r"\{([^{}]*)\}")
_PLACEHOLDER = "__braced_{}"


def _parse(text):
    braced = {}

    def keep(match):
        key = _PLACEHOLDER.format(len(braced))
        braced[key] = match.group(1).strip()
        return key

    # `^` is the power sign in spreadsheets. Python's `^` has lower precedence than `+`,
    # so it is replaced in the text instead of being mapped to power in the tree.
    source = _BRACED.sub(keep, text).replace("^", "**")
    if not source.strip():
        raise FormulaError("empty formula")
    try:
        tree = ast.parse(source.strip(), mode="eval")
    except SyntaxError:
        raise FormulaError("syntax error") from None
    return tree.body, braced


def _find_column(sheet, name, braced):
    if name in braced:
        key = braced[name]
        hits = [c for c in sheet.columns if c.long_name == key] or [c for c in sheet.columns if c.name == key]
    else:
        key = name
        hits = [c for c in sheet.columns if c.name == key]
    if len(hits) > 1:
        raise FormulaError(f"ambiguous column name: {key}")
    if not hits and name in braced:
        raise FormulaError(f"unknown column: {key}")
    return hits[0] if hits else None


def _referenced(node, braced, sheet):
    callee = {id(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)}
    found = []
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and id(n) not in callee:
            col = _find_column(sheet, n.id, braced)
            if col is not None and not any(c is col for c in found):
                found.append(col)
    return found


def references(text, sheet):
    node, braced = _parse(text)
    return _referenced(node, braced, sheet)


class _Evaluator:
    def __init__(self, sheet, braced, rows):
        self.sheet = sheet
        self.braced = braced
        self.rows = rows
        self.handlers = {ast.Constant: self.constant, ast.Name: self.name, ast.BinOp: self.binary,
                         ast.UnaryOp: self.unary, ast.Compare: self.compare, ast.BoolOp: self.boolean,
                         ast.Call: self.call}

    def run(self, node):
        handler = self.handlers.get(type(node))
        if handler is None:
            raise FormulaError(f"not allowed in a formula: {type(node).__name__}")
        return handler(node)

    def constant(self, node):
        # Numbers become floats so that `9**9**9` overflows to inf instead of
        # building a huge Python integer.
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise FormulaError(f"not a number: {node.value!r}")
        return float(node.value)

    def name(self, node):
        col = _find_column(self.sheet, node.id, self.braced)
        if col is not None:
            out = np.full(self.rows, np.nan)
            out[:len(col.values)] = col.values
            return out
        # Columns win over `i` and constants: a current column named `i` must not
        # silently turn into row numbers.
        if node.id == "i":
            return np.arange(1, self.rows + 1, dtype=np.float64)
        if node.id in CONSTANTS:
            return CONSTANTS[node.id]
        raise FormulaError(f"unknown name: {node.id}")

    def binary(self, node):
        op = _BINARY.get(type(node.op))
        if op is None:
            raise FormulaError("operator not allowed")
        return op(self.run(node.left), self.run(node.right))

    def unary(self, node):
        value = self.run(node.operand)
        if isinstance(node.op, ast.USub):
            return np.negative(value)
        if isinstance(node.op, ast.UAdd):
            return value
        if isinstance(node.op, ast.Not):
            return np.logical_not(value)
        raise FormulaError("operator not allowed")

    def compare(self, node):
        result = True
        left = self.run(node.left)
        for op, right_node in zip(node.ops, node.comparators):
            func = _COMPARE.get(type(op))
            if func is None:
                raise FormulaError("comparison not allowed")
            right = self.run(right_node)
            result = np.logical_and(result, func(left, right))
            left = right
        return result

    def boolean(self, node):
        func = np.logical_and if isinstance(node.op, ast.And) else np.logical_or
        values = [self.run(v) for v in node.values]
        result = values[0]
        for v in values[1:]:
            result = func(result, v)
        return result

    def call(self, node):
        if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
            raise FormulaError("unknown function")
        if node.keywords:
            raise FormulaError("keyword arguments not allowed")
        func, count = FUNCTIONS[node.func.id]
        allowed = count if isinstance(count, tuple) else (count,)
        if len(node.args) not in allowed:
            raise FormulaError(f"{node.func.id}() takes {' or '.join(map(str, allowed))} argument(s)")
        return func(*[self.run(a) for a in node.args])


def evaluate(text, sheet, target=None):
    node, braced = _parse(text)
    refs = _referenced(node, braced, sheet)
    if target is not None and any(c is target for c in refs):
        raise FormulaError("formula refers to its own column")
    for col in refs:
        if not col.is_numeric:
            raise FormulaError(f"column {col.name} is text")
    pool = refs or [c for c in sheet.columns if c is not target]
    rows = max((len(c.values) for c in pool), default=0)

    # Spreadsheet behavior: log(0) gives -inf and 0/0 gives NaN without stopping.
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        try:
            result = np.asarray(_Evaluator(sheet, braced, rows).run(node), dtype=np.float64)
        except (TypeError, ValueError, OverflowError) as e:
            raise FormulaError(str(e)) from None
    if result.ndim == 0:
        result = np.full(rows, float(result))
    if result.shape != (rows,):
        raise FormulaError("result has the wrong length")
    return result


def recalculate(sheet):
    errors = {}
    columns = {c.id: c for c in sheet.columns if c.formula.strip()}
    deps = {}
    for cid, col in columns.items():
        try:
            deps[cid] = [c.id for c in references(col.formula, sheet) if c.id in columns]
        except FormulaError as e:
            errors[cid] = str(e)
            deps[cid] = []

    order, state = [], {}

    def visit(cid, stack):
        if state.get(cid) == "done":
            return
        if state.get(cid) == "open":
            for member in stack[stack.index(cid):]:
                errors.setdefault(member, "circular reference")
            return
        state[cid] = "open"
        for dep in deps[cid]:
            visit(dep, stack + [cid])
        state[cid] = "done"
        order.append(cid)

    for cid in columns:
        visit(cid, [])

    for cid in order:
        if cid in errors:
            continue
        col = columns[cid]
        bad = [columns[d].name for d in deps[cid] if d in errors]
        if bad:
            errors[cid] = f"column {bad[0]} has an error"
            continue
        try:
            col.values = evaluate(col.formula, sheet, target=col)
        except FormulaError as e:
            errors[cid] = str(e)
    return errors
