import csv
import math
import sys
from pathlib import Path

from plot_icons import ell, marks, poly, svg_body

AXES = ("frame", "M4 3v17h17")


def plus(cx, cy, r=3.0):
    return ("accent", f"M{cx - r} {cy}h{2 * r}M{cx} {cy - r}v{2 * r}")


def mag(cx=10.5, cy=10.5, r=6.5):
    return [("ink", ell(cx, cy, r, r)), ("ink", f"M{cx + r * 0.72:.2f} {cy + r * 0.72:.2f}L21 21")]


def gear(cx=12, cy=12):
    pts = []
    for k in range(8):
        a = math.radians(45 * k)
        for r, da in ((7, -15), (9, -8), (9, 8), (7, 15)):
            t = a + math.radians(da)
            pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
    return [("ink", "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "z"), ("ink", ell(cx, cy, 3, 3))]


def humps(x):
    return 19 - 9 * math.exp(-((x - 8) / 2.6) ** 2) - 11 * math.exp(-((x - 16.5) / 2.6) ** 2)


def differentiate():
    curve = poly([(3 + t * 0.3, humps(3 + t * 0.3)) for t in range(61)])
    x0, h = 13.6, 0.01
    y0, slope = humps(x0), (humps(x0 + h) - humps(x0 - h)) / (2 * h)
    dx = 3.2
    tangent = poly([(x0 - dx, y0 - slope * dx), (x0 + dx, y0 + slope * dx)])
    return [("data", curve), ("accent", tangent)] + marks("accent", [(x0, y0)], 1.4)


def integrate():
    f = lambda x: 18 - 10 * math.exp(-((x - 12) / 4.5) ** 2)
    a, b = 7.0, 17.0
    area = [(a, 20)] + [(a + (b - a) * t / 20, f(a + (b - a) * t / 20)) for t in range(21)] + [(b, 20)]
    return [("fill:data", poly(area, True)), ("frame", f"M{a} 20V{f(a):.1f}M{b} 20V{f(b):.1f}"),
            ("ink", "M3 20h18"), ("data", poly([(3 + t * 0.3, f(3 + t * 0.3)) for t in range(61)]))]


CORNERS ="M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5"
WINDOW = ("ink", "M3 4h18v16H3z")
ARROW_OUT = ("accent", "M16 3h5v5M21 3l-7 7")
COLUMN = [("ink", "M4 3h7v18H4z"), ("frame", "M4 7h7")]
BAR = lambda role: (f"solid:{role}", "M4 19h16v2.5H4z")

# (category, id, Korean name, parts)
ICONS = [
    ("Project Tree", "Project", "프로젝트", [("ink", "M3 8h18v12H3zM9 8V5h6v3"), ("frame", "M3 13.5h18"),
                                         ("accent", "M10.5 13.5v2h3v-2")]),
    ("Project Tree", "Folder", "폴더", [("ink", "M3 19V5h6.5l2 2.5H21V19z")]),
    ("Project Tree", "Folder Open", "열린 폴더", [("ink", "M3 19V5h6.5l2 2.5H19v3M3 19l2.6-8.5H21.5L18.9 19z")]),
    ("Project Tree", "New Folder", "새 폴더", [("ink", "M13 19H3V5h6.5l2 2.5H21V13"), plus(18, 18)]),
    ("Project Tree", "New Graph", "새 그래프", [("frame", "M4 3v17h9"), ("data", "M5.5 18L8.5 9.5C9.5 8 12 7 15 6.8C17 6.7 18.2 8 19.5 11"), plus(18, 18)]),
    ("Project Tree", "New Note", "새 메모", [("ink", "M13 21H6V3h9l4 4v6M15 3v4h4"), ("frame", "M9 11h7M9 14h5M9 17h2"), plus(18, 18)]),
    ("Project Tree", "Book", "Book", [("ink", "M4 4h16v16H4zM4 9h16"), ("frame", "M10 9v11M15 9v11M4 14.5h16")]),
    ("Project Tree", "Graph", "그래프", [AXES, ("data", "M5.5 18L8.5 9.5C9.5 8 12 7 15 6.8C17 6.7 18.2 8 19.5 11")]),
    ("Project Tree", "Result Graph", "결과 그래프", [AXES, ("result", "M5.5 18L8.5 9.5C9.5 8 12 7 15 6.8C17 6.7 18.2 8 19.5 11")]),
    ("Project Tree", "Board", "보드",[WINDOW, ("data", "M6 7h5v4H6zM6 13h5v4H6z"), ("accent", "M13 7h5v10h-5z")]),
    ("Project Tree", "Result", "분석 결과", [("ink", "M4 4h16v16H4z"), ("frame", "M4 9h16M9.5 9v11"),
                                         ("accent", "M12 17.5l2.5-3.5 2 1.5 2.5-4")]),
    ("Project Tree", "Note", "메모",[("ink", "M6 3h9l4 4v14H6zM15 3v4h4"), ("frame", "M9 11h7M9 14h7M9 17h4")]),

    ("File", "New Project", "새 프로젝트", [("ink", "M12 19H3V5h6.5l2 2.5H21v4.5"), plus(18, 17)]),
    ("File", "Open", "열기", [("ink", "M3 19V5h6.5l2 2.5H18V10"), ("ink", "M3 19l3-8.5h15L18 19z")]),
    ("File", "Save", "저장", [("ink", "M4 4h13l3 3v13H4zM8 4v5h7V4"), ("data", "M8 20v-6h8v6")]),
    ("File", "Save As", "다른 이름으로 저장", [("ink", "M11 20H4V4h12l3 3v4M8 4v5h6V4"), ("accent", "M13.5 21v-2.5l6-6 2.5 2.5-6 6z")]),
    ("File", "Import", "가져오기", [("ink", "M4 14v6h16v-6"), ("accent", "M12 3v11M8 10l4 4 4-4")]),
    ("File", "Export Image", "그림으로 내보내기", [("ink", "M13 4H4v16h16v-8"), ("data", "M4 18l5-5 4 4 2.5-2.5L20 19"), ARROW_OUT]),
    ("File", "Export Data", "데이터 내보내기", [("ink", "M13 4H4v16h16v-8"), ("frame", "M4 9h9M4 14.5h16M9.5 9v11"), ARROW_OUT]),

    ("Edit", "Undo", "실행 취소", [("ink", "M9 5L4 10l5 5M4 10h9.5a5.5 5.5 0 0 1 0 11H10")]),
    ("Edit", "Redo", "다시 실행", [("ink", "M15 5l5 5-5 5M20 10h-9.5a5.5 5.5 0 0 0 0 11H14")]),
    ("Edit", "Cut", "잘라내기", [("ink", "M8.8 15.8L18 3M15.2 15.8L6 3"), ("accent", ell(7, 18, 2.6, 2.6) + ell(17, 18, 2.6, 2.6))]),
    ("Edit", "Copy", "복사", [("frame", "M5 16V4h10"), ("ink", "M9 8h10v13H9z")]),
    ("Edit", "Paste", "붙여넣기", [("ink", "M8 5H5v16h14V5h-3M9 3h6v4H9z"), ("data", "M9 12h6M9 16h4")]),
    ("Edit", "Delete", "삭제", [("ink", "M4 6h16M9 6V4h6v2M6 6l1 15h10l1-15"), ("frame", "M10 10v7M14 10v7")]),
    ("Edit", "Duplicate", "복제", [("frame", "M5 16V4h10"), ("ink", "M9 8h10v13H9z"), plus(14, 14.5, 2.6)]),
    ("Edit", "Rename", "이름 바꾸기", [("ink", "M13 8H3v8h10M17 8h4v8h-4"), ("data", "M6 12h4"), ("accent", "M15 5v14M13 5h4M13 19h4")]),
    ("Edit", "Command Search", "명령 검색", mag() + [("accent", "M8 8l2.5 2.5L8 13")]),

    ("Data", "New Book", "새 Book", [("ink", "M13 20H4V4h16v9M4 9h16"), ("frame", "M10 9v11M4 14.5h9"), plus(18, 18)]),
    ("Data", "Add Sheet", "시트 추가", [("ink", "M4 4h16v10H4zM4 14v5h6l.8-5"), ("frame", "M4 8h16M10 4v10"), plus(17.5, 18)]),
    ("Data", "Add Column", "열 추가", COLUMN + [plus(17.5, 14)]),
    ("Data", "Insert Rows", "행 삽입", [("ink", "M4 3h16v9H4z"), ("frame", "M4 7.5h16M10 3v9M15 3v9"), plus(12, 18)]),
    # Role icons use the role letter: it is what the sheet header shows.
    ("Data", "Set as X", "X로 지정", COLUMN + [("data", "M14 9l6 9M20 9l-6 9")]),
    ("Data", "Set as Y", "Y로 지정", COLUMN + [("accent", "M14 9l3 4.5 3-4.5M17 13.5V18")]),
    ("Data", "Set as Z", "Z로 지정", COLUMN + [("ink", "M14 9h6l-6 9h6")]),
    ("Data", "Set as Y Error", "Y 오차로 지정", COLUMN + [("accent", "M17.5 8v12M15.5 8h4M15.5 20h4")]
     + marks("accent", [(17.5, 14)], 1.6)),
    ("Data", "Set as Label", "레이블로 지정", COLUMN + [("data", "M13.5 10h4.5l3 4-3 4h-4.5z")] + marks("data", [(16, 14)], 1)),
    ("Data", "Set Column Values", "열 값 계산 F(x)", [("ink", "M3 3h6v18H3z"), ("frame", "M3 7h6"),
                                                   ("accent", "M20.5 5.5c-1.5-1-3.2-.3-3.6 1.6L14.5 18.5c-.4 1.9-2.1 2.6-3.6 1.6M13 10.5h6")]),
    ("Data", "Recalculate", "다시 계산", [("ink", "M4.5 11A7.5 7.5 0 0 1 18 7M19.5 13A7.5 7.5 0 0 1 6 17"),
                                        ("accent", "M18.5 3v4.5H14M5.5 21v-4.5H10")]),
    ("Data", "Convert Unit", "단위 바꾸기", [("ink", "M3 5h18v6H3z"), ("frame", "M7 5v3M11 5v2M15 5v3M19 5v2"),
                                          ("accent", "M6 17h12M8.5 14.5L6 17l2.5 2.5M15.5 14.5L18 17l-2.5 2.5")]),

    # The app mark alone: flat face colors, because gradients blur at 24 px.
    ("Plot", "Plot", "그래프 그리기", [
        ("solid:#16D0CE", "M22.5 2.8L1.5 11.8L7.9 14.8z"),
        ("solid:#0A859D", "M22.5 2.8L7.9 14.8L8.9 21.2L11.4 16.6z"),
        ("solid:#C94B12", "M8.9 21.2L11.4 16.6L13.3 17.7z"),
        ("solid:#FF8325", "M22.5 2.8L11.4 16.6L17.7 20.3z")]),
    ("Plot", "Add Data", "그래프에 데이터 추가", [AXES, ("data", "M6 17c3-1 5-7 8-9"), plus(18, 13)]),
    ("Plot", "Line", "선", [AXES, ("data", "M6 17.5C11 17.5 12 6 19 6")]),
    ("Plot", "Scatter", "점", [AXES] + marks("data", [(7.5, 16), (11, 12.5), (14.5, 13.5), (18.5, 7)], 1.6)),
    ("Plot", "Line + Symbol", "선 + 점", [AXES, ("data", "M7 16L11 11L15 13L19 6")]
     + marks("accent", [(7, 16), (11, 11), (15, 13), (19, 6)], 1.7, True)),
    ("Plot", "Column", "세로 막대", [AXES, ("data", "M7 20v-7h3v7M12 20V7h3v13M17 20v-10h3v10")]),
    ("Plot", "Bar", "가로 막대", [AXES, ("data", "M4 5h13v3H4M4 10h8v3H4M4 15h11v3H4")]),

    ("Graph Tools", "Pointer", "선택", [("ink", "M6 3v15l4-3.5 2.8 6 2.2-1-2.8-6H18z")]),
    ("Graph Tools", "Zoom", "확대", mag() + [("accent", "M8 10.5h5M10.5 8v5")]),
    ("Graph Tools", "Rotate 3D", "3D 돌리기", [("ink", "M11.5 3l5.5 3.2v6.4l-5.5 3.2L6 12.6V6.2z"),
                                           ("frame", "M6 6.2l5.5 3.2L17 6.2M11.5 9.4v6.4"),
                                           ("accent", "M5 19.2c3.8 2.4 10.2 2.4 14 0M16.06 18.82L19 19.2l-.89 2.83")]),
    # Tick gaps grow away from the origin, so the axes read as stretched while the cross moves the data.
    ("Graph Tools", "Pan and Scale", "이동과 축 배율",
     [("frame", "M4 3v17h17"), ("frame", "M7 20v-1.5M10.5 20v-1.5M15 20v-1.5M20.5 20v-1.5M4 16.5h1.5M4 13h1.5M4 8.5h1.5M4 3h1.5", 'stroke-width="1"'),
      ("ink", "M12.5 6.5v10M7.5 11.5h10"),
      ("accent", "M10.5 7.5l2-2 2 2M10.5 15.5l2 2 2-2M8.5 9.5l-2 2 2 2M16.5 9.5l2 2-2 2")]),
    ("Graph Tools", "Rescale", "축 범위 맞춤", [("ink", CORNERS), ("data", "M7 16.5c3 0 4-9 10-9")]),
    ("Graph Tools", "Rescale X", "X축 범위 맞춤", [("ink", "M3 6v12M21 6v12"), ("accent", "M6 12h12M8.5 9.5L6 12l2.5 2.5M15.5 9.5L18 12l-2.5 2.5")]),
    ("Graph Tools", "Rescale Y", "Y축 범위 맞춤", [("ink", "M6 3h12M6 21h12"), ("accent", "M12 6v12M9.5 8.5L12 6l2.5 2.5M9.5 15.5L12 18l2.5-2.5")]),
    ("Graph Tools", "Data Reader", "값 읽기", [("frame", "M12 3v5M12 16v5M3 12h5M16 12h5"), ("ink", ell(12, 12, 4.5, 4.5))]
     + marks("accent", [(12, 12)], 1.4)),
    ("Graph Tools", "Select Range", "구간 선택", [("data", "M3 17l4-3 4 2 4-6 6-4"), ("accent", "M9 5h7v15H9z", 'stroke-dasharray="2 1.5"')]),
    ("Graph Tools", "Mask Points", "점 제외", marks("data", [(5, 18), (8.5, 14), (19.5, 6)], 1.5)
     + [("accent", ell(14, 10.5, 3, 3) + "M11.9 12.6l4.2-4.2")]),
    ("Graph Tools", "Unmask Points", "점 다시 포함", marks("data", [(5, 18), (8.5, 14), (14, 10.5), (19.5, 6)], 1.5)
     + [("accent", ell(14, 10.5, 3.6, 3.6), 'stroke-dasharray="1.6 1.4"')]),
    ("Graph Tools", "Text", "글자", [("ink", "M5 7.5V4.5h14v3M12 4.5v15M9.5 19.5h5")]),
    ("Graph Tools", "Line Tool", "선 그리기", [("ink", "M6 18L18 6")] + marks("accent", [(5, 19), (19, 5)], 1.6)),
    ("Graph Tools", "Arrow", "화살표", [("ink", "M5 19L19 5M11 5h8v8")]),
    ("Graph Tools", "Rectangle", "사각형", [("ink", "M4 6h16v12H4z")]),
    ("Graph Tools", "Ellipse", "타원", [("ink", ell(12, 12, 8.5, 6.5))]),
    ("Graph Tools", "Legend", "범례", [("ink", "M3 5h18v14H3z"), ("data", "M6 9.5h4"), ("accent", "M6 14.5h4"), ("frame", "M12.5 9.5h5.5M12.5 14.5h5.5")]),
    ("Graph Tools", "Add Right Y Axis", "오른쪽 Y축 추가", [("frame", "M4 3v17h16"), ("data", "M6 16c3-6 6-9 12-10"),
                                                        ("accent", "M20 3v17M20 8h-2M20 13h-2")]),
    ("Graph Tools", "Inset", "작은 그래프 넣기", [("frame", "M3 3v18h18"), ("ink", "M11 4h9v7h-9z"), ("data", "M12.5 9.5c2 0 3-3.5 6-3.5"),
                                               ("data", "M5 19c3-.5 5-2 7-4.5")]),

    ("Analyze", "Linear Fit", "직선 맞춤", [("accent", "M3 19.5L21 5")]
     + marks("data", [(6, 15.5), (10, 15), (14, 9), (18, 8.8)], 1.6)),
    ("Analyze", "Nonlinear Fit", "곡선 맞춤", [("accent", "M3 18.5C9 18.5 10 7 21 5.5")]
     + marks("data", [(6, 16), (10, 15.5), (13.5, 8.5), (18.5, 7.5)], 1.6)),
    ("Analyze", "Statistics", "기술 통계", [("data", "M4 20v-4h3v4M7 20v-9h3v9M10 20V6h3v14M13 20v-8h3v8M16 20v-3h3v3"),
                                         ("accent", "M11.5 3v2", 'stroke-dasharray="2 1.5"'), ("frame", "M3 20h18")]),
    ("Analyze", "Hypothesis Test", "가설 검정", [("frame", "M3 19h18"), ("data", "M3 19c3 0 4-12 6.5-12S13 19 16 19"),
                                              ("accent", "M8 19c3 0 4-12 6.5-12S18 19 21 19")]),
    ("Analyze", "Smooth", "평활", [("frame", "M3 15l2-3 1.5 4 2-6 2 5 2-4 2 3 2-5 2 4 2.5-2"), ("accent", "M3 13.5c5-1 11-3 18-3.5")]),
    ("Analyze", "FFT", "FFT", [("frame", "M3 20h18"), ("data", "M5 20v-3M8 20V6M11 20v-6M14 20v-2M17 20V10M20 20v-2")]),
    ("Analyze", "Integrate", "적분", integrate()),
    ("Analyze", "Differentiate", "미분", differentiate()),
    ("Analyze", "Find Peaks", "피크 찾기", [("data", "M3 19c3 0 3-9 5.5-9S11 17 13 17s3-10 5-10 3 12 3 12"),
                                         ("accent", "M7 5.5l1.5 2 1.5-2M16.5 2.5l1.5 2 1.5-2")]),
    ("Analyze", "Baseline", "기준선", [("data", "M3 17c3-1 4-9 6-9s2 7 4 6 3-4 5-4 2 3 3 2"), ("accent", "M3 18.5L21 13.5", 'stroke-dasharray="2 1.5"')]),

    ("Format", "Bold", "굵게", [("ink", "M7.5 4.5h5a3.75 3.75 0 0 1 0 7.5h-5zM7.5 12h6a4 4 0 0 1 0 8h-6z", 'stroke-width="2.4"')]),
    ("Format", "Italic", "기울임", [("ink", "M10 4h8M6 20h8M14 4l-4 16")]),
    ("Format", "Subscript", "아래 첨자", [("ink", "M3 5h10v10H3z"), ("accent", "M16 15h5v5h-5z")]),
    ("Format", "Superscript", "위 첨자", [("ink", "M3 9h10v10H3z"), ("accent", "M16 4h5v5h-5z")]),
    ("Format", "Greek Symbol", "그리스 문자", [("ink", "M18.5 8c-1.5 4.5-3.5 9-7.5 9C8 17 6 15 6 12.5S7.8 8 10.5 8c3 0 4 4.5 5.5 7.5.7 1.4 1.8 1.8 3 1.5")]),
    ("Format", "Text Color", "글자 색", [("ink", "M6.5 16L12 4l5.5 12M8.7 11.5h6.6"), BAR("#FF6D1A")]),
    ("Format", "Line Color", "선 색", [("ink", "M6 16v-3l8.5-8.5 3 3L9 16z"), BAR("#0992AA")]),
    ("Format", "Fill Color", "채우기 색", [("ink", "M4.5 9.5l6-6 7 7-6 6z"), ("data", "M19.5 12c0 0 1.5 2 1.5 3a1.5 1.5 0 0 1-3 0c0-1 1.5-3 1.5-3z"), BAR("#0B2242")]),
    ("Format", "Eyedropper", "스포이트", [("ink", "M14 7l3.2-3.2a2.1 2.1 0 0 1 3 3L17 10M12 5l7 7"),
                                       ("ink", "M13.5 6.5L5 15v4h4l8.5-8.5"), ("accent", "M5 19l-2 2")]),
    # Butt caps so the three widths end at the same x with square corners.
    ("Format", "Line Width", "선 굵기", [("ink", "M4 6h16", 'stroke-width="1" stroke-linecap="butt"'),
                                       ("ink", "M4 11.5h16", 'stroke-width="2" stroke-linecap="butt"'),
                                       ("ink", "M4 17.5h16", 'stroke-width="3.5" stroke-linecap="butt"')]),
    # Dash patterns that start and end exactly at x 4 and x 20.
    ("Format", "Line Style", "선 모양", [("ink", "M4 6h16"), ("ink", "M4 12h16", 'stroke-dasharray="4 2"'),
                                       ("ink", "M4 18h16", 'stroke-dasharray="0 4"')]),

    ("Layout & View", "Split Right", "오른쪽으로 나누기", [WINDOW, ("accent", "M12 4v16")]),
    ("Layout & View", "Split Down", "아래로 나누기", [WINDOW, ("accent", "M3 12h18")]),
    ("Layout & View", "Detach Tab", "탭 떼어 내기", [("ink", "M3 9h18v11H3zM3 9V5.5h7l1 3.5"), ("accent", "M16 2.5h5.5V8M21.5 2.5L16 8")]),
    ("Layout & View", "New Board", "새 보드", [("ink", "M13 20H3V4h18v9"), ("data", "M6 7h5v4H6zM6 13.5h4v3.5H6zM13.5 7h4.5v3h-4.5z"), plus(18, 18)]),
    ("Layout & View", "Fit to Window", "화면에 맞추기", [("ink", CORNERS), ("data", "M8 8h8v8H8z")]),
    ("Layout & View", "Figure", "Figure", [WINDOW, ("frame", "M12 4v16"), ("data", "M5 16c2.5 0 3-7 5.5-7"), ("accent", "M14 17v-4h2v4M17.5 17v-8h2v8")]),
    ("Layout & View", "Align Left", "왼쪽 맞춤", [("ink", "M4 3v18"), ("data", "M7 6h11v4H7zM7 14h7v4H7z")]),
    ("Layout & View", "Align Right", "오른쪽 맞춤", [("ink", "M20 3v18"), ("data", "M6 6h11v4H6zM10 14h7v4h-7z")]),
    ("Layout & View", "Align Top", "위 맞춤", [("ink", "M3 4h18"), ("data", "M6 7h4v11H6zM14 7h4v7h-4z")]),
    ("Layout & View", "Align Bottom", "아래 맞춤", [("ink", "M3 20h18"), ("data", "M6 6h4v11H6zM14 10h4v7h-4z")]),
    ("Layout & View", "Distribute Horizontally", "가로 간격 같게", [("frame", "M3 3v18M21 3v18"), ("data", "M6 8h3v8H6zM10.5 6h3v12h-3zM15 9h3v6h-3z")]),
    ("Layout & View", "Distribute Vertically", "세로 간격 같게", [("frame", "M3 3h18M3 21h18"), ("data", "M8 6h8v3H8zM6 10.5h12v3H6zM9 15h6v3H9z")]),
    ("Layout & View", "Bring to Front", "맨 앞으로", [("frame", "M10 10h10v10H10z"), ("solid:#FFFFFF", "M4 4h10v10H4z"), ("accent", "M4 4h10v10H4z")]),
    ("Layout & View", "Send to Back", "맨 뒤로", [("accent", "M10 10h10v10H10z"), ("solid:#FFFFFF", "M4 4h10v10H4z"), ("ink", "M4 4h10v10H4z")]),
    ("Layout & View", "Show Project Tree", "프로젝트 트리 보기", [WINDOW, ("ink", "M9 4v16"), ("data", "M5 8h2M5 11h2M5 14h2")]),
    ("Layout & View", "Show Properties", "Properties 보기", [WINDOW, ("ink", "M15 4v16"), ("data", "M17 8h2M17 11h2M17 14h2")]),

    ("App", "Settings", "설정", gear()),
    ("App", "Help", "도움말", [("ink", ell(12, 12, 9, 9)), ("accent", "M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6")]
     + marks("accent", [(12, 17)], 0.9)),
]


def file_name(name):
    return name.replace(" ", "_").replace("+", "and").replace("&", "and") + ".svg"


def svg(parts, size=24):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" '
            f'stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round">{svg_body(parts)}</svg>')


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "icons" / "ui24"
    out.mkdir(parents=True, exist_ok=True)
    ids = [i for _, i, _, _ in ICONS]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate icon id")
    with open(out / "index.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["category", "id", "ko", "file"])
        for cat, name, ko, parts in ICONS:
            (out / file_name(name)).write_text(svg(parts), encoding="utf-8")
            w.writerow([cat, name, ko, file_name(name)])
    print(len(ICONS), "icons ->", out)


if __name__ == "__main__":
    main()
