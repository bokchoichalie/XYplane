"""Find private names the application gives its Qt subclasses that the stand-in toolkit uses itself.

The stand-in classes are plain Python, so `self._title = QLabel()` in a subclass of the application would
replace the stand-in's own `_title`. The real Qt has no such names. This tool lists every clash:

    python web/tools/check_names.py

It reads both sides as source (no import). Exit code 1 when a clash exists.
"""

import ast
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent
ROOT = WEB.parent
STAND_IN = WEB / "py" / "PySide6"
APPLICATION = ROOT / "xyplane"


def _private(name):
    return name.startswith("_") and not (name.startswith("__") and name.endswith("__"))


def _base_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _members(cls):
    """({method name: line}, {attribute name: line}) of the private names a class body defines or assigns on
    `self`."""
    methods, attributes = {}, {}

    def note(found, name, line):
        if _private(name):
            found.setdefault(name, line)

    for item in cls.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            note(methods, item.name, item.lineno)
            for node in ast.walk(item):
                if (isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
                        and isinstance(node.value, ast.Name) and node.value.id == "self"):
                    note(attributes, node.attr, node.lineno)
        elif isinstance(item, ast.Assign):
            for target in item.targets:
                if isinstance(target, ast.Name):
                    note(attributes, target.id, item.lineno)
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            note(attributes, item.target.id, item.lineno)
    return methods, attributes


def _stored_names(cls):
    """Private names a class body defines or assigns on `self`, with the line of the first use."""
    methods, attributes = _members(cls)
    return {**attributes, **methods}


def _classes(folder):
    """{class name: [(path, ClassDef)]} of every class in a source tree."""
    out = {}
    for path in sorted(folder.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                out.setdefault(node.name, []).append((path, node))
    return out


def _closure(name, classes, seen=None):
    """`name` and all its base classes that the tree defines."""
    seen = seen if seen is not None else []
    if name in seen or name not in classes:
        return seen
    seen.append(name)
    for _, node in classes[name]:
        for base in node.bases:
            _closure(_base_name(base), classes, seen)
    return seen


def clashes():
    toolkit = _classes(STAND_IN)
    application = _classes(APPLICATION)
    toolkit_names = {}
    for name, definitions in toolkit.items():
        merged = {}
        for _, node in definitions:
            merged.update(_stored_names(node))
        toolkit_names[name] = merged

    def qt_bases(name, seen):
        """The stand-in classes an application class derives from."""
        if name in seen:
            return set()
        seen.add(name)
        out = set()
        for _, node in application.get(name, ()):
            for base in node.bases:
                base = _base_name(base)
                if base in application:
                    out |= qt_bases(base, seen)
                elif base in toolkit:
                    out.add(base)
        return out

    found = []
    for name, definitions in sorted(application.items()):
        bases = qt_bases(name, set())
        if not bases:
            continue
        reserved = {}
        for base in sorted(bases):
            for ancestor in _closure(base, toolkit):
                for private in toolkit_names[ancestor]:
                    reserved.setdefault(private, ancestor)
        for path, node in definitions:
            for private, line in sorted(_stored_names(node).items()):
                if private in reserved:
                    found.append((path.relative_to(ROOT).as_posix(), line, name, private, reserved[private]))
    return found


def kind_clashes():
    """Inside the stand-in: a private name that is a method in one class and data in a class derived from it,
    or the other way round. One of the two then breaks the other."""
    toolkit = _classes(STAND_IN)
    members = {}
    for name, definitions in toolkit.items():
        methods, attributes = {}, {}
        for _, node in definitions:
            found_methods, found_attributes = _members(node)
            methods.update(found_methods)
            attributes.update(found_attributes)
        # A name a class uses both ways is its own business (a method replaced per instance on purpose).
        members[name] = ({k: v for k, v in methods.items() if k not in attributes},
                         {k: v for k, v in attributes.items() if k not in methods})
    found = []
    for name, definitions in sorted(toolkit.items()):
        path = definitions[0][0].relative_to(ROOT).as_posix()
        methods, attributes = members[name]
        for ancestor in _closure(name, toolkit)[1:]:
            base_methods, base_attributes = members[ancestor]
            for private, line in sorted(attributes.items()):
                if private in base_methods:
                    found.append((path, line, name, private, f"a method of {ancestor}"))
            for private, line in sorted(methods.items()):
                if private in base_attributes:
                    found.append((path, line, name, private, f"data of {ancestor}"))
    return found


def main():
    found = clashes()
    for path, line, cls, private, owner in found:
        print(f"{path}:{line}: {cls}.{private} is also a name of the stand-in {owner}")
    inside = kind_clashes()
    for path, line, cls, private, what in inside:
        print(f"{path}:{line}: {cls}.{private} is {what}")
    print(f"{len(found)} clash(es), {len({f[3] for f in found})} distinct name(s); "
          f"{len(inside)} inside the stand-in")
    return 1 if found or inside else 0


if __name__ == "__main__":
    sys.exit(main())
