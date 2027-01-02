# XYplane 설계

최종 수정: 2026-12-25

## 1. 결정된 사항

### 기본
- 이름: XYplane. 부제: Scientific graphing & analysis.
- 플랫폼: Windows 데스크톱이 기준이다. macOS 15 이상(Apple Silicon)용도 같은 소스로 만든다. Python + PySide6(Qt).
- UI 언어: 영어.
- 테마: light 하나. 브랜드 자산은 용도에 따라 두 벌로 나눈다.
  - OS·창·파비콘 아이콘(작업표시줄·시작메뉴·바탕화면·창·웹 탭): `branding/windows/xyplane-light.ico`(`16`–`256px` 7프레임), `branding/svg/xyplane-app-icon-light.svg`, `branding/png/app/`, `branding/web/`, `docs/favicon.svg`. `tools/app_icon.py`로 생성하며, 원본 4분할 종이비행기(`3.70x`, 기수 `912, 128`) 앞쪽 우하단(`536, 623`)에 배경색 윤곽선으로 분리한 각진 `XY`(`16`–`32px`·`docs/favicon.svg`는 바깥쪽 `24px`/`stroke-width="48"`, `48px` 이상·`xyplane-app-icon-light.svg`는 바깥쪽 `16px`/`stroke-width="32"`)를 배치해 Windows 바탕화면 바로가기 화살표를 피한다.
  - 큰 브랜드 심볼·배너(96px 이상, `About XYplane` 창·`README.md`·문서·인스톨러): `branding/svg/xyplane-icon-light.svg`, `branding/svg/xyplane-logo-light.svg`, `branding/png/light/`. 좌표평면·곡선·종이비행기 전체 로고를 쓴다.
- 프로젝트 파일 확장자: `.xyp`.
- 가져오기: CSV, Excel, `.opju` 파일.
- 도구 막대·메뉴·트리 아이콘: `icons/ui24/`의 SVG 95개. 목록은 `icons/ui24/index.csv`(분류, id, 한국어 이름, 파일)에 있다. 모두 직접 그렸다.
- 아이콘 양식(A안, 선만 쓴다):
  - 선 굵기는 화면에서 1.25 px이다. 아이콘 크기가 달라도 굵기는 같다.
  - 색은 역할로 정한다. frame `#8A9BB2`, ink `#0B2242`, data `#0992AA`, accent `#FF6D1A`.
  - 면은 칠하지 않는다. Area, Fill Between, Integrate만 옅게 칠한다(불투명도 0.14). Heatmap 칸은 색으로 칠한다. 겹침을 가릴 때는 흰색으로 칠한다.
  - 글자 대신 도형을 쓴다. 예외: Set as X, Y, Z는 역할 글자를 선으로 그린다. 시트 머리 행에 보이는 글자와 같게 하기 위해서다.
  - 선 굵기 예외: Bold는 2.4 px, Line Width는 1, 2, 3.5 px다.
  - 축 눈금은 그래프 안쪽을 향한다. 안쪽에 자리가 없으면 눈금을 뺀다. 예: 막대가 X축에 서는 그래프는 X 눈금이 없다.
- 아이콘은 두 벌이다.
  - 24 px: 도구 막대, 메뉴, 트리. 도구 막대 단추는 32 px이다.
    - 목록은 XYplane 명령에서 뽑는다. 이전 프로그램의 도구 막대 목록은 쓰지 않는다(지웠다).
    - `tools/ui_icons.py`로 만든다. 고칠 때는 이 스크립트를 고치고 다시 실행한다. 분류는 Project Tree, File, Edit, Data, Plot, Graph Tools, Analyze, Format, Layout & View, App이다.
    - 새 명령을 만들면 아이콘도 이 스크립트에 더한다.
  - 48 px: 그래프 선택판 타일. `icons/plot48/`의 SVG 44개. `tools/plot_icons.py`로 만든다. 고칠 때는 이 스크립트를 고치고 다시 실행한다.

### 시작 화면 (스플래시)

- 확정안: 목업 Splash의 Background 안. 다른 시안(Large logo, Curve progress, Split, Minimal, Scatter fit, Strip)은 쓰지 않는다.
- 프로그램을 켜면 메인 창이 뜰 때까지 스플래시 창을 띄운다. 메인 창이 뜨면 바로 닫는다. 일부러 기다리게 하지 않는다. 곡선과 비행기 움직임이 있으므로 `QSplashScreen`의 고정 그림 대신 QPainter로 그리는 제목 표시줄 없는 창으로 만든다.
- 600 × 320 px, 화면 가운데, 흰 창. 테두리 #CBD8E6, 모서리 10 px, 두 겹 그림자.
- 왼쪽: 그래프 그림(축, 모눈, 곡선, 비행기). 오른쪽(왼쪽 여백 330 px): 로고 글자(`branding/` logo의 글자 부분), 버전, 지금 하는 일 한 줄과 백분율, accent 진행 막대, 저작권 한 줄.
- 스플래시 그림의 데이터 곡선은 3차 함수 모양으로 한다. 오르다가 봉우리에서 내려가 골을 지나 다시 오른다. 아이콘 1024 좌표에서 봉우리 높이 320, 골 깊이 160이다(`M 238 784 C 262 624, 330 464, 380 464 C 425 464, 475 624, 520 624 C 575 624, 648 468, 676 415`).
- Background 안: 그림은 카드 왼쪽에 380 px로 넣고, 그림 내용을 카드 높이의 가운데에 맞춘다. 그림은 불투명하게 그린다. 민트 그라데이션은 그림 쪽(왼쪽)에만 깔고, 글씨 쪽은 흰 바탕으로 둔다. 그림과 글씨 사이에 위아래가 흐려지는 1 px 세로선을 둔다.
- 움직임: 창이 0.3초 동안 살짝 떠오르며 나타난다. 곡선이 0.9초 동안 그려지고, 이어서 비행기가 나타난다. 진행 막대에는 빛이 지나가는 효과를 넣는다. Windows의 애니메이션 끄기 설정이 켜져 있으면 모두 멈춘다.
- 진행 줄: 왼쪽에 지금 하는 일, 오른쪽에 백분율을 둔다.
- 비행기는 꼬리 끝(686, 396)을 축으로 8.5° 위로 돌려 곡선 끝 방향(약 62°)에 맞춘다. 곡선 끝은 꼬리에서 약 22 단위 떨어진다. `branding/` 파일에는 아직 적용하지 않았다.
- 누르면 숨긴다. 로딩은 계속한다.
- 로딩 오류는 스플래시 안에 문구와 Copy details, Close 단추로 보인다.
- 시작 페이지(Start 탭)는 두지 않는다. 마지막 프로젝트를 다시 열고, 처음이면 빈 프로젝트를 연다.
  - 우선순위: 명령줄 파일 > 복구 백업 > 최근 목록 첫 `.xyp` > 빈 프로젝트. 복구에서 아무것도 되살리지 않으면 최근 `.xyp`를 연다. 명령줄 파일이 실패하면 최근 프로젝트를 열지 않는다.
  - 최근 목록 첫 항목은 창을 만들기 전에 읽는다. 창이 없는 파일을 목록에서 지우기 때문이다. 첫 항목이 데이터 파일이면 열지 않는다.
  - 최근 `.xyp`가 없거나 깨졌으면 모달 없이 상태 줄에 한 줄로 알리고 빈 프로젝트를 둔다.
### 화면 구조 (A안)
- 한 창 구성. 자식 창이 떠다니지 않는다.
- 왼쪽: 프로젝트 트리(폴더, Book, 그래프, 보드, 메모).
  - 한 프로그램에는 프로젝트가 하나다. 트리 맨 위 행은 그 프로젝트 하나뿐이고(`Project` 아이콘: 폴더보다 상위임을 보이는 서류가방), 이름은 저장한 파일 이름(확장자 제외)이며 저장 전에는 Untitled다. 이 행은 이름 바꾸기, 복제, 삭제, 끌기가 되지 않는다. 오른쪽 클릭하면 새 항목 메뉴가 나온다.
  - 프로젝트 바로 밑에는 폴더만 둔다. Book, 그래프, 보드, 메모는 폴더 안에 있다. 작업 폴더가 프로젝트일 때 새 항목은 프로젝트의 첫 폴더에 들어가고, 폴더가 없으면 Folder N을 만들어 넣는다(Undo 한 번). 시작 프로젝트는 Folder 1 > Book 1이다.
  - 파일을 열거나 복구할 때 이 구조로 맞춘다(`model.keep_items_in_folders`). 맨 위에 폴더가 하나뿐이고 그 안에 폴더만 있으면(예전 시작 프로젝트의 Project1) 그 단계를 뺀다. 폴더 밖 항목은 새 Folder N에 모아 첫 항목 자리에 둔다.
  - 묶음은 사용자가 만든 폴더가 맡는다. 그래프는 Book 밑에 두지 않는다. 그래프 하나가 여러 Book을 쓸 수 있기 때문이다.
  - Book과 그래프의 관계는 강조로 보여 준다. Book을 고르면 그 Book을 쓰는 그래프 줄을, 그래프를 고르면 그 그래프가 쓰는 Book 줄을 옅게 강조한다. 그래프 Properties의 데이터 출처 이름을 누르면 그 Book 탭으로 간다. Book을 지우기 전에 그 Book을 쓰는 그래프 목록을 보여 준다.
  - 분석 결과는 원본 그래프 밑에 둔다(예: Stress–Strain ▸ Smooth 1 · of Run 1, Fit 1 · ExpDec1). 그래프 줄은 접을 수 있다. 결과 번호는 그래프마다 1부터 매긴다.
    - 저장 구조는 바꾸지 않는다. 결과 그래프는 원본과 같은 폴더에 들어간다. 트리만 원본 분석 기록(`outputs.graph`)을 보고 결과 그래프를 원본 줄 밑에 들여 쓴다.
    - 원본을 다른 폴더로 옮기면 결과 그래프도 같이 옮긴다. 결과 그래프만 따로 끌어 옮기지는 못한다.
    - 분석을 지우거나 원본 그래프를 지우면 결과 그래프는 남고, 원본 폴더의 보통 그래프 줄로 돌아간다.
  - 패널 제목 줄 오른쪽 끝에 New Folder, New Book, New Graph, New Board 아이콘 단추를 붙여 둔다(24 px, 아이콘 16 px, 사이 간격 0, 오른쪽 여백 8 px). 모든 아이콘에 주황 + 표시가 있어 트리의 항목 아이콘과 구별된다. 같은 명령과 드물게 쓰는 New Note는 File 메뉴와 트리 빈 곳 오른쪽 클릭 메뉴에 있다. 이름은 번호가 겹치지 않게 붙는다.
  - 작업 폴더: 새 항목은 작업 폴더에 들어간다. 폴더를 고르거나 폴더 안 항목을 고르면 그 폴더가 작업 폴더가 된다. 선택이 없어져도(Overview 등) 유지된다. 프로젝트 행이나 트리 빈 곳을 누르면 프로젝트가 작업 폴더가 된다. 작업 폴더는 이름 오른쪽에 청록(`ACCENT`) 점(지름 6 px)을 찍어 표시하고, 포인터를 올리면 "Working folder"를 알려 준다. 주황은 보드에서 고른 그래프 배지에만 쓰므로 행을 칠하지 않는다.
  - 펼침 화살표는 들여쓰기 칸의 오른쪽에 직접 그린다. 화살표와 아이콘 사이는 아이콘과 이름 사이와 같은 8 px이다.
    - 결과 그래프를 가진 그래프는 들여쓰기 칸을 보드 번호 배지에 두므로 화살표를 이름 뒤 8 px에 그린다. 이름이 길면 화살표 자리를 남기고 줄임표로 자른다. 화살표를 누르면 접고 펴며, 두 번 눌러도 이름 바꾸기가 되지 않는다. 그 행의 들여쓰기 칸을 누르면 행을 고른다.
  - 보드 편집기의 그래프 번호 배지(16 px)는 그래프 행의 들여쓰기 칸, 아이콘 왼쪽 4 px에 그린다. 그래프 행에는 화살표가 없어 그 칸이 비어 있다. 아이콘 크기는 늘리지 않으므로 배지가 나타나고 사라져도 트리 행이 움직이지 않는다.
  - Plot으로 만든 그래프는 작업 폴더가 아니라 원본 북과 같은 폴더에 들어간다.
  - 선택: 행 전체 너비를 연한 청록(`ACCENT_BG`)으로 칠하고 왼쪽에 2 px 청록 막대를 둔다. 마우스를 올린 행은 옅은 회색이다.
  - 연결 표시: 북을 고르면 그 북을 쓰는 그래프, 그래프를 고르면 그 그래프의 북과 분석으로 이어진 그래프(원본과 그 위 원본, 결과 그래프와 그 아래 결과)를 청록 ㄷ자 선으로 잇는다. 세로선은 가장 바깥 행의 아이콘 4.5 px 왼쪽(같은 깊이 폴더의 펼침 화살표와 아이콘 사이)에 두고, 가로선은 각 행의 아이콘 1 px 앞까지 긋는다. 들여쓰기는 8 px로, 하위 항목 아이콘의 왼쪽이 상위 아이콘(16 px)의 가운데에 온다. 맨 위 행의 펼침 화살표가 들어가도록 프로젝트 트리의 행은 왼쪽 8 px 여백을 둔다. 연결된 행은 칠하지 않는다. 접힌 폴더 안의 항목은 그 폴더 행에 잇는다.
  - 펼쳐져 있고 항목이 있는 폴더는 열린 폴더 아이콘(`Folder_Open`)을 쓴다.
  - 분석이 만든 결과 그래프는 트리와 편집 탭에서 빨간 곡선 아이콘(`Result_Graph`, `#B42318`, 분석 미리보기 선과 같은 색)을 쓴다. 그 분석 기록이 없어지면 보통 Graph 아이콘으로 돌아간다.
  - 항목을 한 번 누르면 열고, 두 번 누르면 그 자리에서 이름을 바꾼다(Enter로 확정, Esc로 취소, Undo 한 단계). 빈 이름은 무시한다. 창이 잠시 활성을 잃어도 입력 칸은 닫히지 않는다. 폴더도 두 번 누르면 이름 바꾸기이고, 펼치기·접기는 화살표로 한다. 오른쪽 클릭의 Rename과 F2도 대화상자 없이 같은 입력 칸을 연다.
- 가운데: 탭 작업 영역(Book, 그래프, 보드).
- 오른쪽: Properties 패널. 고른 객체(선, 기호, 축, 셀 등)의 속성을 바로 고친다. 확인 버튼이 없다. 모달 대화상자는 최소로 둔다.
  - 속성을 섹션으로 나눈다. Selection 목록 밑에 섹션 이름 단추를 모아 둔다. 이 영역은 스크롤되지 않는다. 단추는 모서리를 조금 둥글린 네모(4 px), 글자는 가운데 정렬이다.
  - 그래프 탭에서는 Selection 드롭다운 바로 위에 "Shown on graph" 목록을 둔다. 그래프에 무엇이 보이는지가 먼저 오고, 그 아래 Selection이 고칠 대상을 고른다. 보이는 레이어의 계열마다 체크와 Y 열의 짧은 이름(B, C)을 앞에 두고 그 뒤에 계열 이름을 쓴다(둘이 같으면 짧은 이름만). 체크가 있고, 체크를 끄면 계열을 숨기고 켜면 다시 보인다(Undo 한 단계). 숨긴 계열은 글자를 흐리게 한다. 레이어가 둘 이상이면 계열을 레이어 아래에 묶는다. 목록은 최대 6줄이고 넘치면 목록 안에서 스크롤한다. 계열이 없으면 목록을 숨긴다.
  - 레이어가 둘 이상이면 Selection 목록도 Plot frame, Legend, All series를 맨 위에 두고, 축과 계열을 "Layer n" 제목 아래에 들여 써서 묶는다. 제목은 회색 semibold이고 고를 수 없다. 축 이름의 레이어 번호("X axis 2")는 닫힌 칸에서도 구분되도록 그대로 둔다.
  - 그래프 오른쪽 클릭 메뉴는 누른 대상에 따라 다르다. 모든 항목은 Undo 한 단계다.
    - 계열: Hide Series, Copy Series Style, Paste Series Style.
    - 축: Rescale Axis(이 축만), Rescale All, Show Grid(주 격자, 체크), Hide Axis(축선·눈금·눈금 값을 끔).
    - 범례: Hide Legend, Show All Entries(범례에서 뺀 항목이 있을 때만 켜짐).
    - 축 상자 안·페이지 빈 곳: Rescale All, Show All Series(숨긴 계열이 있을 때만 켜짐), Add Text(누른 자리에 글자를 넣고 바로 입력), Copy Image, Export….
    - 글자·도형: Edit Text(글자만), Delete.
  - 숨긴 계열(`series[i].hidden`)은 그래프에 남지만 그리기, 범례, 축 자동 범위에서 빠진다. 축 제목은 숨긴 계열을 포함한 레이어의 첫 계열을 따르므로 첫 계열을 숨겨도 바뀌지 않는다. 색과 기호는 계열 번호를 따르므로 다른 계열의 색은 바뀌지 않는다. Selection에서는 계속 고를 수 있다.
  - 모든 단추는 글자 좌우 여백을 같게 둔다(10 px). 단추 폭은 글자에 맞춘다. 여러 단추를 한 줄에 둘 때는 남는 폭을 똑같이 나눈다. 한 줄에 안 들어가면 다음 줄로 넘긴다.
  - 그래프 탭에서 Selection 대상은 축 상자, 축 4개, 범례, 계열이다. 페이지는 대상이 아니다.
  - 여러 축·패널 그래프는 레이어 2부터의 축을 "Y axis 2", "X axis 3"처럼 더한다. 숨긴 축과 패널의 Top·Right 축은 대상이 아니다.
  - 그래프 바깥(페이지 빈 곳, 회색 바탕)을 누르면 그래프 위 선택 표시만 사라진다. Properties는 마지막 대상을 그대로 보여 준다.
  - 한 번에 한 섹션만 보인다. 누른 단추의 섹션만 단추 아래에 나온다. 처음에는 첫 섹션이 보인다.
  - 입력 칸과 선택 목록은 패널 폭에 맞춰 줄어든다. 가로 스크롤은 없다. 넘치는 글자는 말줄임표(…)로 자른다.
  - 마지막에 본 섹션은 객체 종류마다 기억한다. 예: X axis에서 Tick labels를 보다가 Y axis를 고르면 Tick labels가 그대로 보인다.
  - 축은 면마다 따로 고르는 객체다: X axis(아래), Y axis(왼쪽), Top axis, Right axis. Top과 Right는 처음에 X, Y와 같은 눈금 범위를 따르고 숫자는 숨긴다. 눈금, 숫자, 축 선 보이기는 각 섹션의 Show로 정한다.
  - 이전 프로그램의 설정 대화상자 기능은 모두 이 패널로 옮긴다. 별도 고급 대화상자는 두지 않는다.
  - 같은 종류 객체를 여러 개 고르면(Shift+클릭) 공통 값만 보여 준다. 값이 서로 다른 칸은 비워 두고, 고치면 고른 객체 모두에 적용한다.
  - 다른 그래프에 서식을 옮길 때는 Copy Graph Format, Paste Graph Format을 쓴다. 그래프 탭에서는 페이지 막대 왼쪽에 둔다: "Copy format" 글자, [Style|All] 분할 단추, [Paste] 단추. Overview에서는 고른 그래프의 Properties 밑 고정 한 줄에 같은 단추를 둔다.
    - 복사는 고른 객체와 관계없이 늘 그래프 전체를 대상으로 한다.
    - Style은 모양만(글꼴, 선 굵기와 색, 기호, 축 상자 선, 범례 모양), All은 데이터만 빼고 모두(모양에 더해 축 범위, 선형/로그, 눈금 간격, 페이지와 축 상자 크기, 범례 위치) 복사한다. 누르면 바로 복사한다.
    - Paste Graph Format은 복사한 서식이 있을 때만 켜지고, 포인터를 올리면 출처를 보여 준다(예: "Style only from Stress–Strain").
    - 계열 서식은 순서대로 붙인다. 남는 계열은 기본 색 순서를 따른다. 축 제목 글자는 복사하지 않고 모양만 복사한다.
    - Overview에서 여러 그래프를 고르고 Paste Graph Format을 누르면 모두에 적용한다.
