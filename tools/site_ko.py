"""Korean text of the homepage: the English text of docs/index.html, then its Korean. Used by build_site.py.

Names of menus and buttons stay English, because the program shows them in English.
"""

TEXT = {
    # Head
    "A Windows desktop program for publication-ready scientific graphing, live-preview data analysis, DOE, reliability, and AI-driven workflows via built-in Assistant and MCP.":
        "논문에 바로 쓰는 과학 그래프와 데이터 분석을 위한 Windows 프로그램입니다. 실시간 미리보기 피팅, 실험계획, 신뢰성 분석, AI 연동을 지원합니다.",
    "XYplane: a Windows scientific graphing and data analysis program with true-scale page export, live-preview fitting, statistics, DOE, reliability, multi-graph boards, and built-in Assistant plus MCP server.":
        "XYplane은 과학 그래프와 데이터 분석을 위한 Windows 프로그램입니다. 실제 크기로 내보내기, 실시간 미리보기 피팅, 통계, 실험계획, 신뢰성, 여러 그래프를 묶는 보드, AI Assistant와 MCP 서버를 갖췄습니다.",

    # Top bar
    "XYplane, to the top": "XYplane, 맨 위로",
    "Sections": "페이지 구역",
    "Graphing": "그래프",
    "Analysis": "분석",
    "Assistant &amp; MCP": "Assistant와 MCP",
    "Claude skill": "Claude 스킬",
    "Workspace": "작업 공간",
    "Install": "설치",
    "Releases": "릴리스",
    "Language": "언어",
    '<span lang="en" aria-current="true">English</span><a lang="ko" hreflang="ko" href="ko/">한국어</a>':
        '<a lang="en" hreflang="en" href="../">English</a><span lang="ko" aria-current="true">한국어</span>',

    # Hero
    "A Windows desktop program for publication-ready scientific graphing and data analysis, with live-preview modeling and an AI interface built on one command registry.":
        "논문에 바로 쓰는 과학 그래프를 그리고 데이터를 분석하는 Windows 프로그램입니다. 피팅 결과를 바로 미리 보고, AI로도 조작할 수 있습니다.",
    "Import spreadsheets or experimental tables, style graphs in real millimetres and points directly in the Properties panel, preview curve fits and statistical analyses before applying them, arrange figures side by side in Overview boards, and drive every command by hand, from the Assistant panel, or through an external MCP client.":
        "실험 데이터나 스프레드시트를 불러오세요. Properties 패널에서 그래프를 실제 mm와 pt 단위로 꾸밉니다. 피팅과 통계 분석은 적용하기 전에 미리 봅니다. Overview 보드에는 여러 그래프를 나란히 놓습니다. 모든 명령은 직접, Assistant 패널에서, 또는 외부 MCP 클라이언트에서 실행할 수 있습니다.",
    "Get XYplane 0.5.3": "XYplane 0.5.3 받기",
    "Open in the browser": "브라우저에서 열기",
    "Explore graphing": "그래프 기능 보기",
    "Release summary": "릴리스 요약",
    "Release": "버전",
    "Platform": "운영체제",
    "Tests": "테스트",
    "2,000+ passing": "2,000개 이상 통과",
    "Installer": "설치 파일",
    "License": "라이선스",
    "Animated XYplane scientific graph showing coordinate axes with inward ticks, measured scatter points with error bars, an exponential decay fit curve, and an inline legend.":
        "XYplane 그래프가 그려지는 애니메이션. 안쪽 눈금이 있는 좌표축, 오차 막대가 있는 측정점, 지수 감쇠 피팅 곡선, 범례가 보인다.",
    "One rendering engine draws every view: graph tabs, Overview cards, and 300 dpi raster or vector PDF exports share exact millimetre and point geometry.":
        "그래프 탭, Overview 카드, 300 dpi 이미지, 벡터 PDF를 모두 같은 렌더링 엔진이 그립니다. 그래서 mm와 pt 치수가 어디서나 같습니다.",

    # Graphing
    "Publication-ready graphs, styled in place": "논문용 그래프를 바로 꾸밉니다",
    "XYplane keeps page dimensions, axis box size, margins, tick lengths, and line widths in real physical units (millimetres and points), so what you inspect on screen matches the 300 dpi image or vector PDF you submit to a journal.":
        "XYplane은 페이지 크기, 축 상자 크기, 여백, 눈금 길이, 선 굵기를 실제 단위(mm와 pt)로 저장합니다. 화면에서 본 그대로 300 dpi 이미지나 벡터 PDF로 나와 학술지에 제출할 수 있습니다.",
    "Instead of modal formatting dialogs, clicking any axis, series, frame, legend, or annotation opens its settings immediately in the right-hand Properties panel. When multiple graphs share a layout, Copy Graph Format transfers either visual style alone or full layout settings in one click.":
        "서식 대화상자가 따로 뜨지 않습니다. 축, 계열, 프레임, 범례, 주석을 클릭하면 오른쪽 Properties 패널에 설정이 바로 열립니다. 여러 그래프의 모양을 맞출 때는 Copy Graph Format으로 스타일만, 또는 배치까지 한 번에 옮깁니다.",
    "True mm &amp; pt scale": "실제 mm와 pt 크기",
    "272.29 × 208.45 mm default page at 300 dpi": "기본 페이지 272.29 × 208.45 mm, 300 dpi",
    "Export directly to PNG, LZW-compressed TIF, JPG, or vector PDF, or copy the rendered graph straight to the clipboard. Margins keep tick numbers and axis titles inside the page automatically.":
        "PNG, LZW 압축 TIF, JPG, 벡터 PDF로 바로 내보내거나 클립보드에 복사합니다. 눈금 숫자와 축 제목이 페이지 밖으로 나가지 않게 여백이 자동으로 맞춰집니다.",
    "Direct Properties": "바로 고치는 Properties",
    "No modal dialogs; instant edits with Undo": "대화상자 없이 즉시 편집, Undo 지원",
    "Edit plot frame aspect ratios, independent four-sided axes, symbols, error bars, and text or shape annotations inline. Multi-selection edits shared values across objects, and Copy/Paste Graph Format standardizes figures fast.":
        "그래프 비율, 네 방향 축, 기호, 오차 막대, 글자와 도형 주석을 바로 고칩니다. 여러 개를 고르면 공통 값을 한꺼번에 바꿉니다. 그래프 서식을 복사해 붙이면 그림들의 모양이 빠르게 통일됩니다.",
    "53 graph types": "그래프 53종",
    "Searchable plot catalog with preview": "검색과 미리보기가 되는 그래프 목록",
    "Plot Line, Scatter, Line + Symbol, Area, Column, Categorical and Effects Pareto, Weibull Probability, Contour, 3D Surface / Response Surface, PCA Scores/Loadings/Biplot/Scree, Dendrogram, Scatter Matrix, Main Effects, and Interaction charts.":
        "선, 산점도, 선+기호, 영역, 막대, 범주형 및 효과 파레토, 와이블 확률, 등고선, 3D 표면과 반응 표면, PCA(점수, 적재, 바이플롯, 스크리), 덴드로그램, 산점도 행렬, 주효과도, 교호작용도 등을 그립니다.",
    "The XYplane main window showing a Decay Kinetics scatter plot with error bars and a red ExpDec1 fit curve, the Project tree on the left, the page export bar above the canvas, and the Properties panel on the right.":
        "XYplane 주 창. 오차 막대가 있는 Decay Kinetics 산점도와 빨간 ExpDec1 피팅 곡선이 있고, 왼쪽에 Project 트리, 위쪽에 내보내기 막대, 오른쪽에 Properties 패널이 있다.",
    "A graph tab in XYplane: Project tree and collapsed Assistant on the left, page geometry and 300 dpi export bar above the plot, and direct Properties editing on the right.":
        "XYplane의 그래프 탭. 왼쪽은 Project 트리와 접힌 Assistant, 위쪽은 페이지 크기와 300 dpi 내보내기 막대, 오른쪽은 바로 고치는 Properties 패널입니다.",

    # Analysis
    "Live-preview analysis, statistics, DOE, and reliability": "미리 보며 하는 분석, 통계, 실험계획, 신뢰성",
    "Every analysis command computes immediately with sensible defaults and attaches a non-destructive red preview curve to the active graph. Adjust parameters in the Analysis panel while watching the curve update, then Apply to commit the result sheet and linked output graph—or Revert back to the last applied state.":
        "분석 명령을 고르면 기본값으로 바로 계산하고, 그래프 위에 빨간 미리보기 곡선을 보여 줍니다. 원래 데이터는 바뀌지 않습니다. Analysis 패널에서 값을 바꾸면 곡선도 바로 바뀝니다. Apply를 누르면 결과 시트와 연결된 그래프가 생기고, Revert를 누르면 마지막으로 적용한 상태로 돌아갑니다.",
    "Editing source sheet values recalculates dependent results automatically in the same Undo step. Output tabs keep a source banner linking back to the originating graph and sheet.":
        "원본 시트의 값을 고치면 연결된 결과도 자동으로 다시 계산하고, Undo 한 번으로 함께 되돌립니다. 결과 탭 위의 띠를 누르면 원본 그래프와 시트로 갑니다.",
    "Analyze": "분석",
    "Fitting · Signal · Calculus · Peaks · Curves": "피팅 · 신호 · 미적분 · 피크 · 곡선",
    "Linear, polynomial, nonlinear (ExpDec1, Gaussian, etc.), multiple and global fitting; Savitzky–Golay smoothing, FFT/IFFT, filtering, baseline, envelope; integration, differentiation, peak finding, and data reduction.":
        "선형, 다항식, 비선형(ExpDec1, Gaussian 등), 다중, 전역 피팅. Savitzky–Golay 평활화, FFT/IFFT, 필터, 기준선, 포락선. 적분, 미분, 피크 찾기, 데이터 줄이기.",
    "Statistics": "통계",
    "Descriptive · Tests · ANOVA · Multivariate": "기술통계 · 검정 · ANOVA · 다변량",
    "Descriptive and row statistics, frequency counts, hypothesis, normality, and outlier tests (Grubbs, Q test), one-way and two-way ANOVA, plus PCA, hierarchical clustering, K-means, LDA, PLS regression, and correlation matrices.":
        "기술통계와 행 통계, 도수 분포, 가설 검정, 정규성 검정, 이상치 검정(Grubbs, Q 검정), 일원 및 이원 ANOVA. PCA, 계층적 군집, K-평균, LDA, PLS 회귀, 상관 행렬.",
    "DOE": "실험계획(DOE)",
    "Factorial · Taguchi · RSM · Optimization": "요인배치 · 다구치 · 반응표면 · 최적화",
    "Full and fractional factorial designs, Taguchi L4–L27 arrays (with Ross L16 6–8 factor default columns), Central Composite and Box–Behnken designs, randomization, S/N analysis, response surfaces, and desirability optimization.":
        "완전 및 부분 요인배치, 다구치 직교배열 L4–L27(L16의 6–8인자는 Ross 열 배치가 기본값), 중심합성 계획과 Box–Behnken 계획, 랜덤화, S/N비 분석, 반응표면, 만족도 함수 최적화.",
    "Reliability": "신뢰성",
    "Weibull · ALT · Fatigue · Degradation": "와이블 · 가속수명 · 피로 · 열화",
    "Censored Weibull parameter estimation and B10 life, distribution comparison, probability plots with confidence bounds, hazard plots, Arrhenius and inverse-power ALT, Basquin S–N fatigue, degradation, growth, and system reliability.":
        "관측중단 데이터의 와이블 모수 추정과 B10 수명, 분포 비교, 신뢰한계가 있는 확률도, 고장률 그림, 아레니우스 및 역거듭제곱 가속수명시험, Basquin S–N 피로, 열화, 신뢰성 성장, 시스템 신뢰도.",
    "Over 80 analysis operations across all four menus, backed by automated numerical tests against reference datasets and textbook examples.":
        "네 메뉴에 80개가 넘는 분석이 있습니다. 계산은 기준 데이터와 교재 예제로 자동 검증합니다.",
    "Interactive DOE and Reliability walkthroughs": "실험계획과 신뢰성 따라 하기",
    "Walkthrough topics": "따라 하기 주제",
    "DOE · Full Factorial": "실험계획 · 완전 요인배치",
    "Reliability · Weibull Life": "신뢰성 · 와이블 수명",
    "Prev": "이전",
    "Next": "다음",
    "Pause": "멈춤",
    "Play": "재생",
    "XYplane DOE step 1 screenshot showing Full Factorial factor setup in the Analysis panel.":
        "XYplane 실험계획 1단계 화면. Analysis 패널에서 완전 요인배치의 인자를 정한다.",
    "Walkthrough steps": "따라 하기 단계",
    "Step 1 / 4": "단계 1 / 4",
    "Step ": "단계 ",
    " walkthrough: ": " 따라 하기: ",

    # Walkthrough steps
    "1. Define Factors": "1. 인자 정하기",
    "Set the number of factors (3), factor names (Temp, Press, Time), and low/high levels in the Analysis panel before creating the run table.":
        "Analysis 패널에서 인자 수(3), 인자 이름(Temp, Press, Time), 낮은 수준과 높은 수준을 정합니다. 그다음 실험표를 만듭니다.",
    "2. Record Responses": "2. 반응값 적기",
    "Click Apply to build the 8-run Full Factorial table in a new Book, then enter your measured Response values for each run.":
        "Apply를 누르면 새 Book에 8회짜리 완전 요인배치 표가 생깁니다. 실험마다 측정한 Response 값을 넣습니다.",
    "3. Factorial ANOVA": "3. 요인배치 ANOVA",
    "Run Factorial Analysis on Response to compute factor effects, coefficients, p-values, ANOVA sums of squares, and R-Square.":
        "Response에 Factorial 분석을 실행합니다. 인자 효과, 계수, p값, ANOVA 제곱합, R-Square를 계산합니다.",
    "4. Effects Pareto": "4. 효과 파레토",
    "Visualize standardized factor and interaction effects against the significance reference line—ready for direct Properties styling and export.":
        "표준화한 인자 효과와 교호작용을 유의 기준선과 비교합니다. Properties에서 바로 꾸미고 내보낼 수 있습니다.",
    "1. Prepare Life Data": "1. 수명 데이터 준비",
    "Enter failure/suspension times (Hours) and an optional censor indicator column (0 or blank = failure, 1 = right-censored unit).":
        "고장 또는 관측중단 시간(Hours)을 넣습니다. 필요하면 관측중단 표시 열도 넣습니다(0이나 빈칸은 고장, 1은 우측 관측중단).",
    "2. Configure Weibull": "2. 와이블 설정",
    "Choose Time and Censor columns, estimation method (MLE or Rank Regression), confidence level, and B-life percentiles (such as B10).":
        "Time 열과 Censor 열, 추정 방법(MLE 또는 순위 회귀), 신뢰수준, B 수명 백분위(예: B10)를 고릅니다.",
    "3. Life Parameters": "3. 수명 모수",
    "Apply generates a structured result sheet with shape (beta), scale (eta), log-likelihood, AIC/BIC, MTTF, and 95% confidence limits.":
        "Apply를 누르면 결과 시트가 생깁니다. 형상모수(beta), 척도모수(eta), 로그우도, AIC/BIC, MTTF, 95% 신뢰한계가 들어 있습니다.",
    "4. Probability Plot": "4. 확률도",
    "Inspect the Weibull probability line, plotted failure times, and upper/lower confidence bounds in a publication-scale Graph tab.":
        "그래프 탭에서 와이블 확률선, 고장 시간, 위아래 신뢰한계를 논문용 크기로 확인합니다.",

    # Assistant and MCP
    "One command registry for you, the Assistant, and MCP": "나, Assistant, MCP가 같은 명령을 씁니다",
    "Menus, the <code>Ctrl+K</code> command palette, the built-in Assistant panel, and the local MCP server all dispatch the exact same registered XYplane commands. Nothing executes arbitrary code.":
        "메뉴, <code>Ctrl+K</code> 명령 검색, 내장 Assistant 패널, 로컬 MCP 서버가 모두 같은 XYplane 명령을 실행합니다. 등록되지 않은 임의의 코드는 실행하지 않습니다.",
    "Reversible edits such as axis ranges, formatting, or conversions execute immediately as a single Undo step. Destructive or persistence actions—deleting nodes, saving or overwriting files, exporting, or closing the project—pause for an explicit Approval card.":
        "축 범위, 서식, 변환처럼 되돌릴 수 있는 편집은 바로 실행하고 Undo 한 번으로 되돌립니다. 항목 삭제, 저장과 덮어쓰기, 내보내기, 프로젝트 닫기는 승인 카드에서 허락해야 실행합니다.",
    "Built-in Assistant": "내장 Assistant",
    "Claude, Gemini, OpenAI-compatible, or local models": "Claude, Gemini, OpenAI 호환, 로컬 모델",
    "Chat right below the Project tree using Anthropic, Google, OpenAI-compatible endpoints (such as NVIDIA API or OpenRouter), or local Ollama / llama.cpp servers. API keys are kept in Windows Credential Manager, or in session memory only when you turn off <em>Remember key</em>. Token usage is tracked per request.":
        "Project 트리 바로 아래에서 대화합니다. Anthropic, Google, OpenAI 호환 서비스(NVIDIA API, OpenRouter 등), 로컬 Ollama나 llama.cpp 서버를 씁니다. API 키는 Windows 자격 증명 관리자에 저장합니다. <em>Remember key</em>를 끄면 실행 중인 동안 메모리에만 둡니다. 토큰 사용량은 요청마다 보여 줍니다.",
    "External MCP server": "외부 MCP 서버",
    "Streamable HTTP with per-session Bearer token": "Streamable HTTP, 실행할 때마다 새 Bearer 토큰",
    "Start the local server from <code>Settings ▸ Assistant ▸ External MCP…</code> and connect Claude Desktop, Claude Code, Codex, or MCP Inspector. Every batch sent through <code>run_commands</code> lands in one Undo step across tabs, detached windows, and Overview.":
        "<code>Settings ▸ Assistant ▸ External MCP…</code>에서 로컬 서버를 켜고 Claude Desktop, Claude Code, Codex, MCP Inspector를 연결합니다. <code>run_commands</code>로 보낸 명령 묶음은 탭, 분리한 창, Overview 어디서나 Undo 한 번으로 되돌립니다.",
    "Offline-first design": "인터넷 없이도 작동",
    "100% functional with no AI configured": "AI 설정 없이 모든 기능 사용",
    "Every graphing, analysis, and board feature works completely offline without keys or network access. Sheet data values are never sent to cloud models or MCP clients unless you explicitly opt in.":
        "그래프, 분석, 보드 기능은 모두 키나 인터넷 없이 작동합니다. 직접 허용하지 않으면 시트의 데이터 값을 클라우드 모델이나 MCP 클라이언트에 보내지 않습니다.",
    "Set the X axis from 0 to 25 and rescale Y to fit.": "X축을 0부터 25까지로 하고 Y축은 데이터에 맞춰 줘.",
    "Delete the temporary Graph 2.": "임시로 만든 Graph 2를 지워 줘.",
    "Approval required · Delete node": "승인 필요 · 항목 삭제",
    "Remove <code>Graph 2</code> from the project tree? Undo remains available after approval.":
        "프로젝트 트리에서 <code>Graph 2</code>를 지울까요? 승인한 뒤에도 Undo로 되돌릴 수 있습니다.",
    "✓ Approved": "✓ 승인됨",
    "Tokens: 533 in + 139 out = 672 · Undoable in one step": "토큰: 입력 533 + 출력 139 = 672 · Undo 한 번으로 되돌리기",
    "The Assistant workflow: reversible plot changes apply right away, while destructive actions wait for your click on an Approval card.":
        "Assistant의 작업 방식. 되돌릴 수 있는 변경은 바로 적용하고, 삭제 같은 작업은 승인 카드를 누를 때까지 기다립니다.",
    "External MCP setup": "외부 MCP 설정",
    "MCP guide": "MCP 안내",
    "Start Server": "서버 켜기",
    "Auth Header": "인증 헤더",
    "MCP Tools": "MCP 도구",
    """Settings ▸ Assistant ▸ External MCP…
1. Click Start local MCP server
2. Copy the Streamable HTTP URL &amp; Bearer token
3. Optionally enable "Share data values with MCP clients\"""":
        """Settings ▸ Assistant ▸ External MCP…
1. Start local MCP server를 누릅니다
2. Streamable HTTP URL과 Bearer 토큰을 복사합니다
3. 필요하면 "Share data values with MCP clients"를 켭니다""",
    "Restarting the server rotates both the localhost URL port and the random Bearer token.":
        "서버를 다시 켜면 localhost 주소의 포트와 Bearer 토큰이 모두 바뀝니다.",
    "Bound strictly to localhost with Origin checking so remote websites cannot call the running app.":
        "localhost에서만 연결을 받고 Origin도 검사합니다. 그래서 외부 웹사이트가 실행 중인 앱을 부를 수 없습니다.",
    """list_commands      # Inspect registered commands &amp; schemas
project_summary    # Read books, columns, graphs, active selection
run_commands       # Run a batch in one Undo step (or request approval)
approval_status    # Poll ticket status after an approval prompt""":
        """list_commands      # 등록된 명령과 입력 형식 보기
project_summary    # Book, 열, 그래프, 현재 선택 읽기
run_commands       # 명령 묶음을 Undo 한 번 단위로 실행(또는 승인 요청)
approval_status    # 승인 요청의 결과 확인""",
    "Verified end-to-end with MCP Inspector CLI and Codex CLI against a live XYplane window.":
        "MCP Inspector CLI와 Codex CLI로 실행 중인 XYplane 창에 연결해 처음부터 끝까지 확인했습니다.",
    "External MCP edits share the same approval queue inside the Assistant panel and respect Overview vs. project Undo stacks.":
        "외부 MCP에서 한 편집도 Assistant 패널의 같은 승인 대기열을 거치고, Overview와 프로젝트의 Undo 기록을 구분해 따릅니다.",
    "Built-in safety and guardrails": "기본으로 갖춘 안전장치",
    "<b>Protected credentials.</b> API keys are kept in Windows Credential Manager, or for the current session only when you turn off <em>Remember key</em>. They are never written into <code>.xyp</code> project files.":
        "<b>키 보호.</b> API 키는 Windows 자격 증명 관리자에 저장합니다. <em>Remember key</em>를 끄면 실행 중인 동안에만 둡니다. <code>.xyp</code> 프로젝트 파일에는 절대 쓰지 않습니다.",
    "<b>Opt-in data sharing.</b> Requests include structural summaries (book, column, and graph names) by default; cell values stay private unless enabled.":
        "<b>데이터는 허용할 때만 전송.</b> 요청에는 기본으로 구조 요약(Book, 열, 그래프 이름)만 들어갑니다. 셀 값은 직접 켜야 보냅니다.",
    "<b>Explicit approval gates.</b> Deletion, file saving or overwriting, exports, and project closing pause until you click Approve.":
        "<b>명시적인 승인.</b> 삭제, 저장과 덮어쓰기, 내보내기, 프로젝트 닫기는 Approve를 누를 때까지 멈춥니다.",
    "<b>Single-step Undo &amp; loop guard.</b> Multi-command batches collapse into one Undo entry, and repeated tool failures stop automatically after three tries.":
        "<b>한 번에 되돌리기와 반복 차단.</b> 여러 명령을 묶어 실행해도 Undo 한 번으로 되돌립니다. 같은 도구가 세 번 실패하면 자동으로 멈춥니다.",

    # Claude skill
    "Ask Claude for an XYplane graph": "Claude에게 XYplane 그래프를 부탁하세요",
    "Add the XYplane skill to your Claude account. Then attach a data file in a chat and ask for a graph. Claude runs XYplane without a window and gives you the picture and an editable <code>.xyp</code> project. You do not install XYplane on your computer.":
        "Claude 계정에 XYplane 스킬을 추가하세요. 그다음 대화에 데이터 파일을 붙이고 그래프를 부탁하면 됩니다. Claude가 창 없이 XYplane을 실행해 그림과 고칠 수 있는 <code>.xyp</code> 프로젝트를 줍니다. 컴퓨터에 XYplane을 설치하지 않아도 됩니다.",
    'Open the project in the <a href="app/">browser version</a> or in the Windows program to change it by hand.':
        '직접 고치려면 받은 프로젝트를 <a href="app/">브라우저 버전</a>이나 Windows 프로그램에서 여세요.',
    "Set up once": "처음 한 번만 설정",
    "<b>Download the skill.</b><span>Keep <code>xyplane-skill.zip</code> as it is. Do not unzip it.</span>":
        "<b>스킬을 내려받으세요.</b><span><code>xyplane-skill.zip</code>을 그대로 두세요. 압축을 풀지 마세요.</span>",
    "<b>Let Claude create files.</b><span>On claude.ai, open <code>Settings ▸ Capabilities</code> and turn on <em>Create and edit files</em> (also named <em>Code execution and file creation</em>). Turn on the internet access setting below it too, because the skill downloads Qt from PyPI.</span>":
        "<b>Claude가 파일을 만들 수 있게 하세요.</b><span>claude.ai에서 <code>Settings ▸ Capabilities</code>를 열고 <em>Create and edit files</em>를 켜세요. <em>Code execution and file creation</em>이라고 나올 수도 있습니다. 스킬이 PyPI에서 Qt를 내려받으므로 그 아래의 인터넷 접속 설정도 켜세요.</span>",
    "<b>Upload the file.</b><span>Open <code>Plugins</code> in the sidebar, then <code>Add ▸ Upload plugin</code>. If your sidebar shows <code>Customize</code> instead, open <code>Customize ▸ Skills ▸ + ▸ Create skill ▸ Upload a skill</code>.</span>":
        "<b>파일을 올리세요.</b><span>사이드바에서 <code>플러그인(Plugins)</code>을 열고 <code>추가(Add) ▸ Upload plugin</code>을 누르세요. 사이드바에 <code>Customize</code>가 보이면 <code>Customize ▸ Skills ▸ + ▸ Create skill ▸ Upload a skill</code>을 여세요.</span>",
    "<b>Check that the skill is switched on.</b><span>It appears in your list as <code>xyplane</code>.</span>":
        "<b>스킬이 켜져 있는지 확인하세요.</b><span>목록에 <code>xyplane</code>으로 나옵니다.</span>",
    "Use it in a chat": "대화에서 쓰기",
    "New graph": "새 그래프",
    "Attach a CSV or Excel file: “Plot stress against strain with XYplane. Set the Y axis from 0 to 400 MPa.”":
        "CSV나 Excel 파일을 붙이고 “XYplane으로 응력-변형률 그래프를 그려 줘. Y축은 0부터 400 MPa까지로 해 줘.”",
    "Change one": "그래프 고치기",
    "Attach a <code>.xyp</code> file: “Use the XYplane skill to make the Y axis logarithmic and give me a PDF.”":
        "<code>.xyp</code> 파일을 붙이고 “XYplane 스킬로 Y축을 로그로 바꾸고 PDF로 줘.”",
    "You get": "받는 것",
    "PNG, JPG, TIF, SVG or PDF, and the <code>.xyp</code> project": "PNG, JPG, TIF, SVG, PDF 그림과 <code>.xyp</code> 프로젝트",
    "Fit or test": "피팅과 검정",
    "“Fit a line to this data with XYplane and show the slope.” “Compare these two groups with a t test.”":
        "“XYplane으로 이 데이터에 직선을 맞추고 기울기를 보여 줘.” “이 두 집단을 t 검정으로 비교해 줘.”",
    "Graph types": "그래프 종류",
    "All of them: 2D, double Y and panels, contour, heatmap, 3D, box plot, histogram, polar, ternary and more":
        "모두 됩니다. 2D, 이중 Y축과 패널, 등고선, 히트맵, 3D, 박스 플롯, 히스토그램, 극좌표, 삼각도 등",
    "Also": "그 밖에",
    "Curve fits, statistics, peaks, DOE, reliability, and several graphs in one figure":
        "곡선 피팅, 통계, 피크, 실험계획, 신뢰성, 여러 그래프를 한 그림으로 묶기",
    "First graph": "첫 그래프",
    "The first graph in a chat takes longer, because Claude prepares XYplane first":
        "대화에서 처음 그릴 때는 Claude가 XYplane을 준비하므로 시간이 더 걸립니다",
    "Your data": "내 데이터",
    "The file goes to Claude, as with any attachment. For private data, use the Windows program without AI.":
        "다른 첨부 파일처럼 Claude로 전송됩니다. 비공개 데이터는 Windows 프로그램에서 AI 없이 쓰세요.",
    "Download · early version": "내려받기 · 초기 버전",
    "XYplane skill for Claude": "Claude용 XYplane 스킬",
    "Download the skill": "스킬 내려받기",
    "The skill draws every graph type, runs every analysis and exports the figures. Mouse tools, zoom and the settings are in the browser version and the Windows program.":
        "스킬은 모든 그래프를 그리고, 모든 분석을 실행하고, 그림을 내보냅니다. 마우스 도구, 확대, 설정은 브라우저 버전과 Windows 프로그램에 있습니다.",

    # Workspace
    "From raw data to multi-graph boards": "원본 데이터에서 여러 그래프 보드까지",
    "Work inside a clean single-window layout with split tabs (up to 2×2), detachable windows for multi-monitor setups, and Overview boards that keep every graph live as underlying data changes.":
        "창 하나에서 깔끔하게 작업합니다. 탭은 2×2까지 나누고, 모니터가 여러 개면 창으로 떼어 냅니다. Overview 보드의 그래프는 데이터가 바뀌면 함께 바뀝니다.",
    "Import &amp; Sheet": "불러오기와 시트",
    "Open CSV, Excel, or <code>.opju</code> files. Edit frozen 4-row headers, convert units in place, or compute columns with <code>F(x)=</code> formulas.":
        "CSV, Excel, <code>.opju</code> 파일을 엽니다. 고정된 머리글 4줄을 고치고, 단위를 그 자리에서 바꾸고, <code>F(x)=</code> 수식으로 열을 계산합니다.",
    "Plot &amp; Style": "그리기와 꾸미기",
    "Pick a graph type from the Plot catalog, then refine axes, ticks, frames, and legends in the Properties panel.":
        "Plot 목록에서 그래프 종류를 고릅니다. 그다음 Properties 패널에서 축, 눈금, 프레임, 범례를 다듬습니다.",
    "Run fitting, smoothing, statistics, DOE, or reliability analyses with live red previews and linked output tabs.":
        "피팅, 평활화, 통계, 실험계획, 신뢰성 분석을 빨간 미리보기로 확인합니다. 결과 탭은 원본과 연결됩니다.",
    "Overview &amp; Export": "Overview와 내보내기",
    "Toggle Overview to compare graphs in Fit, Grid, or Free layouts, save reusable Boards, present Full screen, or export Figures.":
        "Overview를 켜서 그래프를 Fit, Grid, Free 배치로 비교합니다. 보드로 저장해 다시 쓰고, 전체 화면으로 발표하고, 그림으로 내보냅니다.",
    "XYplane in Overview mode showing four numbered live graphs arranged in a 2 by 2 Fit layout—Decay Kinetics, Wear Loss, Damped Response, and Defect Pareto—with the Layout panel and Properties on the right.":
        "XYplane의 Overview 화면. 번호가 붙은 그래프 네 개(Decay Kinetics, Wear Loss, Damped Response, Defect Pareto)가 2×2 Fit 배치로 있고, 오른쪽에 Layout 패널과 Properties가 있다.",
    "Overview mode arranging four live graphs in a 2×2 Fit layout. Numbered badges match the Project tree, and clicking any graph updates its Properties immediately.":
        "그래프 네 개를 2×2 Fit으로 배치한 Overview 화면. 번호는 Project 트리의 번호와 같습니다. 그래프를 클릭하면 Properties가 바로 바뀝니다.",
    "Data &amp; file format": "데이터와 파일 형식",
    "Self-contained <code>.xyp</code> project archives (zip + JSON metadata + pickle-free NumPy <code>.npy</code> arrays)":
        "파일 하나에 모두 담는 <code>.xyp</code> 프로젝트(zip + JSON 정보 + pickle을 쓰지 않는 NumPy <code>.npy</code> 배열)",
    "Import CSV, TSV, Excel (<code>.xlsx</code>), and legacy <code>.opju</code> data files":
        "CSV, TSV, Excel(<code>.xlsx</code>), 기존 <code>.opju</code> 데이터 파일 불러오기",
    "Frozen Long name, Unit, Comments, and <code>F(x)=</code> header rows while scrolling large sheets":
        "큰 시트를 스크롤해도 고정되는 Long name, Unit, Comments, <code>F(x)=</code> 머리글",
    "In-place physical unit conversion and status-bar selection statistics (count, mean, SD)":
        "그 자리에서 바꾸는 물리 단위와 상태 표시줄의 선택 영역 통계(개수, 평균, 표준편차)",
    "Workspace &amp; boards": "작업 공간과 보드",
    "Overview &amp; saved Boards with Fit, Grid (1–8 × 1–8), and Free window layouts":
        "Fit, Grid(1–8 × 1–8), Free 배치를 쓰는 Overview와 저장하는 보드",
    "Edge-aligned graph boxes across rows/columns, plus read-only Full screen presentation":
        "행과 열에 맞춰 정렬되는 그래프 상자, 읽기 전용 전체 화면 발표",
    "Drag tabs to split up to 2×2 panes or detach into independent windows":
        "탭을 끌어 2×2까지 나누거나 독립된 창으로 떼어 내기",
    "Responsive layout tested at 100%, 125%, and 150% scaling from 1024 px upward":
        "화면 배율 100%, 125%, 150%와 너비 1024 px 이상에서 시험한 반응형 배치",
    "Engineering &amp; verification": "개발과 검증",
    "Over 2,000 automated offscreen tests covering math, rendering, Undo/Redo, <code>.xyp</code> round-trips, recovery backups, and UI scaling":
        "계산, 렌더링, Undo/Redo, <code>.xyp</code> 저장과 열기, 복구 백업, 화면 배율을 검사하는 자동 테스트 2,000개 이상",
    "Adaptive side panels collapse automatically to icon strips on narrow windows":
        "창이 좁으면 아이콘 줄로 저절로 접히는 옆 패널",
    "Clear <code>xyplane/calc/</code>, <code>xyplane/plot/</code>, and <code>xyplane/ui/</code> module separation":
        "<code>xyplane/calc/</code>, <code>xyplane/plot/</code>, <code>xyplane/ui/</code>로 뚜렷하게 나눈 모듈",
    "Open source under GPL-3.0 with full third-party license attribution":
        "GPL-3.0 오픈 소스, 외부 구성 요소의 라이선스 모두 표기",

    # Install
    "Install in four steps": "네 단계로 설치하기",
    "<b>Run the Windows Installer (recommended) or unzip the portable archive.</b><span><code>XYplane-0.5.3-Setup.exe</code> lets you choose an install folder, add shortcuts, and associate <code>.xyp</code> files; <code>XYplane-0.5.3-win64.zip</code> runs portably from any folder.</span>":
        "<b>Windows 설치 파일을 실행하거나(권장) 무설치 압축 파일을 푸세요.</b><span><code>XYplane-0.5.3-Setup.exe</code>는 설치 폴더를 고르고, 바로가기를 만들고, <code>.xyp</code> 파일을 연결합니다. <code>XYplane-0.5.3-win64.zip</code>은 아무 폴더에서나 설치 없이 실행됩니다.</span>",
    "<b>Launch <code>XYplane.exe</code> or double-click a <code>.xyp</code> file.</b><span>If Windows SmartScreen shows an unrecognized-app prompt for an unsigned open-source binary, choose <em>More info</em> and <em>Run anyway</em>.</span>":
        "<b><code>XYplane.exe</code>를 실행하거나 <code>.xyp</code> 파일을 더블클릭하세요.</b><span>아직 서명하지 않은 오픈 소스 프로그램이라 Windows SmartScreen 경고가 나올 수 있습니다. 그때는 <em>추가 정보</em>를 누르고 <em>실행</em>을 누르세요.</span>",
    "<b>Load data or open a project.</b><span>Drag and drop <code>.xyp</code>, CSV, Excel, or <code>.opju</code> files onto the window, or start editing in the default Book.</span>":
        "<b>데이터를 불러오거나 프로젝트를 여세요.</b><span><code>.xyp</code>, CSV, Excel, <code>.opju</code> 파일을 창에 끌어다 놓거나, 기본으로 열린 Book에 바로 입력하세요.</span>",
    "<b>Customize defaults &amp; recovery.</b><span>Open <code>File ▸ Settings</code> for default fonts, export DPI, automatic crash recovery backups, and Assistant / External MCP settings.</span>":
        "<b>기본값과 복구 설정을 고르세요.</b><span><code>File ▸ Settings</code>에서 기본 글꼴, 내보내기 DPI, 자동 복구 백업, Assistant와 External MCP를 설정합니다.</span>",
    "Requirements": "필요한 환경",
    "System": "운영체제",
    "Windows 10 or 11, 64-bit": "Windows 10 또는 11, 64비트",
    "Disk": "디스크",
    "About 232 MB unpacked": "압축을 풀면 약 232 MB",
    "Included": "포함된 것",
    "Standalone Python 3.13 runtime with PySide6 (Qt), NumPy, SciPy, openpyxl, Anthropic SDK, and local MCP server":
        "Python 3.13 실행 환경, PySide6(Qt), NumPy, SciPy, openpyxl, Anthropic SDK, 로컬 MCP 서버. Python을 따로 설치하지 않아도 됩니다.",
    "AI (optional)": "AI (선택)",
    "An API key for Anthropic, Google, or an OpenAI-compatible endpoint, a local Ollama/llama.cpp server, or any Streamable HTTP MCP client":
        "Anthropic, Google, OpenAI 호환 서비스의 API 키, 로컬 Ollama/llama.cpp 서버, 또는 Streamable HTTP MCP 클라이언트",
    "Build from source": "소스에서 실행",
    "<code>py -3.13 -m venv .venv</code>, install <code>requirements.txt</code>, and run <code>.venv\\Scripts\\python.exe -m xyplane</code>":
        "<code>py -3.13 -m venv .venv</code>를 실행하고 <code>requirements.txt</code>를 설치한 뒤 <code>.venv\\Scripts\\python.exe -m xyplane</code>을 실행합니다",
    "Download": "내려받기",
    "XYplane 0.5.3 for Windows": "Windows용 XYplane 0.5.3",
    "XYplane-0.5.3-Setup.exe (install dir, shortcuts, .xyp association, uninstaller)":
        "XYplane-0.5.3-Setup.exe (설치 폴더 선택, 바로가기, .xyp 연결, 제거 프로그램)",
    "Portable": "무설치",
    "XYplane-0.5.3-win64.zip (no install required)": "XYplane-0.5.3-win64.zip (설치 없이 실행)",
    "Checksums": "체크섬",
    "SHA256SUMS.txt published on GitHub Releases": "GitHub Releases에 있는 SHA256SUMS.txt",
    "Verify": "파일 확인",
    "Copy": "복사",
    "Copied": "복사됨",
    "Selected: press Ctrl+C": "선택됨: Ctrl+C를 누르세요",
    "Download Setup.exe (Recommended)": "Setup.exe 내려받기 (권장)",
    "Portable ZIP": "무설치 ZIP",
    "Download link to follow": "내려받기 링크 준비 중",
    "Compare the printed SHA-256 hash against <code>SHA256SUMS.txt</code> attached to each GitHub Release. <code>LICENSE.txt</code> and <code>THIRD_PARTY_NOTICES.txt</code> sit right beside <code>XYplane.exe</code>.":
        "출력된 SHA-256 값을 각 GitHub Release에 있는 <code>SHA256SUMS.txt</code>와 비교하세요. <code>LICENSE.txt</code>와 <code>THIRD_PARTY_NOTICES.txt</code>는 <code>XYplane.exe</code>와 같은 폴더에 있습니다.",

    # Releases
    "Fixed a possible rare crash while a calculation or an Assistant request runs.":
        "계산이나 Assistant 요청을 실행하는 동안 드물게 일어날 수 있던 비정상 종료를 고쳤습니다.",
    "Fixed moving a tab to a new window after an earlier detached window was closed.":
        "떼어 낸 창을 닫은 뒤 다른 탭을 새 창으로 옮기지 못하던 문제를 고쳤습니다.",
    "Memory no longer grows when you open and close tabs, the Plot window, the guides and right-click menus.":
        "탭, Plot 창, 안내, 오른쪽 클릭 메뉴를 열고 닫아도 메모리가 더 늘지 않습니다.",
    "The stdio MCP server no longer keeps a hidden window for every project it opened.":
        "stdio MCP 서버가 연 프로젝트마다 숨은 창을 남겨 두던 문제를 고쳤습니다.",
    "Fixed a rare crash when you clear or set a check in the graph's series list.":
        "그래프의 계열 목록에서 체크를 켜거나 끌 때 드물게 일어나던 비정상 종료를 고쳤습니다.",
    "The MCP server saves relative paths in the real Documents folder, also when Windows keeps it in a synced cloud folder.":
        "Windows가 문서 폴더를 클라우드 동기화 폴더에 두어도 MCP 서버가 상대 경로를 실제 문서 폴더에 저장합니다.",
    "An AI chat (Claude, Antigravity or another MCP client) can build data, graphs and .xyp projects with no window, and see each graph as a picture.":
        "AI 채팅(Claude, Antigravity 등 MCP 클라이언트)이 창 없이 데이터, 그래프, .xyp 프로젝트를 만들고 그래프를 그림으로 확인합니다.",
    "Background mode runs a script on a project from the command line and saves or exports the result.":
        "백그라운드 모드가 명령줄에서 프로젝트에 스크립트를 실행하고 결과를 저장하거나 내보냅니다.",
    "xyplane-cli.exe, a console build for scripts and the MCP server, comes with the installer.":
        "스크립트와 MCP 서버용 콘솔 프로그램 xyplane-cli.exe가 설치 파일에 들어 있습니다.",
    "The Assistant runs several steps for one request with an Anthropic model and asks before it changes anything.":
        "Assistant가 Anthropic 모델로 요청 하나에 여러 단계를 실행하고, 무언가를 바꾸기 전에 물어봅니다.",
    "Browse Analyses lists every analysis with a sample picture and a short tutorial; the new Data reader tool reads values from curves.":
        "Browse Analyses가 모든 분석을 예시 그림과 짧은 설명으로 보여 줍니다. 새 Data reader 도구는 곡선에서 값을 읽습니다.",
    "Safer saving: a backup of the previous file, a lock against two windows, a check before overwriting, and repair of damaged files.":
        "더 안전한 저장: 이전 파일 백업, 두 창에서 동시에 여는 것 방지, 덮어쓰기 전 확인, 손상된 파일 복구.",
    "Fixed standard errors of linear and polynomial fits with large, narrow X values.":
        "X 값이 크고 범위가 좁을 때 선형 및 다항식 피팅의 표준 오차가 틀리던 문제를 고쳤습니다.",
    "An analysis of a graph makes a result graph under it in the project tree and leaves the graph unchanged.":
        "그래프를 분석하면 프로젝트 트리의 그 그래프 아래에 결과 그래프가 생기고, 원래 그래프는 바뀌지 않습니다.",
    "The Analysis &amp; Statistics panel picks analyses in one box; Toughness shades the area by default.":
        "Analysis &amp; Statistics 패널에서 분석을 상자 하나로 고릅니다. Toughness는 기본으로 면적을 칠합니다.",
    "Tidier project tree, tabs, menus and toolbar.": "프로젝트 트리, 탭, 메뉴, 도구 모음을 더 깔끔하게 정리했습니다.",
    "Double Y, Multiple Y Axes, panels, Offset Lines and Waterfall choose the sheet, X and Y of each axis, panel or curve in the Plot picker, from any book.":
        "Double Y, Multiple Y Axes, 패널, Offset Lines, Waterfall을 그릴 때 Plot 창에서 축, 패널, 곡선마다 시트와 X, Y를 고릅니다. 어느 Book의 데이터든 쓸 수 있습니다.",
    "Drag books, graphs and other items onto a folder in the project tree to move them there.":
        "프로젝트 트리에서 Book, 그래프 같은 항목을 폴더로 끌어 옮깁니다.",
    "Toughness can shade the area; analysis fields that need a value glow orange.":
        "Toughness가 면적을 칠할 수 있습니다. 값이 필요한 분석 입력칸은 주황색으로 표시됩니다.",
    "Dense curves draw fast, and the work of a session that ends badly is kept in <code>Documents\\XYplane\\Recovered</code>.":
        "점이 많은 곡선도 빠르게 그립니다. 비정상으로 끝난 작업은 <code>Documents\\XYplane\\Recovered</code>에 남깁니다.",
    "Report view for analysis results: parameters, statistics and ANOVA tables one under the other, with a <code>Report | Data</code> switch.":
        "분석 결과를 보고서로 봅니다. 모수, 통계, ANOVA 표가 차례로 나오고 <code>Report | Data</code>로 전환합니다.",
    "Materials analyses (Elastic Modulus, Offset Yield, Tensile Strength, Toughness), the Rotate 3D tool, and every plot type in the picker drawn.":
        "재료 분석(Elastic Modulus, Offset Yield, Tensile Strength, Toughness)과 Rotate 3D 도구를 넣었습니다. 목록의 모든 그래프를 그립니다.",
    "Hide series without removing them, a Series list in Properties, right-click menus on graph parts, and a draggable legend.":
        "계열을 지우지 않고 숨길 수 있습니다. Properties의 계열 목록, 그래프 요소의 오른쪽 클릭 메뉴, 끌어서 옮기는 범례를 넣었습니다.",
    "UI rebuilt on a shared kit; one project per window with items in folders, and <code>File ▸ New Project</code> opening a new window.":
        "화면을 공통 부품으로 다시 만들었습니다. 창 하나에 프로젝트 하나를 두고 항목은 폴더로 정리합니다. <code>File ▸ New Project</code>는 새 창을 엽니다.",
    "Windows Inno Setup installer (<code>Setup.exe</code>) with install folder choice, <code>.xyp</code> file association, and uninstaller alongside portable ZIP and GitHub Actions CI/Release builds.":
        "Windows 설치 파일(<code>Setup.exe</code>)을 냈습니다. 설치 폴더 선택, <code>.xyp</code> 파일 연결, 제거 프로그램이 있습니다. 무설치 ZIP과 GitHub Actions 자동 빌드도 함께 갖췄습니다.",
    "Unified <code>File ▸ Settings</code> dialog (General, Autosave, Assistant), <code>File ▸ Open Recent</code>, window/panel state persistence, periodic crash-recovery backups, and <code>Help ▸ Open Logs Folder</code>.":
        "설정을 <code>File ▸ Settings</code> 하나로 모았습니다(General, Autosave, Assistant). <code>File ▸ Open Recent</code>, 창과 패널 상태 기억, 주기적인 복구 백업, <code>Help ▸ Open Logs Folder</code>를 넣었습니다.",
    "CLI <code>.xyp</code> / data file startup opening, GitHub Releases update checker (<code>Help ▸ Check for Updates</code>), and updated two-tier app &amp; brand icons.":
        "명령줄에서 <code>.xyp</code>나 데이터 파일을 바로 엽니다. 새 버전 확인(<code>Help ▸ Check for Updates</code>)을 넣고 앱 아이콘과 브랜드 아이콘을 새로 만들었습니다.",
    "Extended graph tools (<code>Zoom</code>, <code>Data reader</code>, <code>Mask/Unmask points</code>), per-point styling (<code>Points</code>), inline legend editing, <code>All series</code> two-level inheritance, hollow markers, 7 fill patterns, and interactive frame minimap dragging.":
        "그래프 도구를 늘렸습니다(<code>Zoom</code>, <code>Data reader</code>, <code>Mask/Unmask points</code>). 점마다 꾸미기(<code>Points</code>), 범례 바로 편집, <code>All series</code>의 두 단계 서식 상속, 속이 빈 기호, 채우기 무늬 7종, 끌어서 옮기는 프레임 미니맵을 넣었습니다.",
    "Publication-grade 2D, statistical, contour, surface, and multivariate plotting with 300 dpi raster and vector PDF export.":
        "논문 수준의 2D, 통계, 등고선, 표면, 다변량 그래프와 300 dpi 이미지 및 벡터 PDF 내보내기.",
    "Live-preview analysis engine covering Curve Fitting, Signal Processing, Calculus, Peaks, Statistics, DOE (including Taguchi L16 Ross defaults), and Reliability.":
        "실시간 미리보기 분석: 곡선 피팅, 신호 처리, 미적분, 피크, 통계, 실험계획(다구치 L16의 Ross 기본값 포함), 신뢰성.",
    "Overview workspace, saved Boards, Full screen presentation, 2×2 split tabs, detached windows, unit conversions, and <code>.xyp</code> project archives.":
        "Overview, 저장하는 보드, 전체 화면 발표, 2×2 분할 탭, 떼어 내는 창, 단위 변환, <code>.xyp</code> 프로젝트 파일.",
    "Built-in Assistant panel and local Streamable HTTP MCP server sharing one Undo-safe, approval-gated command registry, packaged under GPL-3.0.":
        "내장 Assistant 패널과 로컬 Streamable HTTP MCP 서버. 같은 명령을 쓰고 Undo와 승인 규칙도 같습니다. GPL-3.0으로 배포합니다.",

    # Footer
    'Copyright (C) 2026 bokchoichalie. XYplane is free software under the GNU General Public License v3.0 or later (<code>GPL-3.0-or-later</code>); its source repository is <a href="https://github.com/bokchoichalie/XYplane">github.com/bokchoichalie/XYplane</a>. Bundled components including Python, PySide6/Qt, NumPy, and SciPy keep their respective licenses listed in <code>THIRD_PARTY_NOTICES.txt</code> inside the distribution.':
        'Copyright (C) 2026 bokchoichalie. XYplane은 GNU General Public License v3.0 이상(<code>GPL-3.0-or-later</code>)을 따르는 자유 소프트웨어입니다. 소스 저장소는 <a href="https://github.com/bokchoichalie/XYplane">github.com/bokchoichalie/XYplane</a>입니다. 함께 넣은 Python, PySide6/Qt, NumPy, SciPy 등은 각자의 라이선스를 따르며, 배포 파일 안의 <code>THIRD_PARTY_NOTICES.txt</code>에 적혀 있습니다.',
    "Trademarks": "상표",
    "Microsoft and Windows are trademarks of Microsoft Corporation. Qt and PySide are trademarks of The Qt Company Ltd. Anthropic and Claude are trademarks of Anthropic, PBC. Google and Gemini are trademarks of Google LLC. OpenAI and Codex are trademarks of OpenAI. NVIDIA and Nemotron are trademarks of NVIDIA Corporation. Names appear solely to document file formats, runtime environments, and API compatibility; XYplane is not affiliated with or endorsed by any of them.":
        "Microsoft와 Windows는 Microsoft Corporation의 상표입니다. Qt와 PySide는 The Qt Company Ltd.의 상표입니다. Anthropic과 Claude는 Anthropic, PBC의 상표입니다. Google과 Gemini는 Google LLC의 상표입니다. OpenAI와 Codex는 OpenAI의 상표입니다. NVIDIA와 Nemotron은 NVIDIA Corporation의 상표입니다. 이 이름들은 파일 형식, 실행 환경, API 호환을 설명할 때만 씁니다. XYplane은 이 회사들과 제휴하거나 보증을 받은 관계가 아닙니다.",
}

# Text that is the same in both languages: names, file names and what the program itself shows.
SAME = {
    "XYplane", "GitHub", "English", "Assistant", "0.5.3", "Windows 10 / 11, x64", "Setup.exe + ZIP", "GPL-3.0",
    "claude-opus-5-5 · session key", "graph.set_range", "graph.rescale_y", "project.delete_node",
    '({"axis": "x", "min": 0, "max": 25})', '({"name": "Graph 2"})',
    "DOE ▸ Create Design ▸ Full Factorial…",
    "(Get-FileHash .\\XYplane-0.5.3-Setup.exe -Algorithm SHA256).Hash",
    "Authorization: Bearer <session-token>\nContent-Type: application/json",
    "Approve", "Cancel", "Remember key", "Create and edit files", "Code execution and file creation", "github.com/bokchoichalie/XYplane",
}
