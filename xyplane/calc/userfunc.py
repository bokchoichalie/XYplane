import ast
import re

import numpy as np

FUNCS = {
    "exp": np.exp, "ln": np.log, "log": np.log10, "log10": np.log10, "sqrt": np.sqrt, "abs": np.abs,
    "sin": np.sin, "cos": np.cos, "tan": np.tan, "asin": np.arcsin, "acos": np.arccos, "atan": np.arctan,
    "sinh": np.sinh, "cosh": np.cosh, "tanh": np.tanh, "erf": None,
}
CONSTS = {"PI": np.pi, "pi": np.pi}
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,9}$")
MAX_EXPR = 300
MAX_PARAMS = 10

try:
    from scipy.special import erf as _erf
    FUNCS["erf"] = _erf
except ImportError:
    del FUNCS["erf"]

_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod, ast.USub, ast.UAdd)


class UserFuncError(ValueError):
    pass


def compile_func(expr, params):
    expr = str(expr or "").strip()
    if not expr or len(expr) > MAX_EXPR:
        raise UserFuncError(f"The formula must be 1 to {MAX_EXPR} characters long")
    params = [str(p).strip() for p in (params or [])]
    if not 1 <= len(params) <= MAX_PARAMS:
        raise UserFuncError(f"There must be 1 to {MAX_PARAMS} parameters")
    reserved = set(FUNCS) | set(CONSTS) | {"x"}
    for p in params:
        if not NAME_RE.match(p) or p in reserved:
            raise UserFuncError(f"Parameter name '{p}' is not allowed (it must start with a letter, have at most 10 characters, and not be x or a function name)")
    if len(set(params)) != len(params):
        raise UserFuncError("Duplicate parameter names")
    src = expr.replace("^", "**")
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError as e:
        raise UserFuncError(f"Formula syntax error: {e.msg}") from None
    allowed_names = set(params) | {"x"} | set(CONSTS)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Expression, ast.Load) + _OPS):
            continue
        if isinstance(node, ast.BinOp) or isinstance(node, ast.UnaryOp):
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            continue
        if isinstance(node, ast.Name):
            if node.id in allowed_names or node.id in FUNCS:
                continue
            raise UserFuncError(f"Unknown name: {node.id}")
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FUNCS and not node.keywords and len(node.args) == 1:
                continue
            raise UserFuncError("Functions such as exp, ln, log, sqrt, abs, sin, cos, tan take only one argument")
        raise UserFuncError(f"The formula contains an expression that is not allowed: {type(node).__name__}")
    if "x" not in {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}:
        raise UserFuncError("The formula must contain x")
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            node.value = float(node.value)
    code = compile(tree, "<userfunc>", "eval")
    env0 = {"__builtins__": {}, **FUNCS, **CONSTS}

    def f(x, *p):
        x = np.asarray(x, float)
        with np.errstate(all="ignore"):
            v = eval(code, env0, {"x": x, **dict(zip(params, (float(q) for q in p)))})
        return np.broadcast_to(np.asarray(v, float), x.shape).astype(float)

    return f


def _num(v, d=None):
    try:
        f = float(v)
        return f if np.isfinite(f) else d
    except (TypeError, ValueError):
        return d


def user_model(cfg):
    u = cfg.get("user") or {}
    params = list(u.get("params") or [])
    consts = {}
    for k, v in list((u.get("constants") or {}).items())[:MAX_PARAMS]:
        if NAME_RE.match(str(k)) and k not in params and _num(v) is not None:
            consts[str(k)] = _num(v)
    f0 = compile_func(u.get("expr"), params + list(consts))
    cvals = [consts[k] for k in consts]
    f = (lambda x, *p: f0(x, *p, *cvals)) if consts else f0
    init = [_num(v, 1.0) for v in (u.get("init") or [])]
    init = (init + [1.0] * len(params))[:len(params)]
    b = u.get("bounds") or {}
    lo = [_num((b.get(p) or [None, None])[0], -np.inf) for p in params]
    hi = [_num((b.get(p) or [None, None])[1], np.inf) for p in params]
    for j in range(len(params)):
        if lo[j] >= hi[j]:
            raise UserFuncError(f"The lower bound of parameter {params[j]} is greater than or equal to its upper bound")
        init[j] = min(max(init[j], lo[j] if np.isfinite(lo[j]) else init[j]), hi[j] if np.isfinite(hi[j]) else init[j])
    m = dict(f=f, p=params, init=lambda x, y: list(init), eq=f"y = {u.get('expr')}", cat="User Defined")
    if any(np.isfinite(lo)) or any(np.isfinite(hi)):
        m["bounds"] = (lo, hi)
    return m


def derived_values(cfg, values):
    u = cfg.get("user") or {}
    params = list(u.get("params") or [])
    env = dict(zip(params, values))
    for k, v in (u.get("constants") or {}).items():
        if NAME_RE.match(str(k)) and _num(v) is not None:
            env[str(k)] = _num(v)
    out = []
    for d in (u.get("derived") or [])[:MAX_PARAMS]:
        name, expr = str(d.get("name") or "").strip(), str(d.get("expr") or "").strip()
        if not NAME_RE.match(name) or not expr:
            continue
        try:
            names = list(env)
            f = compile_func(f"({expr}) + 0*x", names)
            out.append({"name": name, "value": float(f([0.0], *[env[n] for n in names])[0])})
        except (UserFuncError, ValueError, TypeError, OverflowError) as e:
            out.append({"name": name, "error": str(e)})
    return out