- 위: 메뉴(File, Data, Plot, Analyze, Statistics, DOE, Reliability, Help), 도구 막대, 명령 검색(Ctrl+K).
  - Help: Documentation, DOE & Reliability Guides…, Keyboard Shortcuts, Check for Updates, Report a Problem, Open Logs Folder, Search commands, About XYplane. Settings는 File 메뉴 맨 아래(Exit 위)에 둔다.
  - Plot 메뉴에는 그래프 종류 외에 Bar(가로 막대) 항목과 Board 하위 메뉴(배치 방식, 확대·축소, 메모, 보드 복제, Save as board, Paste graph format)를 둔다.
  - Edit 메뉴는 두지 않는다. Undo와 Redo는 메뉴 줄 단추, Cut, Copy, Paste, Delete는 단축키와 오른쪽 클릭 메뉴, Duplicate와 Rename은 프로젝트 트리의 오른쪽 클릭 메뉴, 명령 찾기는 검색 칸(Ctrl+K)이 맡는다.
  - Undo, Redo 단추는 메뉴 줄의 Help 오른쪽에 둔다. 모든 화면에서 같다.
  - 모든 페이지의 도구 막대는 New project, Open, Save | Overview로 시작한다. 그 뒤에 페이지별 단추가 온다.
  - Book 화면 도구 막대: … | Overview | Plot(아이콘 + 글자) | Add column, Set as X, Set as Y, Set as Z, Set as Y error, Set column values | Line, Scatter, Line + Symbol. 축 범위 단추는 그래프 화면에만 둔다.
  - Plot 아이콘은 앱 아이콘의 종이비행기만 단색 네 면으로 그린다.
- 아래: 상태 줄. 고른 열의 개수, 평균, 표준편차를 보여 준다.
- 좁은 창(창 모드, Windows 배율 125%, 150%): 입력 칸과 단추 글자는 줄이지 않는다. 덜 중요한 것부터 접는다. 순서: 그래프를 화면에 맞게 축소 → 픽셀 크기 글자 줄임(…) → 형식 단추를 드롭다운으로 → 도구 막대 넘침 메뉴(») → Project 패널을 아이콘 줄로 → Properties 패널을 아이콘 줄로. Copy와 Export는 항상 보인다. 창 최소 크기는 1024 × 640. Properties 폭은 기본 280 px, 끌어서 240–400 px.
  - 4단계에서 Qt 화면 테스트로 확인한다: 창 폭 1024, 1280, 1600, 1920 px × 배율 100, 125, 150% × 글꼴 2종에서 글자 잘림과 가로 넘침이 없어야 한다.
  - 메인 창의 폭이 Qt 논리 픽셀로 1100 이하면 양쪽 패널을 아이콘 줄로 접는다. Project 단추는 Assistant가 포함된 왼쪽 패널을, Properties 단추는 Analysis가 포함된 오른쪽 패널을 연다. 연 패널은 겹치지 않고 줄 안에 자리를 잡으며, 가운데 작업 영역이 그만큼 좁아진다. 자리가 모자라면 Project 패널이 먼저 최소 폭(160 px)까지 줄고, 그다음 Properties가 줄어든다.
- 모든 탭에 보이는 도구 줄 앞부분: New project·Open·Save | New Book(Ctrl+B)·Import(Ctrl+I) | Overview. Import는 파일 대화 상자 하나로 CSV·텍스트·Excel·.opju를 받고, 확장자로 가져오기 방식과 그 대화 상자를 고른다(`importer.run_import`).
  - New project(Ctrl+N)는 XYplane을 새 프로세스로 하나 더 실행한다(`--new`). 지금 창과 그 프로젝트는 그대로 두므로 저장 확인을 묻지 않는다. 새 창은 시작 프로젝트(Folder 1 > Book 1)로 열고, 복구 백업과 마지막 프로젝트를 열지 않는다.
