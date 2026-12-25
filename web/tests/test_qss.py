"""Tests of the Qt Style Sheet engine of the stand-in."""

import ast
from pathlib import Path

import pytest

from PySide6 import _qss  # noqa: E402  conftest.py has put the stand-in PySide6 first on sys.path.
from PySide6._qss import (Style, content_rect, draw_box, outer_size, parse, parse_color_rgba,
                          parse_linear_gradient, resolve)

try:
    from PySide6 import _paint  # noqa: F401
    from PySide6 import _geom  # noqa: F401
    HAS_PAINT = True
except ImportError:
    HAS_PAINT = False

needs_paint = pytest.mark.skipif(not HAS_PAINT, reason="PySide6._paint or PySide6._geom is not written yet")

UI = Path(__file__).resolve().parents[2] / "xyplane" / "ui"


# ---------------------------------------------------------------------------------------------- fakes

class FakeWidget:
    """The duck-typed widget protocol of the engine."""

    app_sheet = ""

    def __init__(self, classes=("QWidget", "QObject"), name="", parent=None, props=None, sheet=""):
        self.classes = tuple(classes)
        self.name = name
        self.parent = parent
        self.props = dict(props or {})
        self.sheet = sheet
        self._qss_cache = {}

    def _qss_classes(self):
        return self.classes

    def objectName(self):
        return self.name

    def property(self, name):
        return self.props.get(name)

    def parentWidget(self):
        return self.parent

    def _qss_sheets(self):
        chain = []
        w = self
        while w is not None:
            chain.append(w)
            w = w.parent
        sheets = [(parse(self.app_sheet), None)] if self.app_sheet else []
        for w in reversed(chain):
            if w.sheet:
                sheets.append((parse(w.sheet), w))
        return sheets


def widget(app="", **kw):
    FakeWidget.app_sheet = app
    return FakeWidget(**kw)


@pytest.fixture(autouse=True)
def _reset_app_sheet():
    FakeWidget.app_sheet = ""
    yield
    FakeWidget.app_sheet = ""


BUTTON = ("IconButton", "KitButton", "QToolButton", "QAbstractButton", "QWidget", "QObject")


def decl(text):
    return Style.from_text(text)


# ------------------------------------------------------------------------------------------ the corpus

