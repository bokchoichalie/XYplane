"""Conservative authorization for natural-language edits in the Assistant panel."""

import re
from unicodedata import normalize


UNSUPPORTED = "I can’t execute that request in Assistant. You can use the corresponding XYplane menu."
NAMED_COLUMNS = "Select the intended columns in the worksheet before asking for a plot or fit."

# Keep common domain names together so an unconnected analysis cannot become a different edit.
UNCONNECTED = {
    "Smoothing": r"스무딩|스무스|평활|이동\s*평균|잡음|노이즈|smo+th\w*|savitzky|moving\s+average",
    "Signal or statistical analysis": (r"\b(?:fft|fwhm|psd|anova|pca|weibull|basquin|taguchi|welch)\b|"
                                       r"반치폭|피크|적분|미분|분산\s*분석|표준\s*편차|필터|주파수|다구치|신뢰도"),
    "Fit options and engineering measurements": (r"절편|기울기|연신율|강성|크리프|"
                                                  r"감소율|선팽창|회귀\s*옵션|intercept|slope"),
    "Graph or worksheet editing": (r"로그|log\s+scale|눈금|범례|legend|주석|마스크|mask|오차\s*막대|"
                                   r"제목|환산|수식|가져오|import|그리드|grid|이름을\s*바꿔|복제|되돌|\b(?:undo|redo)\b"),
}

# Stress-strain analyses of the selected Y column or graph series. The modulus and the yield strength take an X
# range; without one the form opens for the user to set it.
MATERIALS = {
    "analysis.elastic_modulus": r"탄성\s*계수|탄성\s*율|영률|영\s*계수|elastic\s+modulus|young.?s?\s+modulus",
    "analysis.offset_yield": r"항복|내력|\boffset\b|\byield\b",
    "analysis.tensile_strength": r"인장\s*강도|최대\s*인장\s*응력|\btensile\s+strength\b|\buts\b",
    "analysis.toughness": r"인성|\btoughness\b",
}
RANGED = {"analysis.elastic_modulus", "analysis.offset_yield"}
SCATTER = r"산점도|\bscatter(?:\s+plot)?\b|점으로\s*(?:찍|그려)"
LINEAR_FIT = r"선형\s*(?:피팅|맞춤|회귀)|직선\s*(?:도\s*)?(?:하나\s*)?(?:맞|피팅)|\blinear\s+(?:fit|regression)\b"
AXIS = re.compile(r"(?P<both>두\s*축|양쪽\s*축|both(?:\s+axes|\s+ranges))|"
                  r"(?P<x>(?<![a-z])x\s*(?:축|axis)|엑스\s*축|가로(?:축|쪽|(?=는|를|만|\s)))|"
                  r"(?P<y>(?<![a-z])y\s*(?:축|axis)|와이\s*축|세로(?:축|쪽|(?=는|를|만|\s)))")
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?"
PAIR = re.compile(rf"(?<![\d.])({NUMBER})\s*(?:~|–|—|-|부터|에서|\bto\b)\s*({NUMBER})(?![\d.])")
AUTO = r"자동\s*(?:스케일|조정)|auto\s*scale|\brescale\b|데이터(?:가|에)?\s*(?:전부|모두)?\s*(?:보이|맞)"