- Book 도구 줄: 새로·열기·저장 | New Book·Import | Overview Plot(사이 구분선 없음) | 열 단추(Add column, X, Y, Z, YErr, Set values). Plot이 북에서 가장 먼저 하는 일이라 Overview 바로 뒤에 둔다(`add_to_toolbar(..., before=)`).
- 열 머리는 열 글자(A, B, C…, 보통 굵기)와 역할 칩만 보이고, 둘을 묶어 칸 가운데에 놓는다. 열 이름(Name)은 수식과 분석 결과가 쓰는 짧은 이름이라 Properties와 머리 툴팁에서만 보인다.
- 머리 아래 네 줄은 데이터와 구분되게 청록 쪽으로 기운 옅은 민트(`theme.META_BG`, 연두빛이 돌지 않게)로 칠한다. 현재 열의 주황 칠이 그보다 앞선다.
- 편집기 탭 영역은 테두리 있는 판(accent 1 px)이다. 현재 탭은 같은 색 테두리를 두르고(위 선만 3 px. 위 선의 아래 가장자리는 둥근 모서리에서도 굽지 않고 양 끝까지 곧다) 아래가 판으로 열려, 탭과 판이 한 장으로 보인다. 다른 탭은 아래에 같은 선을 그어 판의 윗선이 끊기지 않게 하고, 탭 사이 틈은 두지 않는다.
- 시트의 셀 격자선과 머리 칸 경계선은 `theme.LINE2`(#CBD8E6)로 그린다. 앱의 다른 구분선(`LINE`)보다 한 단계 진해 칸이 잘 보인다.
- 시트 탭 줄은 탭 아래 6 px을 비워 탭의 청록 밑줄이 판 테두리와 겹쳐 보이지 않게 한다. 시트 추가 단추는 탭과 세로 가운데를 맞춘다. 시트 탭 폭은 굵은 이름 기준이어서, 고르면 이름이 굵어져도 잘리거나 폭이 바뀌지 않는다.
- 분석이 쓴 결과 시트(`origin`이 있는 시트)의 탭은 이름 앞에 Result 아이콘(14 px, 간격 5 px)을 붙여 데이터 시트와 구별한다.
- 머리 아래 네 줄은 `Title / Unit / Legend / F(x)=`이다. Title은 축 제목이다(파일 필드 `long_name`). 비어 있으면 Name을 회색으로 보여 주고, 축 제목도 Name을 쓴다. Legend는 범례 글자다(파일 필드 `comments`). 범례는 Legend, 없으면 Title, 없으면 Name을 쓴다(`model.legend_text`). 파일 형식은 바꾸지 않는다.
- 열 역할은 열 머리의 열 글자 옆 역할 칩(X, Y, Z, YErr, Label)으로 표시한다. X가 둘 이상이면 X를 순서대로 X1, X2로 번호 붙이고, Y와 YErr는 왼쪽 X의 번호를 받는다(Y1, YErr2). 첫 X 왼쪽 열과 Z, Label은 번호가 없다(`model.role_tags`).
- 각 Y는 왼쪽에서 가장 가까운 X를 쓴다(`model.x_for`). 선택에 X가 있으면 선택한 X 중에서, 없으면 시트에서 찾는다. 왼쪽에 X가 없으면 첫 X를 쓴다. 그래프 만들기와 분석의 기본 X 입력이 이 규칙을 쓴다.
- 고른 열은 머리와 본문 전체에 옅은 색을 칠한다. 시트 이름은 시트 탭을 두 번 눌러 바꾼다.
- 화면 부품은 `xyplane/ui/kit.py`에 모은다. 목업의 입력 칸, 분할 단추, 섹션 단추 격자(3열 균등), 패널 머리글, Copy·Export 단추, 역할 칩, 번호 배지를 여기서 가져다 쓴다.
- 패널 머리글(PROJECT, ANALYSIS, PROPERTIES, LAYOUT, FIGURE OPTIONS)은 `PANEL_HEAD`(#EDF2F8) 바탕 띠에 INK 제목이다. 패널 안 소제목(COLUMN, VALUES, ASPECT RATIO 등)은 같은 글꼴에 TEXT2, 바탕 없음이다. 접힌 머리글은 아래 줄을 긋지 않는다. 다음 요소가 1 px 줄을 맡아 줄이 겹치지 않는다.
- 패널 경계선은 `PANEL_EDGE`(#8696AC)다. 왼쪽·오른쪽 열은 양옆에 이 테두리를 두르고, 위·아래는 같은 색의 도구 줄 아래 선과 상태 줄 위 선이 맡는다. 패널 사이(ANALYSIS–PROPERTIES, PROJECT–ASSISTANT, LAYOUT–FIGURE OPTIONS–PROPERTIES)도 이 색 1 px 선이다. 머리글 아래 선과 패널 안 구분선은 옅은 LINE이다. 패널 바탕은 흰색(WORK)이다. 오른쪽 세로 분할 손잡이는 접힘 1 px·펼침 5 px이고 줄을 아래쪽에 긋는다. 가운데 줄의 가로 손잡이는 줄을 긋지 않는다.
- 접기 단추는 그린 꺾쇠다(열림 ∨, 접힘 ＞, 10 px, 1.6 px 선). 글꼴 삼각형은 작아서 두 상태가 비슷해 보인다. ANALYSIS와 PROPERTIES 모두 접힌다. 하나가 접히면 다른 하나가 나머지 높이를 갖고, 둘 다 접히면 머리글 두 줄만 위에 남는다. 보드 작업 공간에서 PROPERTIES를 접으면 그 머리글 아래(그래프 Properties, Copy format 줄)만 숨고 LAYOUT·FIGURE OPTIONS는 남는다.
- Properties 이름 칸 폭은 북·그래프·Analysis 모두 84 px다. 이름이 칸보다 길면 자르지 않고 두 줄로 쓴다.
- 오른쪽 패널(Properties, ANALYSIS)의 내용은 양쪽 가장자리에서 14 px 떨어진다. 세로 스크롤 막대는 8 px 얇은 막대이고 오른쪽 여백 14 px 안에 들어간다. 막대가 생기면 내용의 오른쪽 여백을 6 px로 줄여, 막대가 있든 없든 칸, 단추, 목록 줄의 오른쪽 끝이 한 줄에 맞는다. ANALYSIS의 폼은 패널 폭 전체를 쓰고 이 여백을 스스로 둔다.
- ANALYSIS 폼의 체크 박스는 이름 칸을 쓰지 않는다. 상자를 이름 칸 왼쪽 끝에 두고 이름을 상자 옆에 써서, 긴 문장도 잘리지 않는다.
- 그래프 탭은 탭 줄 바로 밑에 페이지 막대를 항상 둔다. 왼쪽에 서식 복사(Copy format [Style|All], Paste), 오른쪽에 내보내기 형식(PNG, TIF, JPG, PDF, SVG), 해상도(dpi. PDF와 SVG에서는 숨긴다), 출력 픽셀 크기, Copy와 Export 단추를 붙여 둔다. 빈 자리는 두 묶음 사이에 둔다. Export와 오른쪽 가장자리 사이는 Copy와 Export 사이와 같은 6 px다. 편집기 탭 줄은 도구 줄 아래 선에서 5 px 띄운다(옆 손잡이 폭과 같다). 편집기 탭의 아이콘과 이름은 Project 트리 줄과 같게 놓는다. 16 px 아이콘을 대문자 높이의 가운데에 맞추고, 아이콘과 이름 사이는 6 px로 고정한다. 탭 폭은 이름의 굵은 글자 폭에 맞춘다. 탭을 끌어 순서를 바꾸는 동안에는 Qt가 그린다. 페이지 폭과 높이는 Properties(Page)에서만 고친다.
  - 막대가 좁아도 입력 칸은 줄이지 않는다. dpi 칸의 폭은 4자에 맞춘다. 자리가 모자라면 먼저 픽셀 크기 글자를 …로 줄인다. 더 좁으면 형식 단추를 드롭다운으로 바꾸고, 그다음 "Copy format" 글자를 숨기고, 마지막으로 Style, All, Paste를 Format 메뉴 단추 하나로 합친다. 넓어지면 차례로 되돌린다.
  - Copy는 누르는 즉시 그래프를 클립보드에 넣는다. 형식과 해상도는 막대의 설정을 따른다. 단추 글자가 잠시 Copied로 바뀐다.
- 그래프 위에 커서를 올려도 색을 칠하지 않는다. 고른 대상만 선택 표시를 그린다. 계열의 선택 표시는 선과 기호 뒤에 그려 계열 색이 그대로 보이게 한다. 막대는 위에 테두리를 그린다.
- 아이콘 단추에 포인터를 0.4초 올리면 설명 상자(옅은 민트 #E8F8F4 바탕, 테두리 #9ADCCF, 남색 #0B2242 글자)가 뜬다. 첫 줄은 이름과 단축키, 둘째 줄은 하는 일이다(예: "Rescale X" / "Fit the X axis to the data").
- 글자와 도형(Text, Line, Arrow, Rectangle, Ellipse)의 서식은 Properties에서만 바꾼다. 도구 막대나 떠 있는 서식 막대는 두지 않는다.
  - 고르면 Selection에 "Text 1", "Arrow 1"처럼 뜬다. 글자는 두 번 누르면 그래프 위에서 내용을 입력한다.
  - Text: Text(글꼴, 크기, 굵게, 기울임, 아래·위 첨자, 그리스 문자, 색. 단추는 Format 아이콘을 쓴다), Box(테두리, 채우기, 안쪽 여백), Position(위치, 회전).
  - Line, Arrow: Line(굵기, 색, 선 모양), Ends(화살촉 시작·끝, 크기), Position(양 끝 좌표).
  - Rectangle, Ellipse: Line(테두리), Fill(색, 투명도), Position(위치, 크기).
  - 여러 개를 고르면 공통 값만 바꾼다. 다른 그래프로는 Copy Graph Format, Paste Graph Format으로 옮긴다.
- 도구 막대의 Data reader 도구: 두 상태가 있다.
  - 자유: 커서 옆 상자에 커서가 있는 레이어의 축 값 X, Y를 보인다. 로그 축은 실제 값으로 읽는다. 레이어 밖이면 상자를 숨긴다.
  - 올라탐: 데이터에서 12 px 안을 클릭하면 가장 가까운 점에 붙는다. 상자에 곡선 이름, 점 번호(1부터), X, Y를 보이고 점에 표시를 그린다. 커서를 움직여도 남는다. 12 px 밖을 클릭하면 "No data nearby"를 1.2초 보인다.
  - 올라탄 상태에서 ←/→는 같은 곡선의 이전/다음 점, ↑/↓는 같은 레이어의 이전/다음 곡선(X가 가장 가까운 점)으로 옮긴다. 끝에서 멈춘다.
  - 다시 클릭(위치 무관)하거나 Esc를 누르면 자유 상태로 돌아간다. 자유 상태에서 Esc와 다른 도구 선택은 모든 표시를 지운다.
- 도구 막대의 Pan and scale 도구: 축 상자는 그대로 두고 보이는 데이터 범위만 바꾼다.
  - 도구는 축 상자 안에서만 작동한다. 축은 끌지 않는다.
  - 축 상자 안을 끌면 데이터가 커서를 따라 움직인다(두 축 모두).
  - 휠은 Y 축만, Shift + 휠은 X 축만 바꾼다. 커서 위치의 값은 그대로 두고 한 칸에 1.15배씩 바꾼다. 휠을 위로 돌리면 확대한다.
  - 브라우저와 OS가 Shift + 휠을 가로 휠로 바꿔 보내도 X 축만 바꾼다.
  - 아이콘: 축 상자 안의 네 방향 화살표. 축 눈금 간격은 원점에서 멀수록 넓어서 축 배율을 나타낸다.
  - 범위는 처음 범위의 1/1000부터 100배까지다. Rescale, Rescale X, Rescale Y 단추는 처음 범위로 돌린다.
  - 눈금 간격은 축의 Step 값이 눈금 3–10개를 만드는 동안 유지한다. 벗어나면 1, 2, 2.5, 5 × 10의 거듭제곱 중 눈금이 6개쯤 되는 간격을 쓴다. 보조 눈금은 주 눈금 사이 가운데다. 숫자의 소수 자리는 간격에 맞춘다.
  - 축 상자 밖의 데이터는 잘라서 그린다. 열은 Y = 0에 선다. 축 Properties의 From, To, Step은 지금 보이는 범위를 보여 준다.
  - Y 축 제목은 가장 넓은 눈금 숫자 바깥으로 물러나서 숫자와 겹치지 않는다.
- Plot frame의 Properties:
  - Frame 섹션: 선 굵기, 색, 네 면. 가로세로 비율은 폭 칸과 높이 칸에 따로 입력하고 Set이나 Enter로 적용한다. 이 줄은 이름 열 없이 패널 폭을 다 쓴다(제목이 이름을 대신한다). 그래서 패널이 가장 좁은 240 px여도 숫자가 잘리지 않는다. 적용하면 폭은 두고 높이를 바꾼다. 비율 상자는 현재 비율로 그린 네모이고, 왼쪽 위에 현재 비율을 적는다. 오른쪽 변과 아래 변의 화살표 단추로 폭과 높이를 2 mm씩 바꾼다. 비율은 0.2에서 5까지다. Reset size는 기본 축 상자 크기로 돌린다.
  - 페이지 크기는 항상 그래프(눈금 숫자와 축 제목 포함)에 네 면의 여백을 더한 크기다. 비율, 폭, 높이를 바꾸면 여백은 그대로 두고 페이지가 같이 늘거나 준다.
  - 여백: Left, Right, Top, Bottom을 mm로 따로 입력한다. 여백은 페이지 끝과 눈금 숫자나 축 제목 사이의 실제 간격이다. 여백을 바꾸면 페이지 크기가 따라 바뀐다. 기본 여백은 기본 페이지에 기본 그래프를 가운데 놓았을 때 남는 간격이다(좌우 30.57 mm, 상하 17.78 mm). Reset margins는 기본 여백으로 돌린다.
  - Position on page 섹션: 페이지 축소도에서 축 상자를 끌어 옮긴다. 화살표 단추로 1 mm씩 옮긴다. 옮길 때는 페이지 크기를 두고 한쪽 여백이 늘면 반대쪽 여백이 준다. 축소도에는 여백을 점선으로, 눈금 숫자와 축 제목이 차지하는 범위를 옅은 면으로 그린다. 정렬은 남는 간격을 나눈다. Center, Middle은 양쪽에 똑같이 나누고, Left, Right, Top, Bottom은 남는 간격을 모두 반대쪽에 둔다. Left, Top, Width, Height를 mm로 입력한다. Reset position은 양쪽 여백을 같게 해서 가운데로 돌린다.
  - Properties Page의 Width, Height는 현재 페이지 크기를 보여 준다. 값을 고치면 늘거나 준 간격을 양쪽 여백에 똑같이 나눈다. 페이지가 커지면 화면에 작게 그리고, 상태 줄의 Zoom 값도 바뀐다.
  - 눈금 숫자와 축 제목은 페이지 밖으로 나갈 수 없다.

### 여러 그래프 보기
1. 탭 분할: 탭을 영역 가장자리로 끌어 놓으면 영역이 나뉜다. 최대 2×2. 영역마다 탭 줄이 있다. 경계를 끌어 크기를 바꾼다.
2. Overview: 도구 막대의 토글 단추(Board 아이콘 + 글자). 꺼짐은 Plot 같은 다른 글자 단추와 같은 색 없는 모양이고, 켜짐만 파스텔 주황 바탕이다.
   - 켜면 페이지 탭 줄이 사라지고 가운데가 작업 공간이 된다. 지금까지 그린 그래프가 놓인다. 배치는 Layout 패널(아래)이 정한다. 기본은 Fit이다.
   - 자르기: Overview와 보드에서는 그래프마다 그래프 상자, 눈금 숫자, 축 제목, 범례(상자 밖에 있을 때)를 묶은 사각형만 보인다. 여백은 0 mm다. 축이나 범례를 바꾸면 사각형도 따라 바뀐다.
   - 탭: Fit과 Grid에서는 작업 공간 바탕이 회색(#E9EEF5)이고 그래프마다 넓힌 칸만 흰색이다. 사각형마다 왼쪽 위에 페이지 탭 모양의 손잡이가 붙는다. 탭에는 그래프 이름과 휴지통 단추가 있다. 탭은 평소 접혀 있다. 대신 칸을 간격의 절반씩 넓힌 영역의 왼쪽 위 모서리에 16 px 번호 네모가 있다. 번호는 판에서의 순서(1부터)이고, 색은 강조색(#0992AA), 선택된 그래프는 보조 강조색(#FF6D1A)이다. Overview와 Board의 Project 패널도 판에 있는 그래프 행의 아이콘 왼쪽에 같은 번호와 색을 보인다(Free 포함). 포인터가 그래프나 탭 자리 위에 있거나, 탭을 끌거나, 키보드 포커스가 들어오면 이름과 휴지통이 있는 탭으로 펼쳐진다. 펼친 탭은 번호 네모가 있는 모서리 위로 올라와서 번호를 가리지 않는다. 탭을 누르면 그 그래프를 고른다. 탭을 끌어 다른 그래프 칸에 놓으면 두 그래프가 자리를 바꾼다. 빈 칸에 놓으면 마지막 자리로 옮긴다. 트리에서 끌어 놓으면 놓은 칸에 끼워 넣는다.
   - 휴지통은 그 그래프를 이 Overview나 보드에서만 뺀다. 프로젝트의 그래프는 지우지 않는다. 다시 넣으면 고친 내용이 그대로 있다.
   - 프로젝트 트리의 그래프 항목을 작업 공간에 끌어 놓으면 그 그래프가 들어간다. 이미 있는 그래프는 놓은 자리로 옮긴다.
   - Free의 창은 제목 줄을 끌어 옮긴다. 작업 공간 가장자리나 다른 창 가장자리에서 8 px 안이면 붙는다. 작업 공간 밖으로 나가지 않는다. 제목 줄에도 휴지통 단추가 있다.
     - 작업 공간은 지금 보이는 판 영역이다. 가로와 세로를 따로 보고, 끄는 창 묶음의 변을 가장 가까운 변 하나에 붙인다(같은 변, 마주 보는 변).
     - 붙을 변이 없으면 8 px 격자에 맞춘다. Alt를 누르고 끌면 붙지도 격자에 맞추지도 않는다.
     - 이미 밖에 걸친 창은 안쪽으로만 움직인다. 작업 공간보다 큰 창은 왼쪽·위 변만 안에 두고, 오른쪽·아래에 40 px의 잡을 자리를 남긴다.
     - 크기를 바꿀 때는 붙지 않는다.
   - Overview 도구 막대: New project, Open, Save | Overview | Save as board | 그래프 탭과 같은 단추. 그래프 단추는 고른 그래프에 작용한다.
   - 창의 제목 줄을 누르면 그 그래프를 고른다. 처음에는 첫 그래프를 고른다. 고른 창은 맨 위로 올라온다.
   - Properties 패널은 고른 그래프의 Properties를 그래프 탭과 똑같이 보여 주고 고친다. 고친 내용은 그 그래프에만 적용된다. Overview 자체의 Properties는 아직 두지 않는다.
   - 고르지 않은 창은 선택 표시와 입력 중인 글자를 두지 않는다. 그 창을 처음 누르면 창을 고르고, 그래프 안은 그래프 탭의 첫 클릭처럼 계열만 고른다. 점은 다음 클릭에 고른다.
   - Save as board는 지금 배치를 새 보드로 저장해 프로젝트 트리에 추가한다(Board 2, Board 3…).
   - 끄면 켜기 직전 페이지로 돌아간다.
   - Overview는 도구 막대 단추와 메뉴로만 연다. 프로젝트 항목이 아니라서 트리에 두지 않는다. Overview가 켜지면 트리의 선택을 지운다. Overview는 페이지 탭으로 열리지 않는다.
   - Layout 패널: Overview와 보드 탭에서 Properties 위에 둔다. 제목 줄 단추로 접고 편다. 순서는 LAYOUT, FIGURE OPTIONS(폭 프리셋, Panel letters, Selected graphs only. 처음에는 접힘), PROPERTIES다. 패널은 스크롤 없이 한 번에 보인다. 확대·축소, 메모, 보드 복제, Save as board, 여러 그래프에 Paste는 도구 막대와 Plot › Board 메뉴에 둔다. Overview와 각 보드는 배치를 따로 기억한다. Save as board는 배치 방식, 열, 행, 창 자리와 크기를 함께 저장한다.
     - Fit과 Grid는 모든 그래프를 같은 배율로 그린다. 글자 크기와 선 굵기가 같아야 비교하기 쉽다. Horizontal offset과 Vertical offset(mm, 기본 5)은 그래프 사이 간격이다. 판 가장자리에도 같은 간격을 둔다. 두 모드가 같은 값을 쓴다. 그래프 박스(축 상자) 테두리끼리 정렬한다. 같은 열은 박스 왼쪽 변, 같은 행은 박스 위쪽 변이 맞는다. 칸 폭은 모든 그래프의 최대 왼쪽 여백(눈금 숫자, 축 타이틀) + 최대 박스 폭 + 최대 오른쪽 여백이고, 높이도 같은 방식이다. 칸에 탭은 넣지 않는다. 탭은 그래프 영역 바로 위, 위쪽 간격 안에 그린다. 판 맨 위에는 탭 높이만큼 자리를 둔다. offset이 탭보다 작으면 탭이 위 그래프에 겹칠 수 있다. 스크롤하지 않으면 Fit, Grid, Full screen 모두 빈 칸을 포함한 칸 묶음을 판 가운데에 놓는다. 그래서 행과 열이 같으면 Fit과 Grid 사이를 바꿔도 그래프가 움직이지 않는다. 스크롤하는 Grid는 스크롤 방향으로 간격만큼 떨어진 곳에서 시작하고, 다른 방향으로는 가운데에 놓는다.
     - Fit: 모든 그래프가 한 화면에 들어가도록 열과 행을 정한다. 그래프가 가장 크게 보이는 조합을 고른다.
     - Grid: 열과 행(1–8)을 입력한다. 배율은 min(열, 행)개 칸이 작업 공간에 들어가게 정한다. 행이 많으면(예: 2×6) 가로를 채우고 아래로 스크롤한다. 열이 많으면(예: 6×2) 세로를 채우고 오른쪽으로 스크롤하며, 열 순서로 채운다. 같으면 화면에 꼭 맞는다. 빈 칸은 점선 상자로 그린다. 스크롤은 한 방향으로만 생긴다.
     - Free: 창을 계단식으로 놓는다. 창 크기는 작업 공간의 약 60%이고, 고른 창이 맨 앞 마지막 자리에 온다. 창 오른쪽 아래 모서리를 끌어 크기를 바꾸면 그래프 배율이 따라 바뀐다. 최소 200 × 150 px.
     - Fit에서는 Columns, Rows를 숨기고 Grid에서만 보인다.
     - 그림으로 저장: Layout 패널의 Full screen 아래에 Copy와 Export… 단추, 형식(PNG, TIF, JPG, PDF, SVG), dpi(기본 300, 1–2400. PDF와 SVG에서는 숨긴다), 출력 크기(mm, px)를 둔다. 그림은 지금 배열(Free는 Fit 배열)을 실제 크기로 놓는다. 그래프는 페이지 mm, 간격은 offset mm이고, 박스 테두리 정렬은 화면과 같다. 범위는 그래프가 있는 넓힌 칸의 묶음이다. 바탕은 흰색이고, 탭, 번호, 점선은 넣지 않는다. 형식과 dpi는 Overview와 Board가 따로 기억한다.
     - Full screen: 앱이 OS 전체 화면이 된다. 메뉴, 도구 막대, 탭 줄, 양쪽 패널, 상태 줄을 숨기고 지금 판의 배열(Fit이나 Grid의 행, 열, 순서. Free는 Fit 규칙)을 그대로 쓴다. 그래프가 있는 칸(간격 절반씩 넓힌 영역)을 묶어 화면에 맞추고 가운데에 둔다. 배경은 회색(#E9EEF5)이고, 그래프 영역만 흰색이다. 탭, 번호, 점선, 창 제목 줄, 테두리, 선택 표시는 그리지 않는다. 휠은 포인터 중심으로 1.1배씩 확대한다(0.5–8배). 5 px 넘게 끌면 화면을 옮기고, 묶음은 가로세로 80 px 이상 화면에 남는다. Full screen은 보기 전용이다. 그래프 안 빈 곳을 눌러 그래프를 고르는 기능은 두지 않는다. Fit to screen 단추와 0 키가 처음 크기로 되돌린다. 다시 들어가면 처음 크기다. Esc나 오른쪽 위 Exit full screen 단추로 나가면 원래 배치로 돌아간다.
3. 보드 탭: 프로젝트 항목으로 저장되는 작업판. 트리의 보드 항목을 누르면 페이지 탭으로 열린다. Overview와 같은 작업 공간과 Layout 패널을 쓴다. 보드 탭에서 Overview 단추는 꺼짐 상태다. 그래프나 폴더 안 항목 중 원하는 것만 골라 배치한다. 새 보드는 빈 판, 기존 보드 복제, Overview의 Save as board로 만든다. 만든 뒤에는 자유롭게 바꾼다. 그래프 카드를 자유롭게 놓고 크기를 바꾼다. 확대, 축소, 전체 맞춤, 메모 카드를 지원한다. 카드를 두 번 누르면 그 그래프 탭이 열린다. 카드는 실제 그래프라서 데이터를 고치면 바로 바뀐다.
4. 탭 떼어 내기: 탭을 창 밖으로 끌면 별도 창이 된다. 모니터가 여러 대일 때 쓴다.
   - 떼어 낸 창도 오른쪽에 ANALYSIS(처음에는 접힘)와 PROPERTIES를, 아래에 상태 줄(메시지, 고른 열 통계, 줌)을 따로 둔다. 줌 단축키는 지금 편집 중인 창에 작용한다.
   - 분석은 그 창의 그래프나 Book이 대상일 때만 그 창의 ANALYSIS에 펼친다. 상태 메시지는 지금 활성 창의 상태 줄에 뜬다.
5. Figure: 그래프 여러 개를 (a), (b), (c) 패널로 묶어 한 그림으로 내보낸다. 단위는 mm다. 기본 폭은 90 mm, 180 mm다.

그래프를 그리는 코드는 하나다. 탭, 보드, Figure가 같이 쓴다.

### 데이터 시트
- Book 하나에 시트가 하나 이상 있다. Book 탭 아래쪽에 시트 탭을 둔다.
- Excel 파일 하나는 Book 하나로, 그 안의 Excel 시트는 시트로 가져온다. `.opju`의 Book과 시트도 같은 구조로 가져온다.
- 머리 행: 열 글자와 역할, Long name, Unit, Comments, F(x)=.
- 단위 행은 Unit 하나만 둔다. 직접 입력하거나 목록에서 고른다. 목록은 단위 종류(힘, 응력, 길이 등)별로 묶는다.
- 같은 종류의 단위로 바꿀 때(N→kN) 값을 환산할지(Convert values), 단위 글자만 바꿀지(Label only) 고른다.
- 다른 종류로 계산할 때(N→MPa)는 F(x)= 행으로 새 열을 만든다. 원본 열은 남긴다.

### 수식 (F(x)=)
- 열 단위 계산식이다. 코드는 `xyplane/formula.py`.
- `eval`을 쓰지 않는다. `ast`로 해석하고, 허용한 구문과 함수만 실행한다.
- 열 이름을 바로 쓴다: `A * 2`, `sin(B)`, `(B - mean(B)) / std(B)`.
- 긴 이름은 중괄호로 쓴다: `{Stress} / {Area}`. 중괄호 안은 긴 이름을 먼저 찾고, 없으면 열 이름을 찾는다.
- 연산: `+ - * / % **`. `^`도 거듭제곱이다. 비교 `< <= > >= == !=`, `and`, `or`, `not`.
- 조건: `where(A > 0, A, 0)`. 행 번호: `i`(1부터).
- 함수: sin, cos, tan, asin, acos, atan, atan2, sinh, cosh, tanh, exp, log, log10, log2, sqrt, abs, floor, ceil, sign, round, isnan, where.
- 집계: mean, std(표본, n-1), median, sum, min, max. NaN은 빼고 계산한다. 결과는 모든 행에 같은 값이다.
- 상수: pi, e, nan, inf.
- 열 이름이 `i`나 상수와 같으면 열을 쓴다.
- 결과 행 수는 참조한 열 중 가장 긴 열의 행 수다. 짧은 열의 빈 행은 NaN이다. 열을 참조하지 않으면 시트의 행 수를 쓴다.
- log(0)은 -inf, 0/0은 NaN이 된다. 계산을 멈추지 않는다.
- 다른 식 열을 참조하면 의존 순서대로 계산한다. 순환 참조와 오류는 열마다 알린다. 오류 열에 의존하는 열도 오류로 둔다.
- 식 열의 계산 값도 `.xyp`에 저장한다.

### 그래프 그리기
- 도구 막대의 Plot 버튼이나 Plot 메뉴를 누르면 그래프 선택판이 뜬다. 모달이 아니다.
- Plot 메뉴: Plot…(선택판을 연다), 선택판 분류와 같은 하위 메뉴(Recent, 2D, Multi-axis & Panels, Statistics & Quality, Contour & 3D, Special Coordinates), Add Data to Graph….
  - 하위 메뉴에서 종류를 고르면 선택판 없이 고른 열로 바로 그린다. 고른 열로 그릴 수 없는 종류는 흐리게 둔다.
  - Add Data to Graph…는 지금 그래프에 계열을 더한다. 프로젝트 트리에서 열을 그래프로 끌어 놓아도 같다. 그래프 목록은 이름만 보여 주고, 같은 이름의 그래프가 둘 이상일 때만 이름 뒤에 폴더 경로를 붙인다(예: Dup (Folder 1/Runs)).
- 선택판 위쪽에 고른 열과 역할을 보여 준다. 오른쪽에 실제 데이터로 그린 미리보기를 둔다.
  - 고른 열마다 칩(`A · X`, `C · YErr ✓`)을 둔다. 칩을 눌러 그 열을 빼거나 넣는다. X 칩과 마지막 남은 Y 칩은 뺄 수 없다. 시트에서 고르지 않은 YErr, Z 열은 꺼진 칩(+)으로 보인다. 칩이 많으면 칩 줄을 가로로 스크롤한다.
  - 미리보기 아래 Options에 고른 종류의 옵션을 둔다. Error bars(Bars, Band), Size by, Color by, Display(Points, Density), Line Series의 Color by. 고른 열로 쓸 수 없는 옵션은 흐리게 둔다.
- 쓸 수 없는 그래프는 흐리게 두고 이유를 보여 준다. 예: "Needs a Z column."
- 분류: Recent, 2D, Multi-axis & Panels, Statistics & Quality, Contour & 3D, Special Coordinates.
- 같은 그래프의 변형은 종류로 나누지 않는다. Properties 패널의 옵션으로 둔다.
- 계열의 Properties에서 Plot type 섹션으로 그래프 종류를 바꾼다. 선택판과 같은 분류(2D, Multi-axis & Panels, Statistics & Quality, Contour & 3D, Special Coordinates)를 늘 모두 보여 준다. 분류마다 제목, 아이콘 타일(3열), 쓸 수 없는 이유를 차례로 둔다. 분류를 고르는 칸은 두지 않는다.
  - 쓸 수 있는지는 계열이 쓰는 Book의 열로 정한다. 쓸 수 없는 타일은 흐리게 두고, 이유를 타일 밑에 적는다. 예: "Line Series needs a Label column to split the curves into groups. This book has none."
  - X와 Y 하나로 그리는 6종(Line, Scatter, Line + Symbol, Drop Lines, Area, Column)은 늘 쓸 수 있다.
  - Fill Between, Floating Column은 Book에 다른 Y 열이 있어야 한다. 고르면 그 열을 Second Y로 쓰고 Data 섹션에 보여 준다.
  - Grouped Columns는 Y 열이 2개 이상이어야 한다. 고르면 그 Y 열들의 계열을 모두 Grouped Columns로 바꾸고 나란히 놓는다.
  - Line Series는 Label 역할 열이 있어야 한다. 그 열로 곡선을 나눈다.
  - 2D 밖의 종류도 Book에 필요한 열이 있으면 바꿀 수 있다. 예: 3D와 등고선은 Z 열, Grouped Box와 Pareto는 Label 열, Multiple Y Axes는 Y 열 3개 이상, Scatter Matrix와 Parallel Plot은 숫자 열 3개 이상, Vector와 3D Vector는 각도와 길이 열, Ternary Contour는 성분 열 3개와 값 열이 필요하다. 2D 밖으로 바꾸면 레이어의 축이 바뀐다고 타일 밑에 적는다. Z 열은 Data 섹션에 보여 준다.
  - 통계 그래프로 전환할 때 선택한 계열의 원본 시트에서 열을 고른다. 그래프와 탭을 유지하고 계열 전체와 축을 새 종류로 바꾼다. Undo 한 번으로 원래 계열과 축을 되돌린다. Overview에서 전환한 직후에는 프로젝트 Undo가 동작하고, 배치를 고치면 Overview Undo로 돌아간다.
  - 종류마다 섹션이 바뀐다. Symbol(점이 있는 종류), Line(선이 있는 종류), Drop lines(Drop Lines), Fill(면과 막대), Columns와 Border(막대 종류). Bar(가로)와 Stacked는 Columns 섹션의 옵션이다.
    - Drop lines: Drop to(X axis, Y axis, Both axes), Width, Style. 색은 계열 색이다.
    - Columns: Width, Direction(Vertical (Column), Horizontal (Bar)), Stack on the series before. 옛 `bar` 종류는 Horizontal인 Column으로 읽는다.
    - Border: Color, Width, Style. Line 섹션과 따로 저장한다(`border_color`, `border_width`, `border_dash`). 이 값이 없는 옛 파일은 Line 굵기로 그린다.
- 오차 막대: 그릴 때 고른 열에 YErr 열이 있으면 처음부터 오차 막대를 그린다(위 "오차" 항목). Properties의 Error bars 섹션은 나중에 더하거나 숨기는 곳이다. Y error 칸에서 같은 Book의 YErr 열을 고르거나 None으로 뺀다. Show를 끄면 열 연결은 두고 그리지만 않는다. Data 섹션에 Y error 열(숨김이면 hidden)을 보여 준다. 모양은 Bars(막대와 끝선)와 Band(띠) 중에서 고른다. 방향(위아래, 위, 아래), 끝선 폭, 선 굵기, 색을 정한다. 막대 그래프는 막대 끝에 그린다. Fill Between과 Floating Column에는 이 섹션이 없다.
- 점 하나만 꾸미기: 점이나 막대가 점마다 하나씩 그려지는 종류(Scatter, Line + Symbol, Drop Lines, Column, Grouped Columns, Floating Column)에서 쓴다.
  - 그래프에서 점을 처음 누르면 계열을 고른다. 고른 계열의 점을 한 번 더 누르면 그 점만 고른다. 다른 계열의 점을 누르면 그 계열을 고른다.
  - Properties는 Point 패널로 바뀐다. 경로 끝에 "› Point n"을 붙인다. Point 섹션은 계열, 번호, X, Y와 두 버튼(계열 전체 고르기, Use series style)을 보여 준다.
  - 점은 모양(Square, Circle, Up triangle, Down triangle, Diamond), 크기, 색을 따로 가진다. 막대는 채움 색만 따로 가진다. 정하지 않은 값은 계열 값을 따른다.
  - 따로 꾸민 점은 데이터 행 번호에 붙는다. 종류를 바꿔도 남는다. 점이 없는 종류(Line, Area 등)에서는 그리지 않는다.
  - 계열 Color 섹션에 따로 꾸민 점 수를 적고, Clear point styles로 모두 지운다.
  - 선택 표시는 그 점이나 막대 하나만 감싼다. 범례는 계열 스타일을 따른다.
- 범례 항목: 범례 Properties의 Items 섹션에서 고친다. 계열마다 한 줄이다.
  - 한 줄에 Show 체크, 글자 칸, 위아래 화살표가 있다. Show를 끄면 범례에서만 빠지고 계열은 그린다.
  - 글자의 처음 값은 계열 Y 열의 Comments다. Comments가 비어 있으면 열 이름(B, C, D …)을 쓴다. 칸을 비우면 이 처음 값으로 돌아간다.
  - 화살표는 범례 안 순서만 바꾼다. 그리는 순서는 바꾸지 않는다.
  - 범례를 고른 상태에서 그래프의 범례 글자를 누르면 그 자리에서 바로 입력한다. Enter나 Esc로 끝낸다.
  - Pointer 도구에서 범례 위에 커서를 두면 편 손 커서가 된다. 누르면 범례를 고르고 쥔 손 커서로 바뀐다. 누른 채 끌면 범례가 따라 움직인다. 한 번 끌기는 Undo 한 번이다. 끈 자리는 Place "Where dragged"(`free`)와 축 상자 왼쪽 위에서 범례 왼쪽 위까지의 거리(`legend.x_mm`, `y_mm`)로 저장한다. 축 상자가 움직이면 범례도 따라 움직인다. 누르기만 하고 움직이지 않으면 아무것도 바꾸지 않는다.
  - 범례 상자는 보이는 줄 수와 가장 긴 글자에 맞춰 커지고 줄어든다. 폭은 109 pt보다 작아지지 않는다. 보이는 줄이 없으면 상자도 그리지 않는다.
  - Reset items는 글자, Show, 순서를 처음으로 되돌린다.
- 색 고르기: 계열과 점 하나의 Color 섹션은 같은 패널을 쓴다. 위에서 아래로 다음 순서다.
  - 지금 색 견본, Hex 입력칸, 스포이트 단추. 스포이트는 모든 화면을 찍어 그 그림으로 화면을 덮고, 포인터 옆에 확대 창과 Hex 값을 보인다. 누르면 그 색을 쓰고 Esc나 오른쪽 단추로 취소한다. XYplane 밖의 색도 고를 수 있다. 웹 버전은 브라우저의 스포이트를 쓰고, 없는 브라우저에서는 단추를 두지 않는다.
  - 프리셋 줄: Default(기본 12색), Grays, Shades of this color(지금 색의 색상과 채도로 밝기만 12단계). Rainbow, Pastel, Deep은 벌집과 색이 겹치므로 All series의 색 목록에만 둔다.
  - Fine steps: 육각형 127칸 벌집. 가운데가 흰색이고 바깥으로 갈수록 채도가 오르며, 각도가 색상이다. 맨 바깥 줄은 어두운 색이다. 색은 계산해서 만든다. 고른 칸은 테두리로 표시한다.
  - Custom: 채도·밝기 사각형(누르거나 끌기), 색상 슬라이더. 회색에서는 슬라이더가 마지막 색상을 유지한다.
  - 정해진 말과 직접 고른 색을 함께 쓰는 칸(오차 막대, 막대 테두리, 기호)은 목록 옆에 색 단추를 둔다. 단추로 고르면 목록에 Custom으로 보인다.
  - 기호 색: Line + Symbol과 Drop Lines는 Symbol 섹션의 Color에서 선과 다른 색을 준다(`marker_color`). 따로 정한 기호 색은 계열 색을 바꿔도 남는다.
  - 축 제목 색은 축의 Title 섹션(`x_title_color`)에서 정한다. 비어 있으면 축 색이나 글자 색을 따른다. 범례는 Text color, Frame color, Background(기본 끔)와 Fill color를 둔다.
- 통계 그래프 색: Plot frame의 Colors 섹션에 요소마다(상자, 바이올린, 기준선, 누적선 등) 색 칸을 두고, 아래에 All series와 같은 색 묶음을 둔다. `stat_plot["colors"] = {요소 키: hex}`로 저장한다. 열을 나타내는 요소의 키는 열 id라서, 다른 열이 비어 순서가 바뀌어도 색이 열을 따라간다. 종류 모듈은 `PlotData.color(key, label, automatic)`으로 색을 묻는다.
- 높이 색: Plot frame의 Color scale 섹션에서 그래프마다 하나를 고른다(`color_scale = {map, reverse}`, `xyplane/plot/color_scale.py`). Contour, Heatmap, 3D, 2D Kernel Density, Parallel, Color by가 함께 쓴다. 높이로 칠하는 것이 없으면 섹션을 숨긴다. 기본은 Spectrum이다. 나머지는 OKLCH로 계산한다. Blue to yellow, Red to yellow, Blues, Grays는 밝기가 한 방향으로 변해 흑백 인쇄와 색각 이상에서도 읽힌다. Blue and red, Purple and green은 범위의 가운데가 가장 밝다. Density 표시는 이 색을 쓰지 않는다.
- All series: Selection 목록의 한 항목이다. 레이어의 모든 계열에 한 번에 적용하는 값을 둔다.
  - 섹션: Series(계열마다 모양 견본, 이름, 플롯 종류, 그 종류에 맞는 요약, 어디서 온 값인지, Edit, Use All series), Plot type(계열과 같은 타일 판. 자기 종류를 가진 계열은 그 종류를 유지한다고 위에 적는다), Color(색 목록을 고른다. 계열 순서대로 목록의 색을 받는다), Symbol, Line, Columns, Fill, Error bars.
  - 섹션은 쓰이는 플롯 종류에 따라 보인다. 어느 한 계열이라도 그 요소를 그리면 보인다. Symbol은 심볼, Line은 선, Columns는 막대, Fill은 선 아래 채움(Area, Fill Between), Error bars는 오차 막대를 그리는 종류일 때다. 그리지 않는 요소의 설정은 보이지 않는다.
  - Symbol: 미리 정한 순서는 두지 않는다. 사용자가 심볼 목록을 직접 만든다. 계열은 목록 순서대로 심볼을 받고, 계열이 더 많으면 목록 처음으로 돌아간다. 심볼이 하나면 모든 계열이 같은 심볼을 쓴다.
    - 행마다 견본, 번호, 받을 계열 이름(없으면 Next series), 위·아래 이동, 지우기, 그리고 Shape, Fill, Pattern 선택을 둔다. 목록은 최대 10개다. 새 행은 목록에 없는 모양으로 시작한다.
    - Fill: Solid(계열 색으로 채움, 테두리 없음), Light(옅은 계열 색), White, None(비침). Solid가 아니면 계열 색 테두리를 그린다.
    - Pattern: None, Horizontal, Vertical, Diagonal, Back diagonal, Grid, Diagonal cross, Dots. 무늬는 심볼 외곽선 안에서 잘린다. 간격은 심볼 크기에 비례한다. Solid 위의 무늬는 흰색, 나머지는 계열 색이다.
    - 크기는 모든 계열에 같이 적용한다. 아래에 계열마다 받은 심볼을 적는다.
    - 계열 패널의 Symbol 섹션에서도 Shape, Size, Fill, Pattern을 계열 값으로 정한다. 점 하나에 색을 따로 주면 계열의 Fill과 Pattern을 그 색으로 그린다.
  - Line: 굵기, 그리고 사용자가 만드는 선 스타일 목록. 목록은 심볼 목록과 같은 방식이다(차례대로 받음, 이동, 지우기, 추가, 최대 10개, 새 행은 목록에 없는 스타일). 스타일은 Solid, Dash, Dot, Dash-dot, Long dash다. 점선 간격은 선 굵기에 비례한다.
  - Columns: 폭(간격 대비 %), 그리고 테두리. 테두리는 선처럼 색(Black, Series color, None), 굵기, 스타일 목록을 둔다. 스타일 목록은 선 스타일 목록과 같은 방식이다. 견본은 계열 색으로 채운 작은 막대에 테두리 색과 스타일을 그린다. Fill: 불투명도. Error bars: 계열마다 쓰는 오차 열, 모든 계열에 오차 열 넣기, 보이기, Bars 또는 Band, 끝선 폭(0이면 끝선 없음), 선 굵기, 색(Series color, Black).
  - 모든 계열에 오차 열 넣기: 계열마다 Y 열 오른쪽에서 다음 Y 열 전까지 첫 YErr 열을 붙인다. 이미 오차 열이 있거나 Fill Between, Floating Column인 계열은 건너뛴다. 상태 줄에 붙인 수를 알리고, Undo 한 번으로 되돌린다. 붙일 계열이 없으면 단추를 숨긴다.
  - 계열 패널도 같은 값을 쓴다: Line의 Style, Columns의 Width, Border의 Color·Width·Style, Fill의 Opacity, Error bars의 끝선 폭·선 굵기·색. Grouped Columns의 폭은 묶인 모든 계열에 함께 적용한다.
  - 계열에서 오차 열을 새로 넣으면, All series가 오차 막대를 숨겨도 그 계열은 보인다.
  - 값은 두 단계다. 계열에서 직접 정한 값이 있으면 그 값을 쓰고, 없으면 All series 값을 쓴다. 그래서 All series를 정한 뒤 한 계열을 고치면 그 계열만 바뀌고, 그 뒤에 All series를 바꿔도 그 계열의 직접 정한 값은 남는다.
  - 플롯 종류도 같은 두 단계를 따른다. 계열에서 종류를 고르면 그 계열만 바뀐다. Grouped Columns는 어느 쪽에서 골라도 모든 계열이 나란히 선다.
  - 계열의 Plot type, Color, Symbol, Line, Columns, Border, Fill, Error bars 섹션 맨 위에 값의 출처(All series 또는 이 계열)를 적는다. 직접 정한 값이 있으면 Use All series 버튼으로 되돌린다. All series의 Series 섹션에서 계열별 또는 모든 계열을 한 번에 되돌린다.
  - 점 하나의 스타일은 이 두 단계보다 우선한다.
  - All series를 고르면 그래프의 모든 계열을 강조한다.
- 페이지 막대 버튼: Copy는 흰 바탕에 강조색(`#0992AA`) 테두리, Export는 흰 바탕에 보조 강조색(`#FF6D1A`) 테두리. 두 버튼의 글자는 같은 글자색(`#0B2242`)이다.
- 2D는 10종이다: Line, Scatter, Line + Symbol, Line Series, Drop Lines, Area, Fill Between, Column, Grouped Columns, Floating Column.
  - 오차: 고른 열에 YErr 역할 열이 있으면 오차를 자동으로 그린다. 막대와 띠 중에서 고른다.
  - 점 크기와 색: Scatter의 Size by, Color by 옵션으로 정한다. Line + Symbol도 같다.
    - Size by: Z 열 범위를 기호 크기의 0.4–2.0배로 바꾼다. 크기 범위는 축 상자 오른쪽 아래에 한 줄로 적는다.
    - Color by: Z 값을 높이 색(Contour와 같은 색)으로 칠하고, 축 상자 오른쪽 위에 색 막대를 둔다.
    - Z 열이 없거나 숫자가 아니면 보통 기호로 그린다. 범례는 바뀌지 않는다.
  - 밀도 표시: Scatter의 Display 옵션(Points, Density)으로 정한다. Density는 점마다 주변 점 밀도로 색을 칠하고 "Color: point density"를 적는다.
  - 조건별 곡선 색: Line Series의 Color by 옵션으로 정한다. Label로 나눈 곡선마다 그 그룹 Z 값의 평균을 높이 색으로 칠하고, Scatter와 같은 색 막대를 둔다. 범례 색도 따라간다. 끄면 곡선마다 계열 색 순서를 받는다.
- 검색에 별칭을 둔다. 예: "bubble"을 찾으면 Size by가 켜진 Scatter가 나온다. Error Band, Color Mapped, Density Scatter, Stacked Column, Bar도 같다.

#### 그래프 종류 구조
- 선택판의 53종을 모두 그린다. 2D 10종은 계열(`series`)로 그린다. 여러 축·패널 7종은 레이아웃(`layout`)으로 그린다. 나머지(통계, 3D, 특수 좌표, Parallel Plot)는 종류 모듈로 그린다.
- 종류 모듈: `xyplane/plot/kinds/`에 분류마다 파일 하나(`stats.py`, `three_d.py`, `special.py`, `parallel.py`). 등록소(`kinds/__init__.py`)가 이 폴더의 모듈을 모두 읽는다. 새 종류는 파일만 더하면 선택판, Plot 메뉴, Plot type 타일, 렌더러에 들어간다.
  - 그래프는 `settings["stat_plot"] = {kind, columns, options}`로 저장한다. 기존 통계 그래프와 같은 모양이다.
  - 종류 옵션은 Frame 섹션 뒤에 타일 이름의 섹션으로 둔다. 옵션 값은 읽을 때 UI 범위로 자르고, 읽을 수 없으면 기본값을 쓴다.
  - 축 제목은 긴 이름과 괄호 단위를 쓴다(2D와 같다). 글자 크기와 글꼴은 그래프의 Text 설정을 따른다.
  - 그리기 중 오류가 나면 축 상자 가운데에 "This plot cannot be drawn."만 보이고, 자세한 내용은 로그에 남긴다.
- 여러 축·패널: `settings["layout"] = {kind, cols, gap_mm, share_x, bins, ratio, x_offset, y_offset}`. 계열은 `layer`로 레이어를 고르고, `layers[n]`은 2D와 같은 축 키를 쓴다. 레이어 n>0의 축 이름은 `y2`, `x3`처럼 레이어 번호 + 1을 붙인다.
  - `layout` 키가 없는 그래프는 전과 똑같이 레이어 0만 그린다.
  - Double Y: 첫 Y는 왼쪽, 나머지는 오른쪽 축(`y2`). 오른쪽 축은 계열 색이다.
  - Plot 창에서 Double Y, Multiple Y Axes, Panels, Stacked Panels, Offset Lines, Waterfall을 고르면 미리보기 아래 X/Y 목록 자리에 축(패널, 곡선)마다 Sheet, Xn, Yn을 둔다. 제목은 Left axis/Right axis, Y axis n, Panel n, Curve n이다.
    - 처음 값은 칩에서 켠 열(X와 Y들)이고, 고른 열이 없으면 숫자 열이 있는 첫 시트다. 축 수는 Double Y는 2, 나머지는 켠 Y 수(최소 개수 이상, 축·패널은 최대 12, 곡선은 제한 없음)다. 그래서 열을 고르지 않아도 데이터가 있으면 이 종류들을 쓸 수 있다.
    - 둘째 축(패널)부터 "Same sheet and X as …"가 처음에 켜져 있어 Yn만 고른다. 끄면 다른 북·시트와 다른 X 열을 고른다. X는 "Row number"도 고를 수 있다. Double Y와 Multiple Y Axes는 가로축 하나를 같이 쓴다.
    - Double Y 말고는 Add axis/panel/curve, Remove axis/panel/curve로 축 수를 바꾼다. 목록이 길면 그 자리에서 스크롤한다.
    - 고른 값은 `ChosenColumns.slots`로 넘기고 `layout.slot_settings`가 축(패널)마다 계열 하나(layer n)를 만든다. Offset Lines와 Waterfall은 곡선을 모두 레이어 하나에 둔다.
  - Multiple Y Axes: Y 열마다 축 하나. 셋째 축부터 오른쪽 바깥에 겹치지 않게 붙이고, 그만큼 페이지를 넓힌다.
  - Panels: 격자(열 수 기본 ceil(√n), 간격 30 mm). 패널마다 X, Y 축이 따로 있다.
  - Stacked Panels: 한 열, 간격 0, X 축 공유. 맨 아래 패널만 X 눈금 숫자와 제목을 둔다.
  - Offset Lines: k번째 계열을 k × 오프셋만큼 위로 민다. Waterfall은 X도 민다. 앞 곡선이 뒤 곡선을 가린다. 값을 비우면 자동이다. Data reader와 Points는 민 값을 뺀 원래 값을 보인다.
  - Marginal Plot: 가운데 산점도, 위·오른쪽 히스토그램(Count 눈금 숫자 표시, 간격 6 mm).
  - 패널류는 눈금 숫자 12 pt, 축 제목 14 pt, 범례 끔으로 시작한다. 다른 종류로 바꾸거나 Use one axis set을 누르면, 사용자가 고치지 않은 값은 되돌린다. 바꾸기는 Undo 한 번이다.
  - Rescale, Pan and scale, 휠, 확대 상자, Copy graph format은 축마다 작동한다. 분석 미리보기 곡선은 입력 계열의 레이어 축으로 그린다.
- 통계 종류의 정의(입력은 Y 역할 숫자 열):
  - Box: 사분위수는 선형 보간. 수염은 1.5 IQR 안의 가장 먼 값(옵션: Min to max, 5th to 95th percentile). 이상치는 빈 원, 평균은 마름모.
  - Grouped Box: Label 열로 묶고, 묶음 안에 Y 열마다 상자를 나란히 둔다. 숫자 Label은 정확한 값으로 묶는다.
  - Violin: 가우시안 KDE를 데이터 범위에서 자른다. 대역폭은 Scott 규칙의 배수. 안쪽에 사분위 상자와 중앙값.
  - Histogram: 같은 폭 빈(기본 10, 최대 200). 높이는 Count, Percent, Density.
  - Strip: 점을 가로로 흩뜨린다(고정 시드). 평균선.
  - Interval Plot: 평균 ± t 신뢰구간(옵션: CI, SE, SD, 수준).
  - Q-Q Plot: 정규 분위수, 위치 (i − 0.5)/n. 기준선은 Q1과 Q3를 잇는다.
  - Control Chart: 개별값(I) 관리도. 중심선은 평균, 한계는 평균 ± 3σ, σ = 이동 범위 평균 / 1.128. 결측 행은 번호를 지키고 선을 끊는다. 결측에 닿는 이동 범위는 뺀다. UCL, CL, LCL 글자는 같은 소수 자리(가장 큰 절댓값 기준 유효숫자 4자리)로 적는다.
  - 2D Kernel Density: X와 Y(또는 Y 두 개). 가우시안 2D KDE를 80 × 80 격자에 계산하고 등고선으로 그린다. 격자는 각 축에서 데이터 범위 ± 3 × 커널 표준편차라서 바깥 등고선이 닫힌다. 축 범위는 점과 가장 낮은 등고선을 담고 격자 한 칸 더 넓다.
- 여러 축 글자: Marginal Plot의 히스토그램 눈금 숫자가 다른 축 숫자와 4 pt 안으로 붙으면 그 숫자를 뺀다. Parallel Plot의 축 제목이 축 간격보다 길면 눈금 글자 크기까지 줄이고, 그래도 길면 말줄임한다. 양 끝 축 제목은 바깥 여백으로 넘칠 수 있다.
- 3D와 Heatmap: 3D 종류는 3D Surface와 같은 투영, 축 상자, 눈금을 쓴다. Z축 제목은 늘 그린다.
  - 보기 각도: 기본은 예전 고정 사선 투영과 같은 그림이다. 이 투영을 상자 비율과 턴테이블 카메라(방위각, 앙각)로 풀어 쓰고, 돌린 보기는 같은 상자를 정사영한다. `settings["view_3d"] = {turn, tilt}`는 기본 대비 차이(도)다. turn은 360°로 감고, 전체 앙각은 −89°…89°로 자른다(±90°에서는 Z 눈금이 한 점에 모인다).
  - Rotate 3D 도구(그래프 도구 막대, Zoom 뒤): 3D 그래프에서만 켜진다. 종류가 3D가 아니게 되면 꺼지고 Pointer로 돌아간다. 가로로 끌면 turn, 세로로 끌면 tilt가 바뀌고 한 번 끌기가 Undo 한 단계다. 더블클릭하면 기본 보기로 돌아간다. Overview에서는 더블클릭이 그래프 열기라서 Properties의 Reset view를 쓴다. Overview에서 돌리면 메뉴의 Undo가 프로젝트 Undo를 쓴다.
  - Properties의 3D 종류 섹션에 View 줄(Turn, Tilt, Reset view)과 Floor grid 켜기/끄기를 둔다. Tilt 범위는 앙각 한계에 맞춘다.
  - 바닥 격자: 기본으로 켠다. 눈금 자리(0, 1/2, 1)에 X, Y 방향 연한 선을 바닥에 그린다. 끄면 `settings["floor_grid_3d"] = False`로 저장하고, 켜면 키를 지운다.
  - 돌린 상자는 회전 중심의 화면 위치를 지킨다. 크기는 기본 보기 대비 맞춤 비율로 줄여서 각도에 따라 연속으로 바뀐다. 한계: 세로가 가로의 약 2.35배보다 긴 프레임은 기본 투영을 카메라 식으로 풀 수 없어서, 기본에서 조금 돌리면 그림 비율이 한 번 바뀐다.
  - X, Y, Z 축은 화면에서 가장 왼쪽인 바닥 꼭짓점 하나에서 만난다(기본 보기는 X, Y 최솟값 꼭짓점). 돌려서 그 꼭짓점이 바뀌면 세 축이 함께 옮겨 간다. 축 선 세 개와 바닥 격자는 데이터보다 먼저 그려서 데이터를 가리지 않는다.
  - 바닥 축 하나는 상자 뒤쪽 모서리를 지난다. 그 축의 숫자와 제목은 나란한 바닥 모서리 둘 중 화면에서 아래쪽(상자 윤곽) 모서리에 쓴다. 그래서 기본 보기의 Y 라벨은 예전처럼 X 최댓값 쪽 모서리에 있다. Z 라벨은 Z 축 왼쪽에 둔다.
  - 꼭짓점 숫자: 축 꼭짓점에서는 Z 최솟값을 위로 올리거나 바닥 숫자를 오른쪽으로 비킨다. X, Y 라벨 모서리가 만나는 꼭짓점에서는 두 끝 숫자를 각자 모서리를 따라 6 pt 떼어 놓는다. 기본 보기의 나머지 라벨은 프레임 비율과 상관없이 예전 위치다. 눈금 숫자가 다른 라벨과 겹치면 그 숫자를 뺀다(축 제목은 늘 그린다).
  - 3D Bars는 바닥 자리의 깊이로 그리는 순서를 정하고, 막대마다 카메라 쪽을 향한 X쪽, Y쪽, 위/아래 면을 칠한다.
  - Heatmap: X, Y, Z 열(같은 칸은 평균) 또는 Z 열들의 행렬. 칸 경계는 이웃 값의 중간이다.
  - Heatmap과 2D Kernel Density의 색 막대는 축 상자 바깥 오른쪽에 둔다. 3D, 극, 삼각 종류는 상자 안 오른쪽 위에 둔다.
  - 3D Bars는 채운 칸만 그린다(최대 20000개). 3D Trajectory는 결측 행에서 선을 끊는다.
- 특수 좌표:
  - Polar: X는 각도, Y는 반지름. 기본은 0°가 오른쪽, 반시계, 도 단위. 범례는 그래프의 범례 설정을 따른다.
  - Smith Chart: 기본 입력은 정규화 임피던스 R, X이고 Γ = (z − 1)/(z + 1)로 바꾼다. 반사 계수를 바로 넣을 수도 있다.
  - Ternary: 세 성분을 합 1로 바꾼다. 첫 성분이 위 꼭짓점이다. 눈금 합계는 100(기본) 또는 1. 음수나 합이 0 이하인 행은 그리지 않는다.
  - Vector: 열 4개면 X, Y, 각도, 길이. 3개면 X, 각도, 길이(Y = 0). 2개면 각도, 길이.
  - 원판이나 삼각형 바깥을 누르면 축 상자를 고르지 않는다.

### 분석 (Analyze, Statistics, DOE, Reliability 메뉴)
- 범위: 이전 프로그램의 분석 기능을 모두 옮긴다. Matrix 기능은 넣지 않는다. Envelope는 새로 만든다.
- 메뉴 배치와 분류 이름은 XYplane 기준으로 정한다. 다른 제품의 메뉴 배치를 따르지 않는다.
- 하위 메뉴: Recent, Fitting, Signal, Calculus, Peaks, Curves, Data Reduction, Materials.
  - Fitting: Linear Fit, Polynomial Fit, Nonlinear Fit, Multiple Regression, Global Fit, Simulate Curve.
  - Signal: Smooth, FFT, IFFT, FFT Filter, Convolution, Deconvolution, Correlation, Interpolate, Baseline, Envelope.
  - Calculus: Integrate, Differentiate, Polygon Area.
  - Peaks: Find Peaks, Integrate Peaks, FWHM, Multi-peak Fit.
  - Curves: Average Curves, Merge Curves, Curve Math, Column Math, Subtract Line, Trace Interpolation, 2D/3D Interpolation.
  - Data Reduction: By Group, Evenly Spaced, Duplicate X.
    - Output 탭 Curves 선택지: `This sheet`(지금 시트에 새 열) / `New sheet`. 240 px 패널에서 잘리지 않게 짧게 쓴다.
    - Evenly Spaced의 Range: All data(기본, 데이터 전체) 또는 From X to X(구간만). 구간은 네 Spacing 모두에 쓴다(Every N points도 구간 안의 점만 묶는다). From X·To X와 그래프 세로선은 From X to X일 때만 보인다. Spacing "Number of points"는 범위를 같은 X 폭의 칸 N개로 나눠 칸마다 한 점을 낸다.
    - 세 기능의 미리보기는 빨간 선 대신 입력 계열의 형식(종류 scatter, line, line+symbol의 기호·선·색)으로 그린다. Method 탭의 `Show original`(기본 켬)이 원본을 고른다. 켜면 원본을 흰 막(75 %)으로 옅게 해 아래에 남기고, 끄면 결과가 대신하는 곳의 원본을 그리지 않는다. 둘 다 All data면 계열 전체, 구간이면 구간 안만 바꾸고 밖은 그대로 둔다. `Show original`은 패널의 보기 설정이라 기록·Undo·Changed 상태에 들어가지 않는다. 입력 계열이 없거나 다른 종류면 빨간 선과 점(6 pt)으로 그린다.
    - 분석 폼의 숫자 칸은 치는 동안 값을 받는다(`NumberField(live=True)`). 범위 안의 숫자가 될 때마다 미리보기가 바뀌고, 글자는 Enter나 칸을 떠날 때만 다시 쓴다.
    - 필수 칸: 비워 두면 계산이 안 되는 필드는 `Field.need`에 묶음 이름을 단다. 같은 이름의 필드는 하나만 채우면 된다(Distribution의 X와 Cumulative probability). 보이는 필수 칸이 비면 주황 테두리와 옅은 주황 바탕, 자리 글자 "Required"로 표시한다. 그 분석을 처음 볼 때와 Apply가 실패했을 때만 그 칸이 있는 섹션을 열고 테두리를 1.5초에 세 번 밝혔다 멈춘다. 계속 깜빡이게 하지 않는다. 값을 넣으면 표시가 바로 사라진다. 대상: Elastic Modulus의 From X, To X, At X, Offset Yield의 From X, To X, 재료 분석의 Load-displacement 단면적과 표점 거리, Curve Math와 Column Math의 Custom 수식, Distribution.
  - Materials: Elastic Modulus, Offset Yield Strength, Tensile Strength, Toughness.
    - 입력(넷 모두): X 변형률, Y 응력. 단위는 열 단위(`%`, `mm/mm`; `Pa`, `kPa`, `MPa`, `GPa`)를 읽고, 없으면 Method에서 고른다. 하중–변위 데이터는 단면적(mm²)과 표점 길이(mm)로 응력과 변형률로 바꾼다.
    - Elastic Modulus 방법: Fit(구간 안 점들의 최소제곱 직선, 원점 통과 선택), Chord(두 변형률에서 보간한 응력을 잇는 기울기), Tangent(지정점에 가장 가까운 측정점 N개의 직선).
    - 기본 구간은 두지 않는다. 사용자가 From X, To X(Tangent는 At X)를 넣거나 그래프에서 정해야 계산한다. 구간 값은 X 열의 단위다.
    - 최고 응력까지의 오르는 부분만 쓴다. 그 부분에서 변형률이 늘지 않으면 계산하지 않는다.
    - Elastic Modulus 결과: 표(Modulus, 절편, R², 점 수, 기울기 표준오차, 쓴 구간)와 쓴 구간의 직선 곡선. 결과 단위는 GPa(기본) 또는 MPa.
    - Offset Yield Strength: From X–To X 구간의 최소제곱 직선(탄성선)을 Offset(기본 0.2 %)만큼 변형률 쪽으로 옮긴다. 오르는 부분에서 곡선이 그 선 위에서 처음 선 아래로 내려가는 점을 선형 보간해 항복 강도와 그 변형률로 낸다. 만나지 않으면 계산하지 않는다. 결과: 표(항복 강도, 변형률, 탄성계수, R², Offset)와 응력 0부터 항복점까지의 옮긴 선 곡선. 단위 MPa(기본) 또는 GPa.
    - Tensile Strength: 최고 응력, 그 변형률, 마지막 점(파단)의 응력과 변형률. 표만 낸다.
    - Toughness: 마지막 점까지 곡선 아래 넓이(사다리꼴), MJ/m³. 변형률이 줄어드는 곳이 있으면 계산하지 않는다. "Shade the area"는 기본으로 켜져 있어, 입력 곡선을 복사한 열(`<Y>_Area`, `<Y>_AreaX`)을 Area 계열로 결과 그래프에 더해 곡선 아래를 칠한다. 끄면 표만 낸다.
  - 그래프의 X 표시선: 분석 Op가 X 값 필드(`marks`)를 가지면, 그 분석을 고른 동안 보이는 필드를 그래프에 빨간 점선 세로선으로 그린다. 두 선 사이는 옅게 칠한다. Pointer 도구로 선을 좌우로 끈다(커서 SizeHor). 값이 빈 표시선이 있으면 프레임 안을 가로질러 끌어 구간을 정하고(선 하나면 누른 곳), 움직임 없는 클릭은 원래처럼 그래프 요소를 고른다. 끈 값은 폼에 써서 타이핑과 같은 Undo 한 단계로 묶인다. 값은 축 범위의 1/10⁴ 자리로 반올림한다. 화면에만 그리고 내보내기에는 넣지 않는다.
    - 빈 값이 "데이터 전체"인 필드(Data Reduction의 By Group, Evenly Spaced의 From X·To X, `marks_blank="ends"`)는 선을 입력 X의 처음과 끝에 그린다. 가로질러 끌기는 없다. 선을 끌면 움직인 필드만 쓰고 다른 필드는 비워 둔다.
  - 항목 이름과 나눔은 계산 코드를 옮길 때 실제 함수에 맞춰 고친다.
- Statistics 메뉴: Recent, Descriptive(Descriptive Statistics, Row Statistics, Frequency Count, 2D Frequency, Distribution, Normalize), Tests(Hypothesis Test, Normality Test, Correlation, Outlier Test: Grubbs, Q test), ANOVA(One-way, Two-way), Multivariate(새로 만든다: PCA 점수·적재·바이플롯·스크리 그림, 계층 군집과 덴드로그램, K-means, 판별 분석 LDA, PLS 회귀, 상관 행렬과 산점도 행렬).
- DOE 메뉴(새로 만든다): Create Design(Full Factorial, Fractional Factorial, Taguchi Array L4–L27, Central Composite, Box–Behnken), Modify Design(중심점 추가, 실행 순서 무작위화), Analyze(Factorial, Taguchi S/N 비: 망대·망소·망목, Response Surface 2차 모델), Plots(주효과, 교호작용, 효과 파레토, 등고선과 곡면), Optimize(최적 조건, desirability). 계획표는 인자와 수준 정보를 가진 Book으로 저장하고 분석 명령이 읽는다.
  - 새 Taguchi L16 계획에서 인자가 6–8개이면 기본 열은 1, 2, 4, 7, 8, 11, 13, 14 순서로 필요한 수만큼 고른다. 저장된 L16 계획을 같은 배열과 인자 수로 다시 적용할 때는 저장된 열 배치와 실행 순서를 사용한다.
- Reliability 메뉴(새로 만든다): Life Data(Weibull Analysis: 모수 추정, 중도절단, B10 수명; Distribution Comparison: Weibull, Lognormal, Exponential), Probability Plot(신뢰구간), Reliability and Hazard Plots, Accelerated Life(Arrhenius, 역거듭제곱), Fatigue(S–N 곡선 Basquin, 피로 한도), Degradation Analysis, Reliability Growth, System Reliability(직렬, 병렬).
- DOE, Reliability, Multivariate 그래프(Weibull 확률지, 주효과, 교호작용, 파레토, 반응표면, PCA 점수·바이플롯, 덴드로그램)는 그래프 선택판의 Statistics & Quality 분류에도 넣는다.
  - 범주 파레토는 Label 값의 빈도를 내림차순으로 그리고 오른쪽 축에 누적 백분율을 표시한다. 효과 파레토는 절대 효과를 그린다. DOE 분석 결과에는 Lenth의 ME와 SME 기준선을 표시한다.
  - Weibull 확률지는 가로축에 시간, 세로축에 누적 고장 확률(%)을 표시한다. Reliability 분석에서 중도절단과 신뢰구간을 지정할 수 있다.
  - 등고선과 반응표면에는 X, Y, Z를 사용한다. 동일한 (X, Y)에 있는 유한 Z값을 평균한 뒤 삼각분할로 보간한다. DOE 격자 분석에서 표면과 등고선을 고를 수 있다.
  - 선택판의 PCA는 중심화한 열을 사용한다. PCA 분석에서 표준화 여부와 점수·적재·바이플롯·스크리 그래프를 고른다. 스크리 플롯은 성분별 고유값을 표시한다. 지정한 성분이 하나면 스크리 플롯을 만든다.
  - 덴드로그램의 잎은 시트 행 번호다. 산점도 행렬은 대각선에 히스토그램을 놓고 나머지 칸에 열 쌍의 산점도를 그린다.
- 새 통계 계산은 공개 기준 자료나 교과서 예제 값과 비교하는 테스트를 쓴다.
- 계산 동작은 이전 프로그램과 같게 한다.
  - 결과는 입력 시트 끝에 새 열로 넣고, 방법 설명 줄을 남긴다. 예: "5 pts SG smooth of B".
  - 그래프에서 실행하면 결과 곡선을 그 그래프에 더한다.
  - 입력이 바뀌면 다시 계산한다.
  - 검증: 이전 함수와 새 함수에 같은 입력을 넣고 출력을 비교한다.
- 설정 화면: 대화상자를 두지 않는다.
  - 메뉴에서 고르면 기본값으로 바로 계산한다. 분석은 하나의 대상(예: "Smooth 1 · of Run 1")이 된다.
  - 오른쪽 패널의 PROPERTIES 위에 ANALYSIS 패널을 둔다. Overview의 LAYOUT처럼 머리글 단추로 접고 편다. 처음에는 접혀 있고, Analyze 명령을 실행하면 펴지며 새 분석을 고른다.
  - 패널 제목은 "Analysis & Statistics"다. Analyze 메뉴와 Statistics 메뉴의 분석이 모두 여기에 온다.
  - ANALYSIS 패널: 맨 위에 Properties의 Selection 상자와 같은 모양의 상자(고른 이름은 semibold, 위 8 px·아래 10 px 여백, 아래 구분선)를 두고 그래프의 분석을 고른다. 패널 제목이 이름을 대신하므로 상자 위 이름표는 없다. 펼친 목록은 이름 오른쪽에 Preview, Applied, Changed 같은 상태를 작은 회색 글자로 보인다. 비었으면 상자 대신 "No analyses yet. Use the Analyze or Statistics menu."를 보인다. 분석을 고르면 그 분석의 Input, Method, Output 섹션이 아래에 뜬다. 파라미터는 Method 안에 둔다. 섹션 끝에 Apply와 Revert를 둔다. 별도 탭 분석(Fit)의 줄은 그 탭을 연다.
  - 분석 고르기 대화상자: Analyze와 Statistics 메뉴 맨 위의 "Browse Analyses…"가 연다. 왼쪽은 메뉴의 하위 메뉴와 같은 분류(Analyze 밖은 "Statistics: Tests"처럼 메뉴 이름을 붙인다)와 그 안의 분석 수, 가운데는 분석마다 그림과 이름이 있는 타일, 오른쪽은 고른 분석의 큰 그림과 설명이다. 위 검색 칸은 이름과 설명에서 찾는다.
    - 이 대화상자와 Plot 대화상자는 Windows 창 테두리를 그대로 쓴다(제목 표시줄, 끌기, 크기 바꾸기, 화면 가장자리 맞춤). Windows 11에서는 테두리를 accent 색 1px로 바꾸고 모서리를 둥글게 한다(DWM 창 속성). 굵기는 Windows가 정하므로 바꾸지 않는다. 다른 Windows와 플랫폼은 원래 테두리를 쓴다.
    - 그림은 손으로 그리지 않는다. 분석을 내장 예제 데이터(분야에 맞는 응력-변형률 곡선, 피크 스펙트럼, 잡음 섞인 파형, 감쇠, 직선)에 기본값으로 실제 계산해 입력은 회색, 결과 곡선은 빨강으로 그린다. 표만 내는 분석은 결과 표의 첫 줄들을 그린다. 그림은 분석마다 한 번 만들어 둔다. 구간이 필요한 분석은 X 범위의 1/5~3/5(한 점이면 2/5)를 쓴다. 재료 분석(materials.*)은 최대 응력까지 오르는 구간에서 응력이 최대의 10 %와 40 %(한 점이면 25 %)에 처음 이르는 변형률을 쓴다. 변형률 단위나 시험 길이와 상관없이 직선 구간에 든다. 오르는 곡선이 없으면 X 범위 앞쪽 2~10 %(한 점이면 6 %)를 쓴다. 이 구간 기본값은 작업 화면에서 사용자 데이터에도 같다.
    - 결과가 입력 X 폭의 8 % 미만에만 걸치면(탄성계수, 오프셋 항복처럼) 큰 그림(폭 200 px 이상)에 확대 창을 넣는다. 확대 구간은 결과 X 구간을 왼쪽으로 그 폭만큼, 오른쪽으로 1.5배만큼 넓혀 곡선이 꺾이는 곳까지 보이고, 시작점에 가까우면 입력의 시작부터 잡는다. 확대 창은 입력 점이 가장 적은 모서리에 두고, 원래 구간의 점선 상자와 선으로 잇는다. 창 안에 "Close-up: X 0 to 0.25"처럼 구간을 쓴다. 항복 분석은 항복점에 점을 찍는다.
    - 오른쪽 큰 그림은 짧은 튜토리얼 애니메이션이다. 파일은 만들지 않고 그때그때 그린다. 고른 분석을 예제 데이터로 어떻게 하는지 보인다. 실제 ANALYSIS 패널 위에서 입력을 고르고, 설정을 바꾸고, Next와 Apply를 누르는 장면을 차례로 보인 뒤 결과를 보인다. 단계 칩 "Input", "Method", "Output", "Result"가 그림 위에 있다. 칩에는 번호를 붙이지 않는다. 장면 아래 말풍선이 할 일에 번호를 매기므로 두 번호가 섞이지 않게 한다. 튜토리얼에는 사용자 데이터로 미리 계산한 그림을 넣지 않는다. 그 미리보기는 Start 뒤 작업 화면이 사용자 설정대로 보인다. 칩은 지금 장면의 단계를 밝히고, 칩을 누르면 그 단계의 첫 장면으로 간다.
      - 패널 장면은 화면 밖에서 만든 실제 AnalysisPanel을 grab()한 그림이다. 그래서 패널이 바뀌면 튜토리얼도 따라 바뀐다. 이 패널은 예제 프로젝트에만 묶이고, 사용자의 창에는 명령, 패널, 분석 기록(meta["analyses"]), Undo를 남기지 않는다. 패널이 창에 요구하는 것만 가진 작은 대역 객체를 창 자리에 준다.
      - 패널 폭은 그림 폭과 같아 줄이지 않는다. 폼이 그림보다 길면 지금 가리키는 곳 둘레의 창만 잘라 쓴다. 줄이더라도 0.85배 아래로는 줄이지 않는다. 그림 아래 한 줄에 번호 말풍선을 둔다.
      - Input 섹션은 "1 Choose X and Y"(입력 이름은 분석의 입력 표시 이름으로 만든다. 입력 상자를 강조한다)와 "2 Press Next"(Next 둘레에 accent 색 고리)이다. Method 섹션은 예제가 바꾼 설정마다 "3 Set Cutoff frequency to 15"처럼 칸의 표시 이름과 값을 쓰고 그 칸을 강조한다. 바뀐 값이 없으면 "Keep the defaults"이다. 그다음 "4 Press Next"다. Output 섹션은 "5 Press Apply"(Apply 고리)다. 번호는 실제로 보인 장면 순서대로 매긴다.
      - 직접 그린 화살표 커서가 앞 장면의 마지막 클릭 자리에서 칸이나 단추로 0.6초 동안 움직이고, 0.25초 동안 퍼지는 원으로 누른다. 마지막으로 누른 칸이나 단추 하나에만 강조 상자나 고리가 켜진다. 앞서 누른 칸은 다시 꺼진다. 단추는 이름이 가리지 않게 오른쪽 끝을 누른다. 장면 길이는 동작 뒤에 설정 장면 2초, 단추 장면 1.1초, 클릭이 없는 장면 2.5초, 결과 장면 4초를 더한다. 그림 위에 포인터가 있으면 장면이 멈춘다.
      - 섹션이 없는 분석은 그 장면을 건너뛴다. 새 표를 만드는 분석(make)은 Input과 Output 섹션이 없어 Method(바꾼 값이 없으면 "Keep the defaults")와 "Press Apply"(패널의 단추는 Apply다) 장면만 보인 뒤 Result(설계점)로 간다.
      - Input 장면 밑 설명 줄은 이야기와 "X: Strain (%)  Y: Stress (MPa)"처럼 입력 이름과 열 이름·단위를 쓴다. Method 장면 밑 설명 줄은 "Method: Low Pass, cutoff frequency 15"처럼 쓴다. 정한 설정이 없으면 "Default settings"다.
      - Result는 입력(구간 표시 포함: x1~x2는 옅은 띠, 그 밖의 표시는 세로선) 위에 결과 그림을 왼쪽에서 오른쪽으로 0.6초 동안 드러낸 뒤 결과 표 첫 행의 핵심 값 한 줄을 쓴다. 예제 데이터로 계산이 안 되면 점선 틀과 "This cannot be calculated on the sample data."를 보인다.
      - 장면을 차례로 돌고 두 바퀴 돈 뒤 Result에서 멈춘다. 그림 위에 마우스가 있으면 멈춘다. Replay가 처음부터 다시 보인다.
      - 장면 그림은 분석마다 처음 고를 때 한 번 만들어 두고, 대화상자를 열거나 분류를 바꿀 때는 만들지 않는다. 패널 장면 만들기가 실패하면 그 장면들을 생략하고 Result만 보인다.
      - 대화상자는 보일 때와 지금 탭이 바뀔 때 데이터를 다시 읽는다. 타일의 까닭 글과 Start가 새로 고쳐진다. 고른 분석, 분류, 검색은 그대로다. 숨으면 타이머와 애니메이션이 멈춘다.
    - Start(또는 타일 두 번 누르기)는 메뉴 명령과 같이 분석 기록을 지금 데이터에 더한다. 그다음 대화상자가 작업 화면으로 바뀐다. 지금 데이터가 없으면 Start를 막고 까닭을 아래에 보인다.
      - 작업 화면 위에는 분석 이름과 대상, 왼쪽에는 사용자 데이터의 미리보기(튜토리얼과 같은 그림: 입력 회색, 결과 빨강, 확대 창)와 핵심 값 한 줄이 있다. 오른쪽에는 같은 기록을 여는 ANALYSIS 패널이 하나 더 있다. 이 패널은 분석 목록과 자기 단추를 숨기고(embedded), 단계 진행으로 시작한다. 폼을 고치면(Undo 단계가 바뀌면) 미리보기를 다시 계산한다. 미리보기는 자리 크기에 맞춰 그리며, 창 가장자리를 끌다 멈추면(80 ms) 다시 그린다. 최소 400×320이라 대화상자는 약 865×540까지 줄어든다.
      - 그래프가 없어 X 구간을 끌 수 없으므로, 빈 X 구간 칸은 위의 구간 기본값을 네 자리로 채운다.
      - 아래 줄 왼쪽은 Back, 오른쪽 끝은 Next(마지막 단계에서는 Apply)다. 페이지를 넘기는 방향과 같다. 첫 단계의 Back은 기록을 지우고 분석 목록으로 돌아간다. Apply가 되면 결과를 쓰고 대화상자를 닫는다. Cancel은 기록을 지우고 닫는다. Open in Panel은 같은 단계에서 오른쪽 ANALYSIS 패널로 이어 간다. 작업 중에 대화상자를 닫으면 기록은 Preview로 패널에 남는다. 기록을 더하고 지우는 일은 모두 Undo 단계다.
      - DOE 설계 만들기(full, frac, taguchi, ccd, bbd)는 입력 데이터가 없다. 타일 그림과 튜토리얼은 예제 요인(`analysis_samples.make_params`, 예: Temperature, Pressure, Time)으로 설계점을 그린다. 가로는 첫 요인, 세로는 둘째 요인, 셋째 요인은 마커 모양이다. 작업 화면 미리보기는 예제가 아니라 폼 값 그대로 그린다. Apply가 만들 설계와 같아야 하기 때문이다.
      - 역할: 처음 설정은 대화상자, 이후 조정은 ANALYSIS 패널이 맡는다. 패널은 그래프 옆에 붙어 있어 실제 그래프를 보면서 값을 여러 번 고칠 수 있고, 분석 목록, Show on graph, 상태, Remove도 여기서 다룬다. 그래서 패널은 없애지 않는다. Apply 뒤 패널은 그 기록을 단계 없는 전체 폼으로 보여 준다. 대화상자에서 작업하는 동안 패널은 그 그래프나 시트에 대해 폼 대신 "Being set up in the Analyze dialog."만 보여 준다. 같은 폼이 다른 단계로 두 곳에 보이면 헷갈리기 때문이다. 다른 그래프나 시트로 옮기면 그쪽 분석은 그대로 보인다.
  - 단계 진행: 아직 Apply하지 않은 분석은 섹션을 차례로 밟는다. 섹션 칩 위에 "Step 2 of 3: Method" 줄을 두고, 아직 가지 않은 단계의 칩은 누를 수 없다. 단추는 Back, Next, Remove이고 마지막 단계에서 Next 대신 Apply가 나온다. Revert는 숨긴다. Next는 그 단계의 필요한 칸이 비었으면 칸을 다시 빛내고, 입력 열이 맞지 않으면 까닭을 폼 아래에 보이며 그 단계에 머문다. 단계에 들어서면 그 단계의 필요한 칸만 빛난다. Apply가 필요한 칸 때문에 실패하면 그 칸의 단계로 돌아간다. 한 번 Apply한 분석은 지금처럼 칩으로 아무 섹션이나 바로 간다.
  - Properties의 Selection은 그래프 요소만 다룬다. 분석을 골라도 Properties 대상은 바뀌지 않는다.
  - 값을 바꾸면 빨간 미리보기 곡선이 바로 바뀐다. Apply로 결과를 확정한다. Revert는 마지막으로 적용한 설정(없으면 기본값)으로 돌린다. 나중에 다시 골라 고칠 수 있다. Output의 Show on graph는 표시 옵션이라 적용 상태를 바꾸지 않는다.
  - 고른 분석 곡선은 번짐 표시 없이 선을 굵게(3 pt) 그려 표시한다. 새 결과는 결과 그래프에 그려지므로, 이 표시는 이전 버전이 원본에 붙인 결과 곡선에만 보인다.
  - 결과 그래프 탭의 ANALYSIS 패널은 맨 위에 그 그래프를 만든 원본 분석을 "Smooth 1 (from Graph 1)"로 보여 주고, 그 아래에 결과 그래프 자신의 분석을 둔다. 원본 분석을 고르면 미리보기는 결과 그래프에 그리고, 결과 곡선을 3 pt로 표시한다. 여기서 고치고 Apply하면 원본 분석 기록과 이 결과 그래프가 바뀌고 탭은 그대로다. Remove는 원본의 분석을 지운다.
  - 그래프에 보이는 효과를 켜고 끄는 선택(Show on graph, Show original, Shade the area 등)은 모두 기본으로 켠다. 사용자가 원하면 끈다.
  - Apply 뒤에도 원본 탭이 앞에 남아 ANALYSIS 패널이 그 분석을 계속 보여 준다. 결과 시트가 새로 생기면 지금처럼 그 시트 탭이 앞에 온다.
  - Smooth: Savitzky–Golay(기본 5점, 2차)와 Adjacent averaging. Points는 3–41 홀수, Order는 1–5이고 Points보다 작다. 끝 구간은 처음과 끝 창에 맞춘 다항식 값을 쓴다(이전 프로그램과 같다). Points가 데이터 수보다 크면 미리보기를 그리지 않고 Apply를 막는다.
  - 큰 결과(맞춤 보고서, 잔차, ANOVA 표, 봉우리 목록)는 별도 탭에 연다.
  - 설정이 많은 분석(Nonlinear Fit, Global Fit, Multi-peak Fit)은 별도 탭에서 설정한다.
- 결과와 원본 그래프 연결:
  - 분석에서 새 결과 그래프를 만들면 프로젝트 트리에 추가하고 그래프 탭을 연다. 같은 분석을 다시 Apply하면 기존 결과 그래프를 갱신한다.
  - 그래프에서 시작한 분석은 원본 그래프를 바꾸지 않는다. 빨간 미리보기는 원본에 그린다. Apply하면 결과 곡선이 있을 때 원본을 복사한 결과 그래프(축, 스타일, 모든 계열)에 결과 곡선을 더해 원본 밑에 만들고, 원본 탭 바로 오른쪽에 연다. 이름은 "원본 · 분석 이름"이다.
    - 결과 그래프는 만든 뒤 원본과 따로 논다. 다시 Apply하면 결과 곡선만 갱신하고, 사용자가 결과 그래프에서 고친 스타일은 둔다.
    - 표만 내는 분석(Describe, Correlation 등)은 결과 그래프를 만들지 않고 결과 시트만 만든다.
    - Output의 Show on graph를 끄면 결과 열만 쓰고 결과 그래프를 만들지 않는다. 적용 뒤에 끄면 결과 그래프에서 결과 곡선을 뺀다(그래프는 남는다).
    - 이전 버전에서 원본에 붙은 결과 곡선은 그대로 둔다.
  - 결과 탭 이름은 그래프 이름을 앞에 쓴다(예: "Stress–Strain · Fit 1"). 함수 이름은 탭에 포인터를 올리면 보인다. 결과 탭은 원본 그래프 탭 바로 오른쪽에 연다.
  - 결과 탭 맨 위에 출처 줄(예: "From Stress–Strain · Run 1 (B)")과 Show graph 단추를 둔다. Show graph는 그 그래프 탭으로 가서 ANALYSIS 패널에서 그 결과를 고른다.
  - 결과 시트는 Report 보기로 연다. Report는 옆으로 붙은 표(Parameter, Statistic, ANOVA 등)를 위아래로 나눠 보여 준다. 출처 줄 오른쪽 `Report | Data` 단추로 열 보기로 바꾼다. Data를 고른 시트는 그 탭이 열려 있는 동안 Data로 남는다.
  - 표 나누기(`report_blocks`): 열 길이가 바뀌는 곳에서 새 표를 시작한다. 분석이 `Result.starts`로 표의 첫 열을 알려 주면 그 열에서 새 표를 시작하고, 열 id를 결과 시트의 `origin["tables"]`에 저장한다. 알려 주지 않으면 뒤에 숫자 열이 오는 글자 열(행 이름 열)에서 새 표를 시작한다. 표 끝의 글자 열(Reject H0)은 그 표에 남는다. `starts`는 길이와 글자 열만으로 표가 갈리지 않는 분석(PLS, 상관 행렬, Basquin, DOE Main effects·Interaction)에 쓴다.
  - Report의 숫자는 열의 Decimals를 따르고, 없으면 유효숫자 6자리로 쓴다. 빈 값은 `--`로 쓴다. 200행이 넘는 표는 잘라 보이고 Data에서 전체를 본다.
  - 결과 탭을 닫아도 결과는 트리에 남고, 트리에서 다시 연다.
  - 원본 그래프를 지우면 결과는 남기고 "Source deleted"로 표시한다.

### 대화 조작 (Assistant)

- 왼쪽 열 PROJECT 아래에 ASSISTANT 패널을 둔다. 경계선을 끌어 높이를 바꾸고, 머리글을 눌러 접는다.
  - 대화 목록과 입력칸이 있다. AI가 실행한 명령은 한 줄씩 보인다(예: "Set Y range 0–250 ✓").
  - 설정이 없으면 설정 안내만 보인다. AI 없이도 프로그램의 모든 기능을 쓴다.
- 명령 등록은 한 곳이다. 메뉴, Ctrl+K 명령 검색, Assistant 도구, MCP 서버가 같은 목록을 쓴다. AI는 등록된 명령만 부른다. 임의 코드는 실행하지 않는다.
- 요청마다 프로젝트 요약(Book과 열 이름, 그래프 목록, 지금 고른 대상)을 같이 보낸다. 실제 데이터 값은 Send data values 옵션을 켰을 때만 보낸다.
- 산점도는 현재 시트에서 선택한 열로 새 그래프를 만들고 연다. 선형 피팅은 선택한 숫자 Y 열 하나 또는 현재 그래프의 선택 계열(계열이 하나이면 그 계열)에 기본값으로 적용한다. 산점도와 피팅을 함께 요청하면 새 그래프에 피팅을 적용하고 Undo 한 단계로 기록한다. 결과 시트와 그래프 곡선은 기존 분석 출력 경로를 사용한다. [Assistant 기능 목록](docs/ASSISTANT.md)에 연결 범위를 기록한다.
- 재료 분석(탄성계수, 오프셋 항복 강도, 인장 강도, 인성)은 선형 피팅과 같은 대상(선택한 Y 열 하나 또는 그래프의 선택 계열)에 적용한다. 요청 하나에 한 가지만 받는다. 탄성계수와 항복 강도는 질문에 X 구간 하나(예: "0.05~0.15")가 있으면 그 구간으로 바로 계산한다. 없으면 구간을 지어내지 않고 ANALYSIS 패널에 폼을 열어 사용자가 정하게 한다. 인장 강도와 인성은 곡선 전체를 쓰므로 구간을 받지 않는다. 계산이 안 되면(단위 없음, 구간에 점 부족) 그 이유를 대화에 보인다.
- 안전
  - 텍스트 요청의 기능과 입력을 확인한 뒤 그 요청에 맞는 도구만 모델에 보낸다. 호출이 요청과 다르거나 기능이 연결되지 않았으면 실행하지 않는다. 같은 이름의 열은 워크북·시트·열 위치로 구분해 되묻는다. 번호로 답할 수 있으며 프로젝트나 선택이 바뀌면 다시 확인한다.
  - 축, 서식처럼 되돌릴 수 있는 명령은 바로 실행한다. 요청 하나는 Undo 한 번으로 되돌린다.
  - 삭제, 저장과 덮어쓰기, 내보내기, 프로젝트 닫기는 승인 카드를 띄우고 Approve를 눌러야 실행한다.
  - 같은 명령이 한 요청 안에서 세 번 실패하면 막는다.
- 제공자(Settings › Assistant에서 Provider, Model, Key를 고른다)
  - Anthropic(Claude): 공식 `anthropic` SDK. 기본 모델 `claude-opus-5-5`.
  - Google(Gemini).
  - OpenAI 호환: 주소(Base URL)를 넣어 쓴다. NVIDIA API 카탈로그(Nemotron 등), OpenRouter 같은 서비스와 무료 모델을 이 방식으로 쓴다.
  - 로컬: Ollama, LM Studio처럼 내 PC에서 도는 모델. 키가 필요 없고 데이터가 밖으로 나가지 않는다.
  - 로컬 모델에는 현재 실행할 수 있는 명령을 기능별 도구로 전달한다. 한 축 범위는 축과 두 경곗값, 두 축 범위는 네 경곗값을 받는다. 도구 호출은 공통 명령으로 변환해 기존 승인과 Undo 규칙을 적용한다.
  - 도구 호출(tool calling)을 못 하는 모델은 고를 때 경고한다. 작은 무료 모델은 명령을 잘못 고를 수 있다.
- 키는 제공자별로 Windows 자격 증명 관리자(`XYplane/assistant/<provider>`)에 저장한다. Assistant 설정 팝오버의 Remember key(기본 켬)를 끄면 앱 세션 메모리에만 두고, Forget key는 저장한 키를 지운다. 자격 증명 관리자를 쓸 수 없으면 세션 메모리만 쓰고 한 줄로 알린다. 키는 로그, 설정 파일, 오류 메시지에 쓰지 않는다. 저장한 키는 저장할 때의 주소에만 돌려준다. 로컬 모델은 키가 필요 없다.
- File › Settings 탭: General(기본 글꼴), Numbers, Export, Autosave, Assistant.
  - Numbers는 화면 표시만 바꾼다. 저장 값과 계산은 그대로다. Data reader digits는 Auto(기본) 또는 유효숫자 3–8이다. Auto는 렌더러가 고른 축 눈금 간격의 소수 자리에 한 자리를 더한다(눈금 0.5 간격이면 2.20). 로그 축은 4자리다. 곡선 위 점의 값은 Auto일 때 데이터 값 그대로(최대 6자리)다. Result digits는 3–8(기본 4)이며 분석 값 줄과 튜토리얼 결과 문구에 쓴다. Scientific notation은 1e3, 1e4, 1e5(기본), 1e6이다. 절댓값이 이 값 이상이거나 그 역수 미만이면 지수 표기(1.2e5)다. 서식 함수는 `xyplane/ui/numbers.py` 하나다.
  - Export는 기본 형식과 해상도, Transparent background(PNG, SVG, PDF, TIF의 페이지 배경을 비운다. JPG는 알파가 없어 흰 배경), Size unit(mm 기본 또는 inch)을 둔다. Size unit은 보드의 Figure width와 offset 입력과 크기 줄에 쓴다. 저장 값은 항상 mm다.
- Assistant 설정은 패널의 톱니 단추 아래에 붙는 팝오버로 연다. File › Settings의 Assistant 탭도 같은 Remember key, Forget key와 안내 줄을 둔다. 로컬 공급자에서는 둘 다 숨긴다.
- 요청마다 토큰 수와 대략의 비용을 대화 아래에 보인다(가격을 아는 제공자만).
- MCP 서버: 같은 명령 목록을 MCP 도구로 내보낸다. Claude Desktop, Claude Code 같은 외부 AI 프로그램이 열린 XYplane을 조작한다. 외부에서 한 변경도 Undo 한 번 단위로 기록하고, 승인 규칙도 같다.
  - 자동 시작: Settings의 External MCP 창에 "Start the MCP server when XYplane starts"를 둔다. 기본은 꺼짐이다(`prefs.mcp_autostart`).
  - 주소 파일: 서버가 켜지면 `%LOCALAPPDATA%\XYplane\mcp.json`에 `url`, `token`, `pid`를 쓴다(`xyplane/mcp_address.py`). 서버가 멈추면 지운다. 자기 pid가 쓴 파일만 지운다. pid가 죽었으면 없는 것으로 읽는다. 창이 여러 개면 먼저 켠 창의 주소가 남는다.
  - stdio MCP 서버(`python -m xyplane --mcp`, `xyplane/mcp_stdio.py`): 창 없이 AI 채팅이 파일로 일한다. 도구는 두 묶음이다.
    - 파일 도구(add_data, import_data, make_graph, set_format, run_analysis, make_board, show_graph, export_graph, save_project, open_in_app 등): `headless.Session`의 기능을 모두 내보낸다. 승인 카드가 없다. 사용자가 AI 클라이언트에 이 서버를 직접 등록했고, 도구는 파일과 메모리 프로젝트만 건드린다. 덮어쓰기는 `overwrite=true`를 명시해야 한다. 상대 경로는 `Documents\XYplane` 아래로 제한한다. show_graph는 PNG를 채팅에 돌려준다.
    - 앱 연결 도구(app_*): 실행 중인 창의 External MCP 서버로 전달한다. 바꾸는 명령은 창의 승인 카드를 그대로 거친다. 서버가 꺼져 있으면 켜는 방법을 알려 준다.
  - 백그라운드 모드(`python -m xyplane --background [file] [--python job.py] [--save] [--export] [--overwrite]`, `xyplane/headless.py`): 승인 카드가 없다. 사용자가 스크립트를 직접 실행하기 때문이다. 종료 코드는 0 성공, 1 실행 오류, 2 인자 오류다. `--save`와 `--export`는 `--overwrite` 없이 기존 파일을 덮어쓰지 않는다.
  - 헤드리스 세션(`headless.Session`)은 숨은 MainWindow를 만들고 같은 모델 함수를 쓴다. 헤드리스 전용 계산 경로를 따로 두지 않는다. 그래서 창과 결과가 같다.
    - 그래프 종류는 Plot 창의 목록(`picker.PLOT_TYPES`)에서, 분석은 분석 목록(`analysis_ops.OPS`)에서 읽는다. 새 종류나 분석을 목록에 더하면 세션, stdio MCP, Claude 스킬에서도 바로 쓴다.
    - 서식은 `xyplane/plot/formatting.py`가 이름과 값으로 읽고 바꾼다. 값의 범위는 Properties 패널과 같다. 값 하나가 틀리면 아무것도 바꾸지 않고, 맞는 이름과 값을 오류 문구에 적는다.
    - 그래프가 쓰는 데이터를 지우려면 `force`를 명시해야 한다. 세션의 변경에는 Undo가 없다.
    - 창에서만 쓰는 기능: 마우스 도구, 확대, 탭, 설정, 보드의 Free 배치와 메모 카드.
  - 가비지 수집(`xyplane/guigc.py`): 자동 수집을 끄고, 화면 스레드가 1초마다 필요한 만큼 수집한다. 작업 스레드에서 수집이 돌면 Qt 객체를 그 스레드에서 지워 프로그램이 죽을 수 있기 때문이다. stdio MCP 서버는 이벤트 루프가 없으므로 도구 호출을 시작할 때 수집한다. 작업 스레드가 신호를 보내는 QObject는 `background.keep_on_gui_thread`로 등록한다.
  - Qt 객체는 만든 스레드에서만 쓴다. QApplication은 하나, GUI 스레드는 메인 스레드 하나다. stdio 서버의 동기 도구는 메인 스레드에서 돌고, app_* 도구는 Qt를 만지지 않는 async 함수다.
  - Claude 스킬(시제품, `skill/xyplane`): 온라인 Claude의 Linux 실행 공간에서 `--background`로 그래프와 `.xyp`를 만든다. 프로그램 코드는 고치지 않고 그대로 넣는다. claude.ai가 ZIP 속 파일을 200개까지만 받으므로 창에서만 쓰는 아이콘은 뺀다. PySide6는 실행할 때 PyPI에서 받는다. 글꼴(Liberation Sans, NanumGothic)은 스킬에 넣는다. `python tools/build_skill.py`가 홈페이지에서 받는 `docs/skill/xyplane-skill.zip`을 만든다. `xyplane/`이나 `skill/`을 고쳐 공개할 때 다시 만든다.
  - 콘솔 실행 파일 `xyplane-cli.exe`: `--background`와 `--mcp`는 stdin/stdout이 필요하다. 창 없는 `XYplane.exe`에는 콘솔 입출력이 없어서 같은 `_internal`을 쓰는 콘솔판을 따로 둔다. PATH에 넣지 않고 바로가기도 만들지 않는다. 설치판 기본 위치는 `%LOCALAPPDATA%\Programs\XYplane`이다.
### 데이터 모델과 `.xyp`
- 프로젝트 트리 항목: 폴더, Book, 그래프, 보드, 메모. 항목마다 고유 id가 있다.
  - 항목을 트리에서 끌어 폴더(또는 폴더 안 항목) 위에 놓으면 그 폴더 끝으로 옮긴다. 놓을 폴더 행에 테두리를 그린다. 여러 개를 함께 옮길 수 있고, 폴더는 안의 항목과 함께 옮긴다.
  - 폴더가 아닌 항목은 프로젝트 바로 아래로 옮길 수 없다. 폴더는 자기 자신이나 그 안의 폴더로 옮길 수 없다.
  - 옮기기는 Undo 한 번으로 원래 폴더의 원래 자리로 돌아간다. 열린 탭은 그대로 둔다.
- 시트는 트리 항목이 아니다. Book 안에만 있다. 시트와 열에도 고유 id가 있다.
- 열: 이름, 긴 이름, 단위, 역할, Comments, 식(F(x)), 값. 역할은 X, Y, Z, YErr, Label 중 하나다.
- 열 값은 숫자(float64) 또는 문자다. 정수를 넣으면 float64로 바꾼다.
- `.xyp`는 zip 파일이다.
  - `project.json`: `format`(`xyplane-project`), `version`, 트리, 열 정보, 그래프와 보드 설정, 문자 열 값.
  - `data/<열 id>.npy`: 숫자 열 하나에 파일 하나.
- 헤드리스 세션은 프로젝트 모델(`Project`, `Book`, `Sheet`, `Column`, `Graph`)을 창과 같은 함수로 만들고 바꾼다. `.xyp` 저장과 열기, 잠금 파일, 외부 변경 확인도 같은 경로를 쓴다. 저장은 기존 파일을 `overwrite` 없이 덮지 않는다.
- `.npy`는 pickle 없이 읽는다. 남이 만든 파일을 열어도 코드가 실행되지 않게 하기 위해서다.
- 지원하는 것보다 새 `version`의 파일은 열지 않는다.
- 저장은 임시 파일에 쓴 뒤 바꿔 넣는다. 저장이 실패해도 기존 파일은 남는다.
  - 바꿔 넣기 전에 디스크에 내려 쓰고(`fsync`) 임시 파일을 다시 읽어 검증한다(zip CRC, `project.json`, 숫자 열 파일).
  - 사용자가 저장하면 이전 파일을 `<이름>.xyp.bak` 하나로 남긴다. 복구 백업은 `.bak`을 만들지 않는다.
- 열기: 깨진 파일의 읽기 오류는 모두 `XypError`다. 최상위가 폴더가 아니거나 타입이 어긋나면 열지 않는다. 잘못된 열 역할, 글자 필드, 중복 id, 깨진 계열은 고쳐서 열고 상태 줄에 "Repaired: …"로 알린다(`xypfile.load_with_report`).
- 잠금: 프로젝트를 열면 옆에 `<이름>.xyp.lock`(pid, 세션 id)을 둔다. 살아 있는 다른 창이 연 파일은 열거나 Save As 할 때 경고하고 계속할 수 있다. 시작할 때의 자동 열기는 모달 없이 상태 줄에 알린다. 잠금 파일을 쓸 수 없어도 열기는 된다. 닫거나 프로젝트를 바꾸면 지운다(`xyplane/filelock.py`).
- 외부 변경: 열거나 저장한 뒤 파일의 수정 시각과 크기를 기억한다. 저장할 때 달라져 있으면 Overwrite, Save As…, Cancel을 묻는다.
- 처리되지 않은 예외는 크래시 로그에 쓰고 상태 줄에 한 줄로 알린다. 모달은 띄우지 않는다.
- 긴 작업: 파일 가져오기의 파싱과 분석 Apply의 계산은 작업 스레드에서 돈다(`ui/background.run_with_progress`). 0.5초가 넘으면 Cancel이 있는 진행 창(앱 모달)을 띄운다. 그 전에는 입력을 막는다. 취소하면 아무것도 바꾸지 않는다. 취소한 작업은 데몬 스레드에서 끝까지 돌고 결과를 버리며, 앱 종료를 붙잡지 않는다. 기다리는 동안 창 닫기도 막는다. 미리보기, 자동 재계산, DOE 설계 만들기는 UI 스레드에 둔다.
- 결과 신뢰 정보: 피팅 결과 표(Linear, Polynomial, Nonlinear, Multiple Regression, Global Fit)에 Condition number를, 비선형과 전역 피팅에는 Converged(1/0)와 Iterations(함수 평가 횟수)를 더한다. 수렴하지 않았거나 조건수가 1e12를 넘으면 방법 설명 줄에 경고를 붙인다. 조건수는 열을 노름으로 나눈 행렬로 구해서 X의 단위를 바꿔도 같다. 비선형과 전역 피팅은 야코비안을 수치 미분으로 구하므로, 가장 작은 특이값이 반올림 오차의 1000배보다 작으면 조건수를 inf로 하고 경고한다(`b*c*x`처럼 따로 구할 수 없는 매개변수). 결과 시트의 `origin`에 `app_version`을 적는다. 로그 축에서 그리지 못한 점이 있으면 그래프 탭의 상태 줄에 개수를 보인다.
- 선형·다항 최소제곱은 열을 스케일한 설계 행렬의 SVD로 계수와 공분산을 구한다. X가 크고 폭이 좁아도 표준오차가 맞다.
- 릴리스 빌드는 `requirements.lock`의 고정 버전으로 설치한다. `XYPLANE_SIGN_CERT_SHA1`이 있으면 exe와 설치 파일에 서명한다. 업데이트 확인은 XYplane의 GitHub Releases 주소만 연다.
- macOS판: `packaging/build_macos.sh`가 `XYplane.app`과 DMG를 만들고, `packaging/smoke_macos.sh`가 DMG에서 꺼낸 앱을 실행해 확인한다. macOS에서만 만들 수 있어서 GitHub Actions `release.yml`의 `build-macos`가 만든다.
  - 최소 버전은 GitHub Actions에서 실제로 실행해 볼 수 있는 가장 오래된 macOS로 정한다.
  - 고정한 `cryptography`에 Intel Mac용 wheel이 없어서 Apple Silicon용만 만든다.
  - Developer ID 인증서가 없어서 ad-hoc 서명만 한다. 사용자는 처음 실행할 때 시스템 설정의 개인정보 보호 및 보안에서 한 번 허용한다.
  - Finder에서 연 파일은 인자가 아니라 이벤트로 온다. 이미 열린 창이 그 파일을 열고, 저장하지 않은 변경이 있으면 먼저 묻는다.
  - 메뉴는 Windows와 같이 창 안에 둔다. 글꼴은 시스템 글꼴, 단축키 표기는 macOS 방식(⌘K)이다. `delete` 키(Backspace)도 선택 항목을 지운다.
  - API 키는 저장하지 않고 앱 세션 메모리에만 둔다. 아이콘은 `branding/macos/xyplane-light.icns`이다.
- 복구 백업: 설정한 간격(기본 5분)마다 쓰고, 작업이 바뀐 뒤 10초 동안 다른 변경이 없을 때도 쓴다. 다음 실행 때 복구를 묻는다.
  - 닫지 않고 끝난 세션의 백업은 물어보기 전에 문서 폴더의 `XYplane\Recovered`에 복사한다. Recover, Discard, Later 어느 것을 골라도 사본은 남는다.
  - 사본 이름: 한 번 저장한 프로젝트는 `<프로젝트 이름> <날짜> <시간>.xyp`, 아니면 `<날짜> <시간>.xyp`. 시간은 마지막 백업 시각이다(종료 시각과 10초 안팎 차이).
  - 실행 중인 다른 XYplane 창의 백업은 복구 대상이 아니다. 세션 id의 프로세스가 살아 있으면 건너뛴다.
  - File > Open Recovered Folder가 이 폴더를 연다. 사본은 자동으로 지우지 않는다.
- 비정상 종료 기록: 실행하는 동안 `crash-native-*.log`를 열어 둔다. Qt 안에서 죽어도 Python 스택이 남는다. 정상 종료하면 빈 파일을 지운다.
- 그리기: 2000점 이상인 선은 그리기 전에 0.05 pt 폭 세로 칸마다 첫 점, 최저점, 최고점, 끝 점만 남긴다. 그림은 같고, 많은 점을 가진 선도 바로 그려진다.

### 그래프 기본 서식
- 기준은 사용자가 준 예시 그림이다(300 dpi, 3216 × 2462 px). 300 dpi로 내보내면 이 그림과 같은 크기와 비율이 나와야 한다.
- 크기 단위는 pt(1/72 in)다. 선 굵기, 글자, 기호, 눈금 길이 모두 pt로 적는다. 1 pt는 300 dpi에서 4.17 px다.
- 수치는 예시를 픽셀로 재서 얻었다. 위치는 선의 중심 기준이다.

| 항목 | 값 |
|---|---|
| 페이지 | 272.29 × 208.45 mm (10.72 × 8.207 in) |
| 축 상자 | 폭 185.76 mm, 높이 149.61 mm. 눈금 숫자와 축 제목까지 포함해서 페이지 가운데에 둔다(왼쪽 55.26 mm, 위 18.48 mm). 예시 그림의 위치(왼쪽 48.73 mm, 위 24.17 mm)는 따르지 않는다 |
| 축 틀 | 4면, 검정, 1.5 pt |
| 눈금 | 4면 모두 안쪽. 굵기 1.5 pt. 주 눈금 8 pt, 보조 눈금 4 pt. 주 눈금 사이에 보조 눈금 1개 |
| 눈금 숫자 | Arial 18 pt. 축 선 중심에서 숫자까지 10 pt |
| 축 제목 | Arial 22 pt. 단위는 `Wear (mg)`처럼 괄호로 쓴다 |
| 기호 | 9 pt. 첫 계열은 채운 네모, 색 `#515151` |
| 데이터 선 | 0.5 pt. 첫 계열은 검정. 300 dpi에서 2 px |
| 범례 | 기본은 축 상자 안 왼쪽 위(상자 왼쪽에서 37 pt, 위에서 30 pt). 틀 0.5 pt. 글자 Arial 22 pt. Place: Inside top left, top right, bottom right(안쪽은 같은 거리), Outside left, right(상자 위. 범례 틀 왼쪽 또는 오른쪽 바깥 가장자리를 상자 틀 바깥 가장자리에 맞추고, 범례 아래 가장자리와 상자 위 가장자리 사이 3 mm. 위쪽 눈금 숫자가 있으면 숫자 위로 3 mm). 바깥 범례가 들어가도록 페이지가 늘고 여백은 그대로다. Where dragged: 사용자가 끌어 놓은 자리 |
| 내보내기 | 기본 300 dpi. PNG, TIF(LZW 압축), JPG, PDF(벡터, 같은 페이지 크기) |

- 계열 색 순서: `#515151`, `#F14040`, `#1A6FDF`, `#37AD6B`, `#B177DE`, `#CC9900`, `#00CBCC`, `#7D4E4E`, `#8E8E00`, `#FB6501`, `#6699CC`, `#6FB802`(12개). 사용자가 쓰던 그림과 한 논문에 섞여도 색이 맞게 하기 위해서다.
  - 예시의 선 그래프는 첫 계열이 검정(`#000000`)으로 그려졌다. 점 그래프는 첫 색 `#515151`이다. 4단계에서 선 그래프의 첫 색을 검정으로 둘지 정한다.
- 기호 모양 순서는 4단계에서 정한다.
- 데이터(선, 기호, 오차 막대)는 축 상자 안쪽만 그린다. 상자 경계에 걸친 기호도 상자 선에서 잘린다. 축 범위 밖의 점은 보이지 않는다. 범례와 글자는 자르지 않는다.
- 그래프에서 계열을 고르면 그 계열의 선과 기호만 강조한다. 계열 전체를 둘러싸는 상자는 그리지 않는다. 축, 범례, 축 상자처럼 하나로 된 대상만 점선 상자와 손잡이로 표시한다.
- 논문 한 단(90 mm)에 넣으면 그림이 약 0.33배로 줄어든다. Figure에서 이 축소를 다룬다.
- 4단계에서 렌더러를 만들면 예시와 같은 데이터로 그려서 픽셀 위치를 비교하는 테스트를 둔다.

### 색
| 용도 | 값 |
|---|---|
| 글자, 축 | `#0B2242` |
| 보조 글자 | `#3B5578`, `#5D7896` |
| 강조(선택, 활성 탭) | `#0992AA`, 연한 배경 `#E3F4F6` |
| 보조 강조(Y 열, 데이터 점) | `#FF6D1A`, 연한 배경 `#FFF1E8` |
| Z 열 | `#3B5578`, 연한 배경 `#EEF2F8` |
| 패널 배경 | `#F8FAFD`, 작업 영역 `#FFFFFF` |
| 경계선 | `#DDE6F0`, `#CBD8E6` |

### 웹 버전 (`web/`)
- 데스크톱 코드(`xyplane/`)를 고치지 않고 브라우저에서 그대로 실행한다. 페이지가 Python(Pyodide), NumPy, SciPy, 프로그램을 내려받아 방문자의 컴퓨터에서 돌린다. 서버는 계산하지 않고, 파일은 그 컴퓨터에 남는다.
- `.xyp`는 데스크톱과 같은 형식이다. 한쪽에서 저장한 파일을 다른 쪽에서 연다.
- 구조는 세 층이다. 층 사이의 메시지는 `web/PROTOCOL.md`에 적는다.
  - `web/py/PySide6/`: 순수 Python으로 만든 PySide6 대역. 배치, 스타일 시트, 이벤트, 위젯, QPainter를 Qt와 같게 흉내 낸다. QPainter는 화소를 그리지 않고 그리기 목록을 남긴다.
  - `web/py/xyweb/`: 브라우저에서의 시작과, 브라우저에 없는 것(스레드, 로컬 서버, 폴더, 새 창)의 대체.
  - `web/js/`: 페이지. 그리기 목록을 canvas에 그리고, 글자 입력 칸, 파일 선택, 클립보드를 맡는다.
- Python은 worker에서 돌고 공유 버퍼에서 이벤트를 기다린다. 그래서 `app.exec()`와 `dialog.exec()`가 데스크톱처럼 동작한다. 이 버퍼 때문에 페이지는 cross-origin isolated여야 한다. `web/serve.py`가 그 헤더를 보내고, 헤더를 못 보내는 정적 호스트에서는 `coi-sw.js`가 대신한다.
- 브라우저용으로 프로그램 파일을 고치지 않는다. 차이는 대역(Qt와 같게 고친다)이나 `web/py/xyweb/patches.py`(브라우저에 없는 것)에 둔다.
- 대역의 새 비공개 이름은 `_q_`로 시작한다. 프로그램의 하위 클래스 이름과 겹치면 안 되기 때문이다. `web/tools/check_names.py`로 확인한다.
- 실행: `python web/build.py`, `python web/serve.py`, `http://localhost:8765/`. `xyplane/`이나 `web/py/`를 고치면 `build.py`를 다시 실행한다.
- 확인: `python -m pytest web/tests`, `node web/tests/display_test.mjs`, `node web/tests/paint_replay_test.mjs`, `node web/tests/outline_test.mjs`. `web/tools/desktop_suite.py`는 `tests/`의 데스크톱 테스트를 대역 위에서 돌린다. 크기와 화소는 실제 Qt와 비교한다(`web/tools/qtcompare.py`).
- 데스크톱과 다른 점:
  - 파일은 브라우저의 파일 선택 창으로 열고 저장한다. 저장 창이 없는 브라우저에서는 내려받기로 저장한다.
  - 프로그램 폴더(로그, 복구한 프로젝트)는 zip으로 내려받는다. New project는 새 탭을 연다.
  - PDF와 SVG 내보내기는 벡터다. 브라우저는 글꼴 파일을 주지 않으므로, PDF의 글자는 크게 그린 글자의 윤곽을 따서 글꼴로 넣는다. 글자를 선택하고 검색할 수 있다. 그림이나 그라데이션이 든 페이지는 300 dpi 그림으로 담는다.
  - 외부 도구용 MCP 서버와 폴더 선택은 데스크톱 프로그램이 필요하다. 탭을 조종하는 도구는 아래의 스크립트 인터페이스를 쓴다.
  - Recovered 폴더의 사본은 탭을 닫으면 없어진다.
- 입력기(한글 등)로 셀에 바로 치면 셀 편집기가 열린다. 조합이 끊기지 않게, 키를 받는 숨은 입력 칸이 편집기 자리에서 편집기 역할을 한다.
- 스크립트 인터페이스: 브라우저 탭을 조종하는 도구(브라우저 도구를 쓰는 AI 등)가 `window.xyplane`으로 열린 창을 다룬다. `await xyplane.help()`가 도구 목록을 주고, `await xyplane.call(name, args)`가 하나를 실행한다. 결과는 JSON이다.
  - 화면을 canvas에 그리므로 페이지에 읽을 글자가 거의 없다. 그래서 인터페이스가 있다는 안내를 페이지의 글자와 접근성 트리에 둔다(`index.html`의 `#scripts`).
  - 데이터와 그래프 도구(`add_data`, `make_graph`, `set_axis`, `set_title`, `get_format`, `set_format`, `run_analysis`, `open_item`)는 백그라운드 모드(`xyplane/headless.py`)의 검사와 오류 문구를 쓴다. 변경 하나가 Undo 한 단계다.
  - 명령 도구(`list_commands`, `run_commands`, `approval_status`)는 데스크톱에서 외부 MCP 클라이언트가 가는 길을 그대로 간다. 저장, 내보내기, 삭제, 열기, 새 프로젝트는 창의 승인 카드를 기다린다.
  - 셀 값을 돌려주는 도구는 없다. 분석 도구도 결과 숫자 대신 추가한 항목의 이름만 준다. 대화상자나 메뉴가 열려 있으면 변경 도구는 `{status: "busy"}`를 준다.
  - 코드는 `web/py/xyweb/automation.py`와 `web/js/main.js`에 있다.
- 복구 백업은 방문 사이에 남는다. 페이지가 프로그램의 복구 폴더 파일을 브라우저의 IndexedDB에 보관한다(`web/js/keep.js`, `web/py/xyweb/keep.py`). 저장하지 않은 작업이 있는 탭을 닫거나 새로 고치면, 다음 방문 때 프로그램이 Recover / Discard / Later를 묻는다.
  - 열려 있는 탭의 백업은 그 탭의 것이다(Web Lock으로 표시한다). 두 번째 탭은 그 백업을 묻지 않는다.
  - Recover 뒤에는 복구한 작업의 백업을 바로 쓴다. 데스크톱에서는 Recovered 폴더의 사본이 그 사이를 지키지만, 브라우저에서는 그 폴더가 탭과 함께 없어지기 때문이다. Discard는 탭을 닫으면 되돌릴 수 없다.
  - 보관 장소는 브라우저 프로필과 사이트 주소에 속한다. 다른 브라우저, 시크릿 창, 사이트 데이터 삭제 뒤에는 백업이 없다.
- 공개: `https://bokchoichalie.github.io/XYplane/app/`. GitHub Pages가 `main`의 `docs/`를 내보내므로 페이지는 `docs/app/`에 둔다.
  - `python web/publish.py`가 `build.py`를 실행하고 페이지, 스크립트, `dist/app.zip`, 라이선스를 `docs/app/`에 복사한다. 그 폴더를 커밋하고 push하면 공개본이 바뀐다.
  - `docs/app/`은 결과물이다. 직접 고치지 않는다. `web/`을 고치고 다시 내보낸다.
  - 압축 파일은 작업 폴더의 `xyplane/`을 담는다. 커밋하지 않은 수정도 같이 공개된다.
  - GitHub는 헤더를 보낼 수 없다. 서비스 워커(`coi-sw.js`)가 격리 헤더를 붙이고 페이지가 한 번 새로 고친다.

## 2. 남은 결정

1. (정함) 글자와 도형의 위치 기준: 글자, 사각형, 타원은 Page, 선과 화살표는 Data.
2. 개발용 Python. 지금 `.venv`는 Microsoft Store판 Python 3.13으로 만든다. 이 경우 작업 표시줄에 Python 아이콘이 나온다. Store판은 `AppData`에 쓰는 파일을 패키지 전용 폴더로 돌릴 수 있다. 설정 파일을 `AppData`에 저장하는 단계에서 일반 설치판 Python으로 바꿀지 정한다.
3. 새 그래프 종류에서 임시로 정한 값:
   - (정함) 통계 정의: Box 사분위수의 선형 보간, Q-Q 위치 (i − 0.5)/n, 관리도 σ 추정(이동 범위 / 1.128).
   - (정함) 3D 보기 각도: 기본은 3D Surface와 같은 각도다. Rotate 3D 도구로 끌어서 돌려 본다.
   - (정함) 3D 글자 크기: 3D Surface를 따라 기본 서식(18/22 pt)보다 작게 둔다. 눈금 줄이 셋이라 크게 하면 겹친다.
   - (정함) Free 스냅: 붙을 변이 없을 때 8 px 격자에 맞추는 동작을 남긴다(Alt로 끔). 작업 공간은 보이는 영역이다.
4. 웹 버전:
   - (정함) 공개: 사용자의 GitHub Pages, `docs/app/`. 첫 방문에 Pyodide CDN에서 약 40 MB를 받는다. 소개 페이지(`docs/index.html`)의 Try it in the browser 단추가 `app/`을 연다.
   - (정함) 소개 페이지는 영어(`docs/index.html`)와 한국어(`docs/ko/index.html`) 두 벌이다. 상단 단추로 바꾸며, 보던 구역이 그대로 열린다. 영어 페이지만 손으로 고친다. 한국어 글은 `tools/site_ko.py`에 두고 `python tools/build_site.py`로 한국어 페이지를 만든다. 한쪽에만 있는 글이 있으면 만들기가 멈추고 테스트도 실패한다. 프로그램 화면이 영어이므로 메뉴와 단추 이름은 영어로 둔다. 페이지는 웹 버전을 첫 단추로 내세우고 글을 짧게 둔다. 자세한 설명은 README에, 릴리스 목록은 GitHub Releases에 둔다. 그림은 `python tools/site_images.py`가 지금 프로그램으로 다시 만든다. 화면이 바뀌면 다시 실행한다.
   - Assistant의 네트워크 호출. 브라우저에서는 지금 동작하지 않는다. API 키를 브라우저에 둘지도 같이 정한다.
   - (정함) 복구 백업은 방문 사이에 남긴다. 남은 것은 최근 파일 목록이다. 브라우저에서는 파일 경로를 다시 열 수 없어서 지금은 남기지 않는다.
   - 확인할 범위. 지금까지 Windows의 Chromium 계열 브라우저에서만 확인했다. 실제 한글 입력기, 다른 브라우저, Windows 밖의 글꼴은 확인하지 않았다.

## 3. 진행 순서

1. 빈 Qt 창, 앱 아이콘, 실행 스크립트.
2. 데이터 모델과 `.xyp` 저장, 열기.
3. 데이터 시트 탭.
4. 그래프 렌더러와 그래프 탭, Properties 패널.
5. 분석(피팅, 통계, 신호 처리).
6. 탭 분할, 보드, Figure.
7. 가져오기(CSV, Excel, `.opju`).
8. 배포용 실행 파일.

계산 모듈은 옮길 때마다 테스트를 같이 옮긴다. 같은 입력이 같은 출력을 내야 한다.
