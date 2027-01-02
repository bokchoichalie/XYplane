"""Korean text of the homepage: the English text of docs/index.html, then its Korean. Used by build_site.py.

Names of menus and buttons stay English, because the program shows them in English.
"""

TEXT = {
    # Head
    "Free, open-source scientific graphs and data analysis. Try it in your browser with nothing to install.":
        "논문 그래프와 데이터 분석을 브라우저에서. 설치도 가입도 필요 없는 무료 프로그램입니다.",
    "XYplane makes publication-ready scientific graphs and analyzes data. Free and open source. It runs in the browser and on Windows.":
        "논문 그래프를 그리고 데이터를 분석하는 무료 오픈 소스 프로그램입니다. 브라우저에서 바로 열리고, Windows에 설치해서 쓸 수도 있습니다.",

    # Top bar
    "XYplane, to the top":
        "XYplane, 맨 위로",
    "Sections":
        "페이지 구역",
    "Graphs":
        "그래프",
    "Analysis":
        "분석",
    "Download":
        "내려받기",
    "Feedback":
        "의견 보내기",
    "Language":
        "언어",
    '<span lang="en" aria-current="true">English</span><a lang="ko" hreflang="ko" href="ko/">한국어</a>':
        '<a lang="en" hreflang="en" href="../">English</a><span lang="ko" aria-current="true">한국어</span>',

    # Hero
    "Graphs and data analysis for your paper. Free, in your browser.":
        "논문 그래프부터 데이터 분석까지, 브라우저 하나로.",
    "Open a CSV or Excel file, make the graph, and run curve fits and statistics without code. Export the figure at its exact printed size.":
        "엑셀이나 CSV 파일을 열어 그래프를 그리고, 피팅과 통계까지 이어서 하세요.",
    "Try it in the browser":
        "브라우저에서 바로 열기",
    "Download for Windows":
        "Windows용 내려받기",
    "Free · Nothing to install · No account":
        "무료 · 설치 없음 · 회원가입 없음",
    "Your files stay on your computer. The first visit loads about 40 MB.":
        "파일은 내 컴퓨터에만 남습니다. 처음 열 때 약 40 MB를 받습니다.",
    "The XYplane window: a decay curve with error bars and an exponential fit, the project tree on the left and the graph settings on the right.":
        "XYplane 창. 오차 막대가 있는 감쇠 곡선과 지수 피팅이 있고, 왼쪽에 프로젝트 트리, 오른쪽에 그래프 설정이 있다.",

    # Graphs
    "53 graph types":
        "논문에 쓰는 그래프 53종",
    "Click any part of a graph to change it. Sizes are in millimetres and points, and you export PDF, SVG, TIF, PNG or JPG.":
        "축이든 범례든 고치고 싶은 곳을 클릭하면 됩니다. 크기는 학술지 규정에 맞춰 mm로 정하고 PDF, SVG, TIF, PNG, JPG로 저장합니다.",
    "3D surface":
        "3D 표면",
    "Offset lines":
        "XRD 패턴",
    "Violin":
        "바이올린 플롯",
    "Contour":
        "등고선",
    "Scatter with a fit":
        "산점도와 피팅 곡선",
    "Ternary contour":
        "삼각 등고선",
    "Scatter matrix":
        "산점도 행렬",
    "Lines":
        "응력-변형률 곡선",
    "All graphs on one screen":
        "그래프 여러 개를 한 화면에서 비교",
    "Overview shows every graph of the project side by side. Save a layout as a board and export it as one figure.":
        "Overview를 켜면 프로젝트의 그래프가 한 화면에 모입니다. 배치를 저장해 두거나, 그대로 그림 한 장으로 뽑을 수 있습니다.",
    "Overview in XYplane with nine graphs in a grid.":
        "그래프 아홉 개를 격자로 배치한 XYplane의 Overview.",

    # Analysis
    "86 analyses, no code":
        "분석 기능 86가지",
    "See the result before you apply it":
        "그래프를 보면서 하는 피팅",
    "The fit appears on your graph while you choose its settings. When you change the data later, the results follow.":
        "설정을 바꿀 때마다 그래프 위의 곡선이 바로 달라집니다. 나중에 데이터를 고치면 결과도 다시 계산되니, 처음부터 할 필요가 없습니다.",
    "A nonlinear fit in XYplane: a red preview curve over the measured points and the fit settings on the right.":
        "XYplane의 비선형 피팅. 측정점 위에 빨간 미리보기 곡선이 있고 오른쪽에 피팅 설정이 있다.",
    "Fitting and signals":
        "피팅과 신호",
    "Linear, nonlinear and global fits, smoothing, FFT, baseline, peaks, integration":
        "선형, 비선형, 전역 피팅, 평활화, FFT, 기준선, 피크, 적분",
    "Statistics":
        "통계",
    "Hypothesis tests, ANOVA, outliers, PCA, clustering, regression":
        "가설 검정, ANOVA, 이상치, PCA, 군집, 회귀",
    "Design of experiments":
        "실험계획",
    "Factorial, Taguchi and response surface designs, optimization":
        "요인배치, 다구치, 반응표면 계획, 최적화",
    "Reliability":
        "신뢰성",
    "Weibull, accelerated life tests, fatigue, degradation":
        "와이블, 가속수명시험, 피로, 열화",

    # AI
    "Let an AI draw it, then edit it yourself":
        "AI가 그린 그래프도 직접 수정",
    "AI is optional. What it makes is a normal XYplane project, so you can check and change every part.":
        "AI가 만든 그래프를 프로젝트 파일로 받아 색과 눈금까지 직접 고칠 수 있습니다. 물론 AI 없이 써도 됩니다.",
    "In a Claude chat":
        "Claude와 대화하면서",
    "Add the XYplane skill, attach a data file and ask for a graph. You get the picture and the project file.":
        "XYplane 스킬을 추가하고, 데이터 파일을 올려 그려 달라고 하면 됩니다. 그림과 프로젝트 파일을 함께 받습니다.",
    "In your own AI tool":
        "평소 쓰던 AI 도구로",
    "The Windows program has an MCP server for Claude Code, Codex and other clients.":
        "Windows 프로그램에 MCP 서버가 들어 있어 Claude Code나 Codex에 연결할 수 있습니다.",
    "In the Windows program":
        "Windows 프로그램 안에서",
    "The Assistant works with Claude, Gemini, OpenAI-compatible services or a local model. It asks before it deletes or saves.":
        "내장된 Assistant에게 말로 시키면 됩니다. Claude, Gemini, OpenAI 호환 서비스, 로컬 모델을 지원합니다. 지우거나 저장할 때는 먼저 물어봅니다.",
    "Set up the Claude skill":
        "Claude 스킬 추가하는 방법",
    "Download the skill. Do not unzip it.":
        "스킬을 내려받아 압축을 풀지 말고 그대로 두세요.",
    "On claude.ai, open <code>Settings ▸ Capabilities</code>. Turn on file creation and the internet access setting below it.":
        "claude.ai의 <code>Settings ▸ Capabilities</code>에서 파일 만들기와 그 아래 인터넷 접속 설정을 켜세요.",
    "Open <code>Plugins ▸ Add ▸ Upload plugin</code>, or <code>Customize ▸ Skills ▸ + ▸ Create skill ▸ Upload a skill</code>, and choose the file.":
        "<code>Plugins ▸ Add ▸ Upload plugin</code> 또는 <code>Customize ▸ Skills ▸ + ▸ Create skill ▸ Upload a skill</code>에서 내려받은 파일을 올리세요.",
    "Attach a data file in a chat and write: “Plot stress against strain with XYplane.”":
        "대화창에 데이터 파일을 올리고 “XYplane으로 응력-변형률 그래프 그려 줘”라고 쓰면 됩니다.",
    "Download the skill":
        "스킬 내려받기",
    "The data file goes to Claude, as with any attachment.":
        "이때 데이터 파일은 다른 첨부 파일처럼 Claude로 전송됩니다.",

    # Get
    "Get XYplane":
        "XYplane 시작하기",
    "Browser":
        "브라우저",
    "Nothing to install. Best in Chrome or Edge on a computer.":
        "설치 없이 바로 열립니다. 휴대폰보다는 컴퓨터에서, Chrome이나 Edge로 여는 것이 좋습니다.",
    "Open XYplane":
        "XYplane 열기",
    "Windows 10 and 11":
        "Windows 10과 11",
    "Works offline. Version 0.5.4, 64-bit.":
        "인터넷이 안 되는 실험실 컴퓨터에서도 쓸 수 있습니다. 버전 0.5.4, 64비트.",
    "Download installer":
        "설치 파일 내려받기",
    "Portable ZIP":
        "무설치 ZIP",
    "Checksums":
        "체크섬",
    "Source code":
        "소스 코드",
    "Python and Qt, under GPL-3.0. Free for any use, also at work.":
        "Python과 Qt로 만든 오픈 소스(GPL-3.0)입니다. 회사에서 써도 무료입니다.",
    "View on GitHub":
        "GitHub에서 보기",
    "All releases and changes":
        "이전 버전과 변경 내용",
    "The installer is not signed yet, so Windows may show a warning. Choose <em>More info</em>, then <em>Run anyway</em>.":
        "설치 파일에 아직 서명이 없어 Windows 경고가 뜰 수 있습니다. <em>추가 정보</em>를 누른 다음 <em>실행</em>을 누르면 됩니다.",

    # Feedback
    "What is missing for your work?":
        "의견 보내기",
    "XYplane is new, and your answer decides what comes next. You need a free GitHub account to write.":
        "이제 막 나온 프로그램이라 부족한 점이 있을 겁니다. 불편했던 점이나 필요한 그래프를 알려 주시면 다음 버전에 참고하겠습니다. 글을 남기려면 GitHub 계정(무료)이 필요합니다.",
    "Suggest a feature":
        "필요한 기능 말하기",
    "Report a problem":
        "오류 알리기",

    # Footer
    "Copyright (C) 2026 bokchoichalie. XYplane is free software under the GNU General Public License, version 3 or later.":
        "Copyright (C) 2026 bokchoichalie. XYplane은 GNU General Public License 버전 3 이상을 따르는 자유 소프트웨어입니다.",
    "The data in the pictures are invented. Product names are trademarks of their owners. XYplane is not affiliated with or endorsed by them.":
        "그림 속 데이터는 예시로 만든 것입니다. 제품 이름은 각 소유자의 상표이며, XYplane은 해당 회사들과 제휴하거나 보증을 받은 관계가 아닙니다.",
}

# Text that is the same in both languages: names, file names and what the program itself shows.
SAME = {"XYplane", "AI", "GitHub", "English"}