ACTIONS = {
    "file.new_book": r"(?:빈|새)\s*(?:워크\s*북|북|데이터\s*표)|\b(?:new|blank|empty)\s+(?:workbook|book)\b",
    "file.new_graph": r"(?:빈|새)\s*그래프\s*(?:하나\s*)?(?:만들|추가)|\b(?:new|blank|empty)\s+graph\b",
    "file.new_folder": r"(?:빈|새)\s*폴더|\b(?:new|empty)\s+folder\b",
    "file.new_board": r"(?:빈|새)\s*보드|\b(?:new|blank|empty)\s+board\b",
    "file.new_note": r"(?:빈|새)\s*메모|\b(?:new|blank|empty)\s+note\b",
    "file.new": r"새\s*프로젝트\s*(?:만들|시작)|\bnew\s+project\b",
    "file.open": r"프로젝트(?:를)?\s*(?:열|불러)|\bopen\b.*\bproject\b|\.xyp\b.*(?:열|불러)",
    "file.save_as": r"프로젝트.*(?:다른|새)\s*이름.*저장|\bsave\s+project\s+as\b",
    "file.save": r"프로젝트.*저장|\bsave\s+(?:the\s+)?project\b",
    "file.exit": r"(?:xyplane|프로그램|앱)(?:을|를)?\s*(?:닫|종료)|\b(?:exit|quit|close)\s+xyplane\b",
    "file.export_csv": r"csv.*내보내|\bexport\b.*\bcsv\b",
    "file.export_excel": r"(?:excel|엑셀|xlsx).*내보내|\bexport\b.*\b(?:excel|xlsx)\b",
    "board.export_figure": r"보드(?:를)?\s*내보내|\bexport\s+(?:the\s+)?board\b",
    "graph.export": r"그래프(?:를)?\s*내보내|\bexport\s+(?:the\s+)?graph\b",
    "tree.delete": (r"(?:지금\s*)?선택(?:된|한)?\s*(?:항목|그래프|폴더|워크북).*?(?:삭제|없애|지워)|"
                    r"\bdelete\b.*\bselected\b"),
    "board.paste_format": r"(?:복사한\s*)?서식.*붙여|\bpaste\b.*\bformat\b",
}


def _text(value):
    return normalize("NFKC", value).casefold()


def _mentions(question, name):
    suffix = r"(?:에서|으로|하고|에게|까지|처럼|의|이|가|을|를|은|는|과|와|랑|도|만|로)?"
    return bool(name and re.search(rf"(?<!\w){re.escape(_text(name))}{suffix}(?!\w)", question))


def named_columns(question, project):
    """Return whether columns were named and the qualified choices when a name is ambiguous."""
    books = project["books"]
    explicit_books = [b for b in books if _mentions(question, b["name"])]
    current = re.search(r"(?:현재|지금|이)\s*시트|\b(?:current|this)\s+(?:sheet|worksheet)\b", question)
    scopes = [(b["name"], s) for b in (explicit_books or books) for s in b["sheets"]]
    if current and not explicit_books:
        scopes = [(b, s) for b, s in scopes if b == project.get("active_book") and s["name"] == project["sheet"]]
    explicit_sheets = [(b, s) for b, s in scopes if _mentions(question, s["name"])]
    found = {}
    for book, sheet in (explicit_sheets or scopes):
        for index, col in enumerate(sheet["columns"], 1):
            name = col["name"]
            if _mentions(question, name):
                found.setdefault(_text(name), []).append((book, sheet["name"], name, index))
    if len(found) > 1:
        by_sheet = {}
        for items in found.values():
            for book, sheet, name, _ in items:
                by_sheet.setdefault((book, sheet), []).append(name)
        together = [(scope, names) for scope, names in by_sheet.items()
                    if len(names) == len(found) and len({_text(name) for name in names}) == len(found)]
        if len(together) > 1:
            return True, [f"{book} / {sheet} ({', '.join(names)})" for (book, sheet), names in together]
    ambiguous = next((items for items in found.values() if len(items) > 1), [])
    return bool(found), [f"{book} / {sheet} / {name} (column {index})" for book, sheet, name, index in ambiguous]


def axis_calls(question):
    matches = list(AXIS.finditer(question))
    if not matches:
        return [{"command": "graph.rescale"}] if re.search(AUTO, question) and not PAIR.search(question) else []
    calls = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(question)
        phrase = question[match.end():end]
        limits = list(PAIR.finditer(phrase))
        axis = match.lastgroup
        if len(limits) == 1:
            low, high = map(float, limits[0].groups())
            if not low < high:
                return []
            calls.extend({"command": "graph.set_range", "axis": target, "minimum": low, "maximum": high}
                         for target in ("x", "y") if axis in (target, "both"))
        elif not limits and re.search(AUTO, phrase):
            calls.append({"command": "graph.rescale" if axis == "both" else f"graph.rescale_{axis}"})
        else:
            return []
    return calls