def _string_constants(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out[target.id] = node.value.value
    return out


class _Fill(dict):
    def __missing__(self, key):
        return "#102030"


def _filled(template):
    """`template` with its `%(name)s` placeholders filled from the colors of theme.py."""
    colors = {k.lower(): v for k, v in _string_constants(UI / "theme.py").items() if v.startswith("#")}
    values = _Fill(colors, edge=colors["panel_edge"], bar=8, radius=4,
                   chevron_img="C:/tmp/chevron.png", check_img="C:/tmp/check.png", close_img="C:/tmp/close.png")
    return template % values


LINE, LINE2, TEXT2, TEXT3, INK = "#DDE6F0", "#CBD8E6", "#3B5578", "#5D7896", "#0B2242"
ACCENT, ACCENT_BG, WORK, PANEL, DISABLED = "#0992AA", "#E3F4F6", "#FFFFFF", "#F8FAFD", "#8A9BB2"
TIP_BG, TIP_BORDER, TIP_TEXT = "#E8F8F4", "#9ADCCF", "#0B2242"
BUBBLE = "#EAF2FB"

# The sheets the widgets build from f-strings, with the colors filled in as the code does.
FSTRING_SHEETS = [
    f"QFrame#AnalysisTop {{ border: 0; border-bottom: 1px solid {LINE}; }}",
    f"QLabel#StepLine {{ color: {TEXT2}; font-size: 11px; }}",
    f"color: {INK};",
    f"font-size: 11px; color: {TEXT2};",
    f"background: #FFFFFF; border: 1px solid {LINE}; border-radius: 4px;",
    (f"#AnalysisPicker {{ background: #FFFFFF; }}"
     f"QFrame#PickerHeader {{ border: 0; border-bottom: 1px solid {LINE}; }}"
     f"QFrame#PickerFooter {{ border: 0; border-top: 1px solid {LINE}; }}"
     f"QFrame#PickerSide {{ border: 0; border-left: 1px solid {LINE}; }}"
     f"QLabel#PickerHeading {{ font-size: 14px; font-weight: 600; }}"
     f"QLabel#PickerLabel {{ font-size: 11px; color: {TEXT2}; }}"
     f"QLineEdit#PickerSearch {{ border: 1px solid {LINE2}; border-radius: 4px; padding: 0 10px;"
     f" background: #FFFFFF; }}"
     f"QListWidget#PickerCategories {{ background: {PANEL}; border: 0;"
     f" border-right: 1px solid {LINE}; padding-top: 8px; outline: 0; }}"
     f"QScrollArea#PickerScroll, QWidget#PickerHost {{ background: #FFFFFF; }}"
     f"QToolButton#AnalysisTile {{ border: 1px solid {LINE}; border-radius: 6px; background: #FFFFFF; }}"
     f"QToolButton#AnalysisTile:hover, QToolButton#AnalysisTile:checked {{ border-color: {ACCENT};"
     f" background: {ACCENT_BG}; }}"),
    (f"#AssistantSettings {{background: {WORK}; border: 1px solid {LINE2}; border-radius: 6px;}}"
     f"#AssistantSettings QLabel#FieldLabel {{color: {TEXT2}; font-size: 11px;}}"
     f"#AssistantSettings QComboBox {{border: 1px solid {LINE2}; border-radius: 4px; padding: 0 8px;"
     f"min-height: 24px; background: {WORK};}}"
     f"#AssistantSettings QPushButton:hover {{border-color: {ACCENT};}}"),
    "font-weight: 600;",
    (f"QLabel#UsageLine {{color: {TEXT2}; font-size: 11px;}}"
     f"QComboBox#ModelSwitch {{border: 1px solid {LINE2}; border-radius: 4px; padding: 0 6px;"
     f"background: {WORK}; color: {TEXT2}; font-size: 11px;}}"
     f"#AssistantLog, #AssistantLogBody {{background: {PANEL};}}"
     f"QFrame#UserBubble {{background: {BUBBLE}; border-radius: 8px;}}"
     f"QFrame#AssistantApproval {{background: {WORK}; border: 1px solid {LINE2};"
     "border-radius: 6px;}"
     f"QPushButton#AssistantPrimary {{background: {ACCENT}; color: #FFFFFF; border: none;"
     "border-radius: 4px; padding: 0 12px; font-weight: 600;}"
     f"QPushButton#AssistantPrimary:disabled {{background: {DISABLED};}}"),
    f"QFrame#FormatRow {{ border: 0; border-top: 1px solid {LINE}; background: {WORK}; }}",
    (f"QLabel {{ background: {TIP_BG}; color: {TIP_TEXT};"
     f" border: 1px solid {TIP_BORDER}; border-radius: 4px;"
     f" padding: 5px 8px; font-size: 11px; }}"),
    f"CommandPalette {{ background: {WORK}; border: 1px solid {LINE2}; }}",
    f"QWidget#PageBar {{ background: {WORK}; border-bottom: 1px solid {LINE}; }}",
    f"QToolButton:checked {{ background: {ACCENT_BG}; border: 1px solid {ACCENT}; }}",
    (f"QPushButton {{ border: 1px solid {LINE2}; border-radius: 4px;"
     f" padding: 6px 14px; background: {WORK}; color: {INK}; font-weight: 600; }}"
     f"QPushButton:checked {{ background: {ACCENT_BG}; border-color: {ACCENT}; color: {INK}; }}"),
    (f"QPushButton {{ border: 1px solid {LINE2}; border-radius: 4px;"
     f" padding: 6px 10px; background: {PANEL}; color: {TEXT2}; text-align: left; }}"
     f"QPushButton:checked {{ background: {ACCENT_BG}; border-color: {ACCENT};"
     f" color: {INK}; font-weight: 600; }}"),
    f"font-family: Consolas, Menlo, monospace; font-size: 12px; font-weight: 600; color: {ACCENT}; border: 0;",
    f"QFrame {{ background: {WORK}; border: 1px solid {LINE2}; border-radius: 4px; }}",
    (f"border: 1px solid {LINE2}; border-radius: 3px; padding: 0 4px;"
     f" background: {WORK}; font-size: 11px; color: {TEXT2};"),
    "background: transparent;",
    f"background: {PANEL};",
    f"color: {LINE};",
    f"background: {PANEL}; border-bottom: 1px solid {LINE};",
    f"QPlainTextEdit {{ background: {WORK}; color: {INK}; border: 0; padding: 16px 20px; }}",
    ("QPushButton { border: 1px solid #CBD8E6; border-radius: 4px; padding: 3px 10px; background: #FFFFFF;"
     " color: #0B2242; font-size: 12px; }QPushButton:hover { border-color: #0992AA; }"
     "QPushButton:checked { background: #E3F4F6; border-color: #0992AA; font-weight: 600; }"),
    (f"QFrame#KitColumnChip {{ border: 1px solid {LINE}; background: {WORK}; border-radius: 12px; }}"
     f" QFrame#KitColumnChip QLabel {{ border: 0; background: transparent; font-size: 11px;"
     f" color: {INK}; }}"
     f" QFrame#KitColumnChip {{ border-color: {LINE2}; background: #FFFFFF; }}"),
    (f"QToolButton {{ border: 1px solid {LINE}; border-radius: 6px; background: #FFFFFF; font-size: 11px; }}"
     f"QToolButton:hover, QToolButton[picked=\"true\"] {{ border-color: {ACCENT}; background: {ACCENT_BG}; }}"
     f"QToolButton:disabled {{ background: #FFFFFF; }}"),
    "QScrollArea { background: transparent; }",
    "font-size: 10px;",
    ("QToolButton { border: 1px solid %s; border-radius: 4px; padding: 0 8px;"
     " text-align: left; background: #FFFFFF; } QToolButton::menu-indicator { image: none; }" % LINE2),
    f"QTreeWidget#SeriesList {{ border: 1px solid {LINE2}; border-radius: 4px; }}",
    f"QFrame#SeriesRow {{ border: 0; border-bottom: 1px solid {LINE}; }}",
    f"QFrame#TurnRow {{ border: 1px solid {LINE}; border-radius: 4px; }}",
    f"background: {ACCENT}; border: 1px solid {LINE2}; border-radius: 3px;",
    (f"QPushButton {{ border: 0; padding: 0; text-align: left; color: {ACCENT}; background: transparent; }}"
     f"QPushButton:hover {{ text-decoration: underline; }}"
     f"QPushButton:disabled {{ color: {TEXT2}; text-decoration: none; }}"),
    f"QTextBrowser#ReportView {{ background: {WORK}; border: 0; }}",
    (f"font-size: 15px; font-weight: 600; color: {INK}; background: transparent;"),
    (f"QPushButton {{ padding: 0 10px; border: 1px solid {LINE2}; border-radius: 4px;"
     f" background: #FFFFFF; color: {INK}; }}"
     f"QPushButton:hover {{ background: {PANEL}; border-color: {ACCENT}; }}"),
    f"color: {TEXT2}; padding: 0 18px 0 12px;",
    "QPushButton#SearchButton { min-width: 262px; max-width: 262px; }",
    f"""
QTableView {{
    border: 0;
    gridline-color: {LINE2};
    background: {WORK};
    selection-background-color: {ACCENT_BG};
    selection-color: {INK};
}}
QHeaderView::section:vertical {{
    background: {PANEL};
    color: {TEXT2};
    border: 0;
    border-right: 1px solid {LINE2};
    border-bottom: 1px solid {LINE2};
    padding: 0 8px;
}}
QTableCornerButton::section {{
    background: {PANEL};
    border: 0;
    border-right: 1px solid {LINE2};
}}
QWidget#SourceBar {{ background: {PANEL}; border-bottom: 1px solid {LINE}; }}
""",
    f"QLabel#SelectionStats {{\n    color: {TEXT2};\n}}\n",
    f"QFrame#KitHSeparator {{ background: {LINE}; border: 0; }}",
    "QLabel#KitReplyText { background: transparent; border: 0; }",
    f"QLabel#KitSectionTitle {{ color: {TEXT2}; background: transparent; border: 0; }}",
    (f"QLabel#KitRoleChip {{ font-size: 11px; padding: 0 5px; border-radius: 3px;"
     f" border: 1px solid {LINE2}; background: {WORK}; color: {INK}; }}"),
    (f"QLabel#KitUserBubble {{ padding: 5px 9px; border-radius: 8px; background: {BUBBLE};"
     f" color: {INK}; }}"),
    (f"QFrame#KitApprovalCard {{ border: 1px solid {LINE2}; border-radius: 6px;"
     f" background: {WORK}; }}"
     f" QFrame#KitApprovalCard QLabel {{ border: 0; background: transparent; }}"),
    (f"QPlainTextEdit#KitMessageInput {{ padding: 4px 6px; border: 1px solid {LINE2};"
     f" border-radius: 4px; background: {WORK}; color: {INK}; }}"),
    (f"QLabel#KitStatusPill {{ padding: 1px 8px; border-radius: 4px; background: {ACCENT_BG};"
     f" border: 1px solid {ACCENT}; color: {INK}; font-size: 11px; }}"),
]


def corpus_sheets():
    """(label, text) of every style sheet the application builds."""
    out = []
    theme = _string_constants(UI / "theme.py")
    if "_STYLESHEET" in theme:
        out.append(("theme._STYLESHEET", _filled(theme["_STYLESHEET"])))
    kit = _string_constants(UI / "kit.py")
    for name, text in kit.items():
        if name.endswith("_QSS"):
            out.append((f"kit.{name}", _filled(text)))
    for i, text in enumerate(FSTRING_SHEETS):
        out.append((f"fstring[{i}]", text))
    return out


CORPUS = corpus_sheets()


@pytest.mark.parametrize("label,text", CORPUS, ids=[c[0] for c in CORPUS])
def test_corpus_parses_without_dropped_fragments(label, text):
    sheet = parse(text)
    assert sheet.errors == []
    assert sheet.rules


def test_corpus_has_the_application_sheet_and_kit_sheets():
    labels = [c[0] for c in CORPUS]
    assert "theme._STYLESHEET" in labels
    assert "kit._FIELD_QSS" in labels
    assert "kit._SCROLL_QSS" in labels


def test_application_sheet_rule_count_and_selectors():
    sheet = parse(dict(CORPUS)["theme._STYLESHEET"])
    assert len(sheet.rules) > 80
    subs = {r.sub for r in sheet.rules}
    assert {"", "item", "tab", "pane", "handle", "indicator", "drop-down", "down-arrow", "close-button",
            "separator", "icon", "up-button", "down-button"} <= subs


def test_corpus_selectors_and_properties_resolve():
    names = set()
    for _, text in CORPUS:
        for rule in parse(text).rules:
            for name, _value in rule.declarations:
                names.add(name)
    assert {"background-color", "border-top-width", "selection-background-color", "qproperty-buttonSymbols",
            "image", "subcontrol-position", "text-decoration", "gridline-color", "show-decoration-selected",
            "outline", "spacing", "top", "min-height"} <= names


# ------------------------------------------------------------------------------------------ parse basics

def test_parse_is_cached_by_text():
    assert parse("QLabel { color: red }") is parse("QLabel { color: red }")


def test_parse_never_raises_on_garbage():
    for text in ("}{", "{{{", "}}}", "::: ;;; {", "QLabel {", "a { b", "@import 'x'; QLabel { color: red }",
                 "QLabel[ { color: red }", "QLabel { color }", "QLabel { : red }", "", "   ", None):
        sheet = parse(text)
        assert isinstance(sheet.rules, list)


def test_bad_fragments_are_collected_and_good_ones_kept():
    sheet = parse("QLabel { color }  QPushButton[ { color: red }  QLineEdit { color: blue; : x }")
    assert len(sheet.errors) == 3
    assert [r.selector.compounds[-1].tag for r in sheet.rules] == ["QLineEdit"]


def test_unterminated_block_is_read_to_the_end():
    sheet = parse("QLabel { color: red; font-size: 11px")
    assert [n for n, _ in sheet.rules[0].declarations] == ["color", "font-size"]


def test_comments_are_stripped():
    sheet = parse("/* a { b } */ QLabel /* x */ { /* y */ color: red; /* z: 1 */ }")
    assert sheet.errors == []
    assert sheet.rules[0].declarations == [("color", "red")]


def test_rule_glued_to_the_previous_block():
    sheet = parse("QLabel { color: red; }QPushButton { color: blue; }")
    assert len(sheet.rules) == 2 and sheet.errors == []


def test_text_without_brace_is_one_universal_rule():
    sheet = parse("color: red; border: 0")
    assert len(sheet.rules) == 1
    assert sheet.rules[0].selector.compounds[0].tag is None
    w = widget(classes=("QLabel", "QWidget", "QObject"), sheet="color: red; border: 0")
    assert resolve(w).raw("color") == "red"
    assert resolve(w).border_widths() == (0, 0, 0, 0)


def test_comma_list_gives_one_rule_per_selector():
    sheet = parse("QLabel, QPushButton#a, #b { color: red }")
    assert len(sheet.rules) == 3
    assert sheet.rules[1].specificity == (1, 0, 1)


def test_quoted_value_with_braces_and_semicolons():
    sheet = parse('QLabel[text="a;b{c}"] { color: red; }')
    assert sheet.errors == []
    assert sheet.rules[0].selector.compounds[0].attrs == [("text", "=", "a;b{c}")]


def test_important_is_stripped():
    assert parse("* { color: red !important }").rules[0].declarations == [("color", "red")]


def test_rule_with_no_declarations_is_dropped_without_error():
    sheet = parse("QLabel { }")
    assert sheet.rules == [] and sheet.errors == []


# --------------------------------------------------------------------------------------------- matching

def test_type_selector_matches_subclasses():
    w = widget(app="QToolButton { color: red }", classes=BUTTON)
    assert resolve(w).raw("color") == "red"
    assert resolve(widget(app="QToolButton { color: red }", classes=("QLabel", "QWidget"))).is_empty()


def test_class_selector_matches_only_the_first_name():
    w = widget(app=".QToolButton { color: red } .KitButton { color: blue }", classes=BUTTON)
    assert resolve(w).is_empty()
    w = widget(app=".IconButton { color: green }", classes=BUTTON)
    assert resolve(w).raw("color") == "green"


def test_id_selector():
    w = widget(app="QToolButton#a { color: red } #b { color: blue }", classes=BUTTON, name="a")
    assert resolve(w).raw("color") == "red"
    w.name = "b"
    w._qss_cache.clear()
    assert resolve(w).raw("color") == "blue"


def test_universal_selector():
    assert resolve(widget(app="* { color: red }")).raw("color") == "red"
    assert resolve(widget(app="*#x { color: red }", name="x")).raw("color") == "red"


def test_property_selector_with_bool_and_text():
    app = ('QWidget[labeled="true"] { color: red } QWidget[labeled="false"] { color: blue }'
           ' QWidget[tone="text2"] { margin-left: 1px } QWidget[n="3"] { margin-top: 2px }')
    assert resolve(widget(app=app, props={"labeled": True})).raw("color") == "red"
    assert resolve(widget(app=app, props={"labeled": False})).raw("color") == "blue"
    assert resolve(widget(app=app, props={"labeled": "true"})).raw("color") == "red"
    assert resolve(widget(app=app, props={})).is_empty()
    w = widget(app=app, props={"tone": "text2", "n": 3})
    assert resolve(w).raw("margin-left") == "1px"
    assert resolve(w).raw("margin-top") == "2px"


def test_property_operators():
    app = ('*[a~="y"] { margin-top: 1px } *[b|="en"] { margin-right: 1px } *[c^="ab"] { margin-bottom: 1px }'
           ' *[c$="yz"] { margin-left: 1px } *[d*="mid"] { padding-top: 1px } *[e] { padding-right: 1px }')
    w = widget(app=app, props={"a": "x y z", "b": "en-US", "c": "abxyz", "d": "a mid b", "e": 0})
    s = resolve(w)
    for name in ("margin-top", "margin-right", "margin-bottom", "margin-left", "padding-top", "padding-right"):
        assert s.has(name), name


def test_descendant_and_child_combinators():
    root = FakeWidget(classes=("QFrame", "QWidget"), name="Card")
    mid = FakeWidget(classes=("QWidget", "QObject"), parent=root)
    label = FakeWidget(classes=("QLabel", "QWidget"), parent=mid)
    direct = FakeWidget(classes=("QLabel", "QWidget"), parent=root)
    FakeWidget.app_sheet = "QFrame#Card QLabel { color: red } QFrame#Card > QLabel { margin-top: 1px }"
    assert resolve(label).raw("color") == "red"
    assert not resolve(label).has("margin-top")
    assert resolve(direct).raw("margin-top") == "1px"
    assert resolve(root).is_empty()


def test_three_level_chain_with_backtracking():
    a = FakeWidget(classes=("QWidget",), name="A")
    b = FakeWidget(classes=("QScrollArea", "QWidget"), parent=a)
    c = FakeWidget(classes=("QWidget",), name="qt_scrollarea_viewport", parent=b)
    d = FakeWidget(classes=("QWidget",), parent=c)
    FakeWidget.app_sheet = ("QWidget#A QScrollArea > QWidget#qt_scrollarea_viewport > QWidget { color: red }"
                            " QWidget#A QScrollArea QWidget { margin-top: 1px }")
    assert resolve(d).raw("color") == "red"
    assert resolve(c).raw("margin-top") == "1px"
    assert not resolve(c).has("color")


def test_pseudo_states():
    w = widget(app="QWidget:hover { color: red } QWidget:hover:checked { margin-top: 1px }")
    assert resolve(w, "", {"hover"}).raw("color") == "red"
    assert not resolve(w, "", {"hover"}).has("margin-top")
    assert resolve(w, "", {"hover", "checked"}).has("margin-top")
    assert resolve(w, "", set()).is_empty()


def test_negated_pseudo_state():
    w = widget(app="QWidget:!selected { color: red } QWidget:selected { color: blue }")
    assert resolve(w, "", set()).raw("color") == "red"
    assert resolve(w, "", {"selected"}).raw("color") == "blue"


def test_implied_state_pairs():
    w = widget(app="QWidget:enabled { color: red } QWidget:!enabled { margin-top: 1px }"
                   " QWidget:off { padding-top: 1px } QWidget:unchecked { padding-right: 1px }"
                   " QWidget:on { margin-left: 1px } QWidget:closed { margin-right: 1px }")
    s = resolve(w, "", set())
    assert s.has("color") and not s.has("margin-top")
    assert s.has("padding-top") and s.has("padding-right") and not s.has("margin-left") and s.has("margin-right")
    s = resolve(w, "", {"disabled"})
    assert not s.has("color") and s.has("margin-top")
    s = resolve(w, "", {"checked", "open"})
    assert not s.has("padding-top") and not s.has("padding-right") and s.has("margin-left")
    assert not s.has("margin-right")
    assert resolve(w, "", {"on"}).has("margin-left")


def test_sub_controls_apply_only_to_their_sub():
    w = widget(app="QComboBox { color: red } QComboBox::drop-down { width: 18px } QComboBox::down-arrow:hover"
                   " { height: 9px }", classes=("QComboBox", "QWidget"))
    assert resolve(w).raw("color") == "red" and not resolve(w).has("width")
    assert resolve(w, "drop-down").raw("width") == "18px" and not resolve(w, "drop-down").has("color")
    assert not resolve(w, "down-arrow").has("height")
    assert resolve(w, "down-arrow", {"hover"}).raw("height") == "9px"


def test_sub_control_after_id_and_state_order():
    w = widget(app="QTabWidget#EditorTabs > QTabBar::tab:!selected { height: 32px }",
               classes=("QTabBar", "QWidget"), parent=FakeWidget(classes=("QTabWidget", "QWidget"), name="EditorTabs"))
    assert resolve(w, "tab", set()).raw("height") == "32px"
    assert resolve(w, "tab", {"selected"}).is_empty()


def test_specificity_inside_one_sheet():
    app = "QWidget { color: a } QWidget:hover { color: b } QWidget#x { color: c } QWidget[p=\"1\"] { color: d }"
    assert resolve(widget(app=app, name="x", props={"p": 1}), "", {"hover"}).raw("color") == "c"
    # attribute and pseudo-state tie: the later rule wins
    assert resolve(widget(app=app, props={"p": 1}), "", {"hover"}).raw("color") == "d"
    assert resolve(widget(app=app, props={"p": 1})).raw("color") == "d"
    assert resolve(widget(app=app), "", set()).raw("color") == "a"


def test_type_count_breaks_a_tie():
    app = "QFrame QLabel { color: a } QLabel { color: b } * { color: c }"
    frame = FakeWidget(classes=("QFrame",))
    label = FakeWidget(classes=("QLabel",), parent=frame)
    FakeWidget.app_sheet = app
    assert resolve(label).raw("color") == "a"


def test_source_order_breaks_a_tie():
    assert resolve(widget(app="QWidget { color: a } QWidget { color: b }")).raw("color") == "b"


def test_merge_is_per_property_across_rules():
    w = widget(app="QWidget { color: a; margin-top: 1px } QWidget#x { color: b }", name="x")
    s = resolve(w)
    assert s.raw("color") == "b" and s.raw("margin-top") == "1px"


def test_own_sheet_beats_app_sheet_despite_specificity():
    w = widget(app="QWidget#x:hover { color: red }", name="x", sheet="* { color: blue }")
    assert resolve(w, "", {"hover"}).raw("color") == "blue"


def test_ancestor_sheet_applies_to_descendants_below_the_own_sheet():
    root = FakeWidget(classes=("QFrame",), name="Root", sheet="QLabel { color: green; margin-top: 2px }")
    label = FakeWidget(classes=("QLabel",), parent=root, sheet="color: blue")
    FakeWidget.app_sheet = "QLabel { color: red; margin-top: 1px; margin-left: 5px }"
    s = resolve(label)
    assert s.raw("color") == "blue"
    assert s.raw("margin-top") == "2px"
    assert s.raw("margin-left") == "5px"


def test_resolve_memoizes_in_the_widget_cache():
    w = widget(app="QWidget { color: red }")
    first = resolve(w)
    assert resolve(w) is first
    assert (("", frozenset())) in w._qss_cache
    w._qss_cache.clear()
    FakeWidget.app_sheet = "QWidget { color: blue }"
    assert resolve(w).raw("color") == "blue"


def test_widget_without_sheets_resolves_empty():
    class Bare:
        pass
    assert resolve(Bare()).is_empty()


def test_selector_pseudo_state_names_of_the_spec_are_known():
    for name in ("hover", "pressed", "checked", "unchecked", "indeterminate", "disabled", "enabled", "focus",
                 "selected", "on", "off", "open", "closed", "horizontal", "vertical", "first", "last", "middle",
                 "only-one", "top", "bottom", "left", "right", "has-children", "has-siblings", "adjoins-item",
                 "alternate", "active", "default", "flat", "editable", "read-only", "window", "next-selected",
                 "previous-selected", "movable", "floatable", "closable", "edit-focus", "exclusive",
                 "non-exclusive", "no-frame"):
        assert name in _qss.PSEUDO_STATES
    for name in ("item", "tab", "indicator", "handle", "separator", "pane", "close-button", "drop-down",
                 "down-arrow", "up-button", "down-button", "section", "branch", "add-line", "sub-line", "add-page",
                 "sub-page", "title", "chunk", "groove", "tear", "scroller", "icon", "menu-indicator",
                 "menu-button", "text", "corner", "tab-bar", "left-arrow", "right-arrow"):
        assert name in _qss.SUB_CONTROLS


def test_app_sheet_cascade_on_real_selectors():
    app = dict(CORPUS)["theme._STYLESHEET"]
    tool = widget(app=app, classes=BUTTON, props={"labeled": True})
    s = resolve(tool, "", set())
    assert s.border_widths() == (1, 1, 1, 1)
    assert s.raw("font-weight") == "600"
    assert resolve(tool, "", {"hover"}).raw("background-color") == "#E3F4F6"
    plain = widget(app=app, classes=BUTTON)
    assert resolve(plain).border_widths() == (0, 0, 0, 0)
    assert resolve(plain).raw("background-color") == "transparent"

    tab = widget(app=app, classes=("QTabBar", "QWidget"))
    selected = resolve(tab, "tab", {"selected"})
    assert selected.border_widths() == (2, 1, 0, 1)
    unselected = resolve(tab, "tab", set())
    assert unselected.border_widths() == (1, 1, 0, 1)
    assert unselected.length("height") == 30 and selected.length("height") == 31

    editor_bar = widget(app=app, classes=("QTabBar", "QWidget"),
                        parent=FakeWidget(classes=("QTabWidget", "QWidget"), name="EditorTabs"))
    assert resolve(editor_bar, "tab", {"selected"}).border_widths() == (3, 1, 1, 1)
    assert resolve(editor_bar, "tab", {"selected"}).raw("margin-bottom") == "-1px"
    assert resolve(editor_bar, "tab", set()).border_widths() == (1, 1, 1, 1)


# ------------------------------------------------------------------------------------------------ lengths

def test_lengths():
    s = decl("margin-top: 12px; margin-right: 12; margin-bottom: 0; margin-left: -1px; padding-top: 1.5em;"
             " padding-right: 2ex; padding-bottom: 9pt; padding-left: .5px")
    assert s.margins() == (12, 12, 0, -1)
    assert s.padding() == (18, 12, 12, 0.5)
    assert s.length("padding-top") == 18
    assert s.length("nothing") is None
    assert s.length("nothing", 7) == 7
    assert decl("width: bad").length("width", 3) == 3


def test_min_max_width_height():
    s = decl("min-width: 262px; max-width: 300px; min-height: 24px; max-height: 40px; width: 18px; height: 26px")
    assert (s.min_width, s.max_width, s.min_height, s.max_height, s.width, s.height) == (262, 300, 24, 40, 18, 26)
    e = decl("color: red")
    assert e.min_width is None and e.height is None


# ------------------------------------------------------------------------------------------------ colors

@pytest.mark.parametrize("text,expected", [
    ("#fff", (255, 255, 255, 255)),
    ("#0992AA", (9, 146, 170, 255)),
    ("#0992aa", (9, 146, 170, 255)),
    ("#80ff0000", (255, 0, 0, 128)),
    ("#8f00", (255, 0, 0, 136)),
    ("red", (255, 0, 0, 255)),
    ("RebeccaPurple", None),
    ("darkslategray", (47, 79, 79, 255)),
    ("transparent", (0, 0, 0, 0)),
    ("rgb(1, 2, 3)", (1, 2, 3, 255)),
    ("rgb(100%, 0%, 50%)", (255, 0, 128, 255)),
    ("rgba(0, 0, 0, 128)", (0, 0, 0, 128)),
    ("rgba(0, 0, 0, 0.5)", (0, 0, 0, 128)),
    ("rgba(0, 0, 0, 50%)", (0, 0, 0, 128)),
    ("rgba(0, 0, 0, 1)", (0, 0, 0, 255)),
    ("rgba(0, 0, 0, 255)", (0, 0, 0, 255)),
    ("hsv(0, 255, 255)", (255, 0, 0, 255)),
    ("hsva(120, 255, 255, 0.5)", (0, 255, 0, 128)),
    ("hsl(0, 100%, 50%)", (255, 0, 0, 255)),
    ("hsla(240, 100%, 50%, 255)", (0, 0, 255, 255)),
    ("palette(highlight)", None),
    ("not-a-color", None),
    ("#12", None),
    ("rgb(1, 2)", None),
    ("", None),
])
def test_color_syntaxes(text, expected):
    assert parse_color_rgba(text) == expected


def test_linear_gradient_data():
    g = parse_linear_gradient("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fff, stop:0.5 rgba(0,0,0,128),"
                              " stop:1 #000)")
    assert g == (0, 0, 0, 1, [(0, (255, 255, 255, 255)), (0.5, (0, 0, 0, 128)), (1, (0, 0, 0, 255))])
    assert parse_linear_gradient("red") is None
    assert parse_linear_gradient("qlineargradient(x1:0)") is None


@needs_paint
def test_color_accessors_return_qcolor():
    s = decl("color: #0B2242; selection-background-color: rgba(1,2,3,0.5); background: palette(window)")
    c = s.color("color")
    assert (c.red(), c.green(), c.blue(), c.alpha()) == (11, 34, 66, 255)
    c = s.color("selection-background-color")
    assert (c.red(), c.green(), c.blue(), c.alpha()) == (1, 2, 3, 128)
    assert s.color("nothing") is None
    assert s.color("nothing", "dflt") == "dflt"
    assert s.color("background-color", "dflt") == "dflt"


@needs_paint
def test_brush_color_and_gradient():
    s = decl("background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fff, stop:1 #000)")
    b = s.brush("background-color")
    g = b.gradient()
    assert len(g.stops()) == 2
    assert decl("background: #123456").brush("background-color").color().red() == 0x12
    assert decl("color: red").brush("background-color") is None
    assert decl("color: red").brush("background-color", "d") == "d"


# ---------------------------------------------------------------------------------------------- shorthands

def test_margin_and_padding_expand():
    assert decl("margin: 1px").margins() == (1, 1, 1, 1)
    assert decl("margin: 1px 2px").margins() == (1, 2, 1, 2)
    assert decl("margin: 1px 2px 3px").margins() == (1, 2, 3, 2)
    assert decl("padding: 1px 2px 3px 4px").padding() == (1, 2, 3, 4)
    assert decl("padding: 5px 28px 5px 34px").padding() == (5, 28, 5, 34)
    assert decl("padding: 6px; padding-left: 0").padding() == (6, 6, 6, 0)
    assert decl("padding-left: 0; padding: 6px").padding() == (6, 6, 6, 6)
    assert decl("padding: 1px 2px 3px 4px 5px").is_empty()


def test_border_shorthand():
    s = decl("border: 1px solid #ccc")
    assert s.border_widths() == (1, 1, 1, 1)
    assert s.border_styles() == ("solid",) * 4
    assert s.raw("border-left-color") == "#ccc"
    for form in ("border: 0", "border: none", "border: 0 none", "border: none; border-width: 3px"):
        assert decl(form).border_widths() == (0, 0, 0, 0), form
    assert decl("border: 2px dashed red").border_styles() == ("dashed",) * 4
    assert decl("border: dotted 2px red").border_styles() == ("dotted",) * 4
    assert decl("border: 1px solid").border_widths() == (1, 1, 1, 1)
    assert decl("border: 3px bogus").is_empty()


def test_border_override_order():
    assert decl("border: 1px solid red; border-bottom: 0").border_widths() == (1, 1, 0, 1)
    assert decl("border-bottom: 0; border: 1px solid red").border_widths() == (1, 1, 1, 1)
    assert decl("border: 0; border-top: 2px solid red").border_widths() == (2, 0, 0, 0)
    assert decl("border: 1px solid red; border-top: 2px solid blue").raw("border-top-color") == "blue"
    assert decl("border: 1px solid red; border-color: blue").raw("border-left-color") == "blue"
    assert decl("border-color: blue; border: 1px solid red").raw("border-left-color") == "red"
    assert decl("border: 1px solid red; border-style: none").border_widths() == (0, 0, 0, 0)
    assert decl("border: 1px solid red; border-width: 2px 0").border_widths() == (2, 0, 2, 0)


def test_border_side_shorthands():
    s = decl("border-left: 3px dotted green")
    assert s.border_widths() == (0, 0, 0, 3)
    assert s.border_styles() == ("none", "none", "none", "dotted")
    assert decl("border-top: 2px solid #abc").raw("border-top-color") == "#abc"
    assert decl("border-right: 1px solid rgba(0, 0, 0, 40)").raw("border-right-color") == "rgba(0, 0, 0, 40)"


def test_border_width_style_color_lists():
    s = decl("border-style: solid dashed; border-width: 1px 2px 3px; border-color: red blue green yellow")
    assert s.border_styles() == ("solid", "dashed", "solid", "dashed")
    assert s.border_widths() == (1, 2, 3, 2)
    assert [s.raw(f"border-{n}-color") for n in ("top", "right", "bottom", "left")] == ["red", "blue", "green", "yellow"]
    assert decl("border-style: solid; border-width: thin").border_widths() == (1, 1, 1, 1)
    assert decl("border-width: wide").is_empty()


def test_border_color_without_color_uses_text_color():
    s = decl("color: #102030; border: 1px solid")
    assert s.border_rgba() == ((16, 32, 48, 255),) * 4
    assert decl("border: 1px solid").border_rgba() == (None,) * 4
    assert decl("color: red; border: 1px solid blue").border_rgba()[0] == (0, 0, 255, 255)
    assert decl("border: 1px solid transparent").border_rgba()[0][3] == 0


@needs_paint
def test_border_colors_are_qcolors():
    s = decl("border: 1px solid #0992AA; border-bottom: 1px solid transparent")
    top, _, bottom, _ = s.border_colors()
    assert (top.red(), top.alpha()) == (9, 255)
    assert bottom.alpha() == 0
    assert decl("border: 1px solid").border_colors() == (None,) * 4


def test_radii():
    assert decl("border-radius: 4px").radii() == (4, 4, 4, 4)
    assert decl("border-radius: 1px 2px").radii() == (1, 2, 1, 2)
    assert decl("border-radius: 1px 2px 3px").radii() == (1, 2, 3, 2)
    assert decl("border-radius: 1px 2px 3px 4px").radii() == (1, 2, 3, 4)
    assert decl("border-radius: 4px / 8px").radii() == (4, 4, 4, 4)
    assert decl("border-radius: 4px; border-top-left-radius: 0").radii() == (0, 4, 4, 4)
    assert decl("border-top-left-radius: 0; border-top-right-radius: 4px; border-radius: 0").radii() == (0, 0, 0, 0)
    assert decl("border-top-left-radius: 4px 6px").radii() == (4, 0, 0, 0)
    assert decl("color: red").radii() == (0, 0, 0, 0)
    tab = decl("border-top-left-radius: 4px; border-top-right-radius: 4px; border-bottom-left-radius: 0;"
               " border-bottom-right-radius: 0")
    assert tab.radii() == (4, 4, 0, 0)


def test_background_shorthand():
    assert decl("background: #fff").raw("background-color") == "#fff"
    assert decl("background: transparent").raw("background-color") == "transparent"
    assert decl("background: none").raw("background-color") == "transparent"
    assert decl("background: url(a.png) no-repeat center #123").raw("background-color") == "#123"
    assert decl("background: url(a.png)").raw("background-color") == "transparent"
    g = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fff, stop:1 #000)"
    assert decl(f"background: {g}").raw("background-color") == g
    assert decl("background-color: red; background: blue").raw("background-color") == "blue"
    assert decl("background: blue; background-color: red").raw("background-color") == "red"
    assert not decl("background: #fff").has("background")


def test_font_shorthand():
    s = decl('font: bold 12px "Segoe UI"')
    assert s.raw("font-weight") == "bold"
    assert s.raw("font-size") == "12px"
    assert s.raw("font-family") == '"Segoe UI"'
    s = decl("font: italic 600 10pt Consolas, monospace")
    assert (s.raw("font-style"), s.raw("font-weight"), s.raw("font-size")) == ("italic", "600", "10pt")
    assert s.raw("font-family") == "Consolas, monospace"
    assert decl("font: 12px/1.4 Arial").raw("font-size") == "12px"
    assert decl("font-weight: 600; font: 12px Arial").raw("font-weight") == "600"


def test_other_properties_pass_through_raw():
    s = decl("image: url(C:/x/y.png); subcontrol-position: right; qproperty-buttonSymbols: NoButtons;"
             " selection-background-color: #abc; outline: 0; text-align: left; spacing: 6px")
    assert s.raw("image") == "url(C:/x/y.png)"
    assert s.raw("subcontrol-position") == "right"
    assert s.raw("qproperty-buttonSymbols") == "NoButtons"
    assert s.raw("outline") == "0"
    assert s.names()[0] == "image"


# ------------------------------------------------------------------------------------------------ metrics

def test_insets_and_outer_size():
    s = decl("margin: 1px; border: 2px solid red; padding: 3px 4px")
    assert s.insets() == (6, 7, 6, 7)
    assert outer_size(10, 20, s) == (24, 32)
    assert outer_size(10, 20, decl("color: red")) == (10, 20)
    assert decl("border: 2px none; padding: 1px").insets() == (1, 1, 1, 1)


def test_style_object_accessors():
    e = decl("")
    assert e.is_empty() and e.names() == ()
    s = decl("color: red; margin: 1px")
    assert s.has("color") and not s.has("background-color")
    assert s.raw("color") == "red" and s.raw("nothing", "d") == "d"
    assert not s.is_empty() and "color" in s.names()


# --------------------------------------------------------------------------------------------- fonts

@needs_paint
def test_font_application():
    from PySide6._paint import QFont
    base = QFont("Arial")
    base.setPixelSize(12)
    s = decl('font-family: "Segoe UI", Arial; font-size: 14px; font-weight: 600; font-style: italic')
    assert s.changes_font()
    f = s.font(base)
    assert f.family() == "Segoe UI"
    assert f.pixelSize() == 14
    assert int(f.weight()) == 600
    assert f.italic()
    assert base.pixelSize() == 12 and base.family() == "Arial"
    assert int(decl("font-weight: bold").font(base).weight()) == 700
    assert int(decl("font-weight: normal").font(base).weight()) == 400
    assert int(decl("font-weight: 300").font(base).weight()) == 300
    assert decl("font-size: 10pt").font(base).pointSizeF() == 10
    assert decl("font-size: 1.5em").font(base).pixelSize() == 18
    assert not decl("font-style: normal").font(base).italic()
    assert not decl("color: red").changes_font()
    assert decl("text-decoration: underline").font(base).underline()
    assert decl("font: bold 11px Consolas").font(base).family() == "Consolas"


def test_changes_font_without_painting():
    assert decl("font-size: 11px").changes_font()
    assert decl("font: 11px Arial").changes_font()
    assert not decl("padding: 0").changes_font()


# --------------------------------------------------------------------------------------------- painting

class Recorder:
    """A painter that records its calls."""

    def __init__(self):
        self.ops = []

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def record(*args, **kwargs):
            self.ops.append((name, args))
        return record

    def names(self):
        return [op[0] for op in self.ops]


def _strips(recorder):
    return [(a[0].x(), a[0].y(), a[0].width(), a[0].height()) for n, a in recorder.ops if n == "fillRect"]


@needs_paint
def test_content_rect():
    from PySide6._geom import QRect, QRectF
    s = decl("margin: 1px; border: 2px solid red; padding: 3px 4px")
    r = content_rect(QRect(10, 20, 100, 50), s)
    assert (r.x(), r.y(), r.width(), r.height()) == (17, 26, 86, 38)
    assert isinstance(r, QRectF)
    r = content_rect(QRectF(0, 0, 4, 4), s)
    assert r.width() == 0 and r.height() == 0


@needs_paint
def test_draw_box_background_and_uniform_border():
    from PySide6._geom import QRectF
    p = Recorder()
    draw_box(p, QRectF(0, 0, 100, 30), decl("background: #fff; border: 1px solid #ccc"))
    names = p.names()
    assert names[0] == "save" and names[-1] == "restore"
    assert "setBrush" in names and names.count("drawRect") == 1
    assert "setRenderHint" not in names
    # Every side is a strip over the whole length, in the order bottom, right, left, top.
    assert _strips(p) == [(0, 29, 100, 1), (99, 0, 1, 30), (0, 0, 1, 30), (0, 0, 100, 1)]


@needs_paint
def test_draw_box_rounded_uses_antialiasing_and_rounded_rect():
    from PySide6._geom import QRectF
    p = Recorder()
    draw_box(p, QRectF(0, 0, 40, 20), decl("background: #fff; border: 1px solid #ccc; border-radius: 4px"))
    names = p.names()
    assert "setRenderHint" in names
    assert names[-1] == "restore"
    # The background ends in the middle of the border.
    (rect, rx, ry), = [a for n, a in p.ops if n == "drawRoundedRect"]
    assert (rect.x(), rect.y(), rect.width(), rect.height(), rx, ry) == (0.5, 0.5, 39, 19, 3.5, 3.5)
    # A side is a strip between its corners, and then one arc of 45 degrees at each end.
    assert _strips(p) == [(4, 19, 32, 1), (39, 4, 1, 12), (0, 4, 1, 12), (4, 0, 32, 1)]
    arcs = [a for n, a in p.ops if n == "strokePath"]
    assert len(arcs) == 4
    from PySide6._base import Qt
    for path, pen in arcs:
        assert pen.capStyle() == Qt.SquareCap and pen.widthF() == 1
        kinds = [path.elementAt(i).type for i in range(path.elementCount())]
        assert kinds.count(kinds[0]) == 2
    first = arcs[0][0].elementAt(0)
    assert (first.x, first.y) == (4, 19.5)


@needs_paint
def test_draw_box_drops_radii_that_do_not_fit():
    from PySide6._geom import QRectF
    p = Recorder()
    draw_box(p, QRectF(0, 0, 60, 24), decl("background: #fff; border: 1px solid #ccc; border-radius: 13px"))
    names = p.names()
    assert "drawRoundedRect" not in names and "strokePath" not in names and "setRenderHint" not in names
    assert _strips(p) == [(0, 23, 60, 1), (59, 0, 1, 24), (0, 0, 1, 24), (0, 0, 60, 1)]
    # Half of the height still fits. The left and the right side then have no straight part.
    p = Recorder()
    draw_box(p, QRectF(0, 0, 60, 24), decl("background: #fff; border: 1px solid #ccc; border-radius: 12px"))
    assert _strips(p) == [(12, 23, 36, 1), (12, 0, 36, 1)]
    assert p.names().count("strokePath") == 4


@needs_paint
def test_draw_box_without_a_border_fills_the_round_box_to_its_edge():
    from PySide6._geom import QRectF
    p = Recorder()
    draw_box(p, QRectF(0, 0, 60, 24), decl("background: #fff; border-radius: 6px"))
    (rect, rx, ry), = [a for n, a in p.ops if n == "drawRoundedRect"]
    assert (rect.x(), rect.y(), rect.width(), rect.height(), rx, ry) == (0, 0, 60, 24, 6, 6)
    assert "fillRect" not in p.names() and "strokePath" not in p.names()


@needs_paint
def test_draw_box_unequal_radii_use_a_path():
    from PySide6._geom import QRectF
    p = Recorder()
    draw_box(p, QRectF(0, 0, 40, 20), decl("background: #fff; border-top-left-radius: 4px"))
    assert "drawPath" in p.names()


@needs_paint
def test_draw_box_margins_shrink_the_box():
    from PySide6._geom import QRectF
    p = Recorder()
    draw_box(p, QRectF(0, 0, 100, 30), decl("background: #fff; margin: 2px 4px"))
    rect = [a for n, a in p.ops if n == "drawRect"][0][0]
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == (4, 2, 92, 26)


@needs_paint
def test_draw_box_mixed_sides_use_strips():
    from PySide6._geom import QRectF
    p = Recorder()
    draw_box(p, QRectF(0, 0, 100, 30), decl("border: 0; border-bottom: 1px solid #ccc"))
    assert p.names().count("fillRect") == 1
    strip = [a for n, a in p.ops if n == "fillRect"][0][0]
    assert (strip.x(), strip.y(), strip.width(), strip.height()) == (0, 29, 100, 1)
    # A wide side next to sides of another color ends in a slant at both of its ends.
    p = Recorder()
    draw_box(p, QRectF(0, 0, 100, 30), decl("border: 1px solid red; border-left: 3px solid blue"))
    assert _strips(p) == [(0, 29, 100, 1), (99, 0, 1, 30), (0, 0, 100, 1)]
    (points,), = [a for n, a in p.ops if n == "drawConvexPolygon"]
    assert [(pt.x(), pt.y()) for pt in points] == [(0, 0), (0, 30), (3, 29), (3, 1)]
    # Wide sides of one opaque color stay strips, and they lie over each other in the corners.
    p = Recorder()
    draw_box(p, QRectF(0, 0, 100, 30), decl("border: 2px solid red"))
    assert _strips(p) == [(0, 28, 100, 2), (98, 0, 2, 30), (0, 0, 2, 30), (0, 0, 100, 2)]


@needs_paint
def test_draw_box_dashed_uniform_border_sets_pen_style():
    from PySide6._geom import QRectF
    p = Recorder()
    draw_box(p, QRectF(0, 0, 20, 20), decl("border: 1px dashed red"))
    pen = [a for n, a in p.ops if n == "setPen"][0][0]
    from PySide6._base import Qt
    assert pen.style() == Qt.DashLine


@needs_paint
def test_draw_box_skips_nothing_to_draw():
    from PySide6._geom import QRectF
    for text in ("", "color: red", "background: transparent; border: 0", "border: 1px solid transparent",
                 "border: 1px none red", "padding: 4px"):
        p = Recorder()
        draw_box(p, QRectF(0, 0, 50, 20), decl(text))
        assert p.ops == [], text


@needs_paint
def test_draw_box_flags_and_degenerate_rect():
    from PySide6._geom import QRectF
    style = decl("background: #fff; border: 1px solid #ccc")
    p = Recorder()
    draw_box(p, QRectF(0, 0, 50, 20), style, border=False)
    assert p.names().count("drawRect") == 1
    p = Recorder()
    draw_box(p, QRectF(0, 0, 50, 20), style, background=False)
    assert "drawRect" not in p.names() and p.names().count("fillRect") == 4
    p = Recorder()
    draw_box(p, QRectF(0, 0, 0, 20), style)
    assert p.ops == []


@needs_paint
def test_draw_box_gradient_background():
    from PySide6._geom import QRectF
    p = Recorder()
    draw_box(p, QRectF(0, 0, 50, 20),
             decl("background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fff, stop:1 #000)"))
    assert "drawRect" in p.names()