def route_request(question, project):
    """Return the permitted calls, a local reply, and any column clarification choices."""
    question = _text(question)
    if re.search(r"하지\s*마|하지\s*말|말고|\b(?:do not|don.t|what is|how do|explain)\b|(?:뭐야|정의|뜻)\s*[?。.]?$", question):
        return [], UNSUPPORTED, []
    scatter, fit = re.search(SCATTER, question), re.search(LINEAR_FIT, question)
    material = [command for command, pattern in MATERIALS.items() if re.search(pattern, question)]
    column_request = (scatter or fit or material or
                      re.search(r"\bcolumns?\b|열(?:을|을\s|로|에서| 이름)|시간\s*따라", question))
    if column_request:
        named, choices = named_columns(question, project)
        if choices:
            numbered = "\n".join(f"{i}. {choice}" for i, choice in enumerate(choices, 1))
            return [], f"Which column or worksheet did you mean? Reply with the option number.\n{numbered}", choices
        if named and (scatter or fit or material):
            return [], NAMED_COLUMNS, []
        if (scatter or fit or material) and re.search(r"열(?:을|로|에서| 이름)|\bcolumns?\b", question) and not re.search(
                r"선택(?:한|된)?\s*열|고른\s*열|\bselected\s+columns?\b", question):
            return [], NAMED_COLUMNS, []
    for label, terms in UNCONNECTED.items():
        if re.search(terms, question):
            return [], f"{label} is not available in Assistant for this request.", []
    if re.search(r"(?:\d+\s*(?:dpi|mm)|png|pdf|svg|패널\s*문자)", question) and re.search(r"내보내|\bexport\b", question):
        return [], "Assistant cannot set export options for this request.", []
    graphs = [name for name in project["graphs"] if _mentions(question, name)]
    if graphs and graphs != [project.get("graph")]:
        return [], "Open or select the intended graph before sending this request.", []
    actions = [command for command, pattern in ACTIONS.items() if re.search(pattern, question)]
    if "file.save_as" in actions and "file.save" in actions:
        actions.remove("file.save")
    axes = re.search(r"범위|range|스케일", question) or PAIR.search(question) or re.search(AUTO, question)
    if material:
        if len(material) > 1 or actions or scatter or fit or AXIS.search(question) or re.search(AUTO, question):
            return [], "Send these actions as separate requests.", []
        command = material[0]
        limits = list(PAIR.finditer(question))
        if not limits:
            return [{"command": command}], "", []
        if command not in RANGED or len(limits) > 1:
            return [], "Give one X range, and only for the elastic modulus or the yield strength.", []
        low, high = map(float, limits[0].groups())
        if not low < high:
            return [], "The start of the X range must be below its end.", []
        return [{"command": command, "minimum": low, "maximum": high}], "", []
    if actions and (scatter or fit or axes):
        return [], "Send these actions as separate requests.", []
    if scatter or fit:
        command = "plot.scatter_with_linear_fit" if scatter and fit else "plot.scatter" if scatter else "analysis.apply_linear_fit"
        return [{"command": command}], "", []
    if axes:
        calls = axis_calls(question)
        message = "Which axis and numeric limits should I use? You can also specify an axis to autoscale."
        return calls, "" if calls else message, []
    if len(actions) == 1:
        return [{"command": actions[0]}], "", []
    return [], UNSUPPORTED, []


def choice_index(question):
    question = _text(question).strip()
    match = re.fullmatch(r"(?:option\s+)?(\d+)(?:\s*(?:번|번째))?(?:\s*(?:으로|로))?[.!]?", question)
    if match:
        return int(match[1]) - 1
    match = re.match(r"(?:아까\s*)?(?:그\s*)?(첫|두|세|네)\s*번째", question)
    return ("첫", "두", "세", "네").index(match[1]) if match else None


def proposals_match(expected, calls):
    return len(expected) == len(calls) and all(expected.count(call) == calls.count(call) for call in expected)
