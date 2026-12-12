# XYplane 인수인계 문서

이 문서는 다른 코딩 도구(예: Antigravity)가 작업을 이어받을 때 읽는다. 작업이 한 단계 끝날 때마다 갱신한다.

## 0. 지금 상태 (여기서 이어서 한다)

### 안티그래비티에서 이어받기

- 로컬 작업 폴더는 `D:\XYplane`, 브랜치는 `main`이다. 앞선 인수인계의 구현 기준은 `7d3f253`(Taguchi L16 호환성)이고, 그 이후에 `v0.1.0` 릴리스 태그 `7ae0648`과 목업 후속 작업이 추가됐다.
- 같은 작업 폴더를 열고 `git status --short --branch`, `git log -8 --oneline --decorate`, `git diff --stat`로 현재 HEAD와 작업 중인 변경을 확인한다. 작업 트리의 미커밋 변경도 인수 범위에 포함하므로 GitHub에서 새로 받은 사본만 보고 현재 코드라고 판단하지 않는다. 기존 변경을 보존하고 원격 반영은 사용자가 요청할 때만 한다.
- `AGENTS.md` → `CLAUDE.md` → 이 문서 0절 → `DESIGN.md`의 해당 절 → `xyplane/ui/__init__.py` 순서로 읽는다. 화면을 고치면 `docs/mockups/`의 관련 목업도 확인한다.
- 먼저 작업 중인 변경의 범위와 테스트 기준선을 확인하고 사용자가 요청한 항목을 이어서 맡는다. 8절은 알려진 제약과 검토 제안을 기록한다.
- [로컬 AI 개발 상태](ASSISTANT.md#로컬-ai-개발-상태)를 기록했다. 기존 Assistant 연결은 별도 로컬 서버를 통한 검증용으로 유지한다. 모델과 실행 환경의 제품 탑재, 모델 다운로드·시작 기능, 기본 모델 지정, 가중치 학습은 보류한다.

### 완료한 동작과 검증 기준

- B3 후속 완료. 떨어진 창은 부모가 없는 독립 창이다. `all_editors(kind=None)`가 메인 탭과 독립 창의 편집기를 찾는다.
- F1 완료. 시트를 아래로 스크롤해도 위의 네 머리 행을 편집할 수 있다. Qt가 시트 스타일을 적용한 뒤 여백을 포함한 행 머리글 폭을 잰다.
- 시트 Unit 행과 Properties에서 단위를 고른다. 같은 종류에는 값 환산과 라벨 변경 선택이 있다. 다른 종류에는 수식을 입력해 새 열을 만든다.
- D1 검증에서 그래프 입력 칸과 버튼, 시트 머리글이 창 폭 4개와 배율 3개, 글꼴 2종에서 모두 보였다. 페이지 막대는 좁아지면 픽셀 수를 말줄임하고 형식 드롭다운과 `Page…`를 사용한다.
- 메인 창은 Qt 논리 폭 1100px 이하에서 Project와 Properties를 아이콘 줄로 접는다. 열면 그래프 페이지 막대 아래에 겹치며 넓은 창으로 돌아가면 이전 패널 폭을 복원한다.
- E1 Assistant 패널을 연결했다. GitHub 목업에 맞춰 모델 표시, 설정 팝업, 승인 카드, 사용량 줄과 입력창을 배치했다. 키는 앱 세션에만 둔다.
- [Assistant 자연어 테스트 목록](ASSISTANT_TEST_CASES.md)에 연결이 필요한 기능 위주로 한국어 요청 70개와 기대 동작을 기록했다. 열 이름 지정과 동명 열 확인을 먼저 연결할 때 A01~A06을 사용한다. 사례 ID·문장 중복과 문서 링크를 확인했고 전체 offscreen 테스트 770개가 통과했다.
- [공학 데이터 후처리 자연어 사례](ASSISTANT_ENGINEERING_CASES.md)에 인장시험, 스무딩·FFT·피크, 교정, 피로·수명, 기울기·적분 사례 36개를 추가했다. 기대 동작에 입력 열·단위·계산 구간·되묻기 기준을 적었다. 기존 스무딩·FFT 필터·적분·곡선 평균부터 연결할 수 있다. 사례 구조와 수치 예시를 확인했고 전체 offscreen 테스트 770개가 통과했다.
- 합성 프로젝트와 로컬 Qwen3.5-9B로 일반 70개·공학 36개 요청을 현재 Assistant에 각각 한 번 보냈다. 프로젝트 편집 74건, 승인 카드 21건, 텍스트만 7건, 호출 후 편집 없음 4건을 관찰했다. 동명 열 요청은 빈 그래프 생성, 스무딩은 선형 피팅, 구간 탄성계수는 축 범위 변경으로 잘못 이어졌다. 이 시험은 미연결 기능의 현재 반응을 확인한 것이다. 연결된 기능 대조군 3건, 공학 계산 직접 검증 11건, 전체 offscreen 테스트 770개가 통과했다.
- 텍스트 요청 검증(`assistant_intent.py`)을 추가했다. 스무딩·평활화·smoothing 등 한영 표현을 인식하고, 미연결 요청을 앱에서 중단한다. 동명 열은 워크북·시트 후보를 번호로 고르게 한다. 같은 106개 재시험에서 모델 호출·엉뚱한 편집·승인 카드가 모두 0건이었고 실제 Qwen3.5-9B 대조군 3건과 전체 offscreen 테스트 782개가 통과했다. 이름을 지정한 열로 바로 실행하는 도구 연결은 남았다.
- [Assistant 기능 목록](ASSISTANT.md)에 현재 실행할 수 있는 기능과 연결이 필요한 기능을 정리했다. 선택한 시트 열로 산점도 만들기와 선택한 숫자 Y 열 또는 그래프 계열의 선형 피팅을 연결했다. 두 동작을 함께 요청하면 새 그래프에 피팅을 적용하고 프로젝트 Undo 한 단계로 기록한다. 로컬 Qwen3.5-9B로 두 명령을 따로 보낸 경우와 한 문장으로 보낸 경우를 검증했다. 전체 offscreen 테스트 770개 통과.
- 로컬 Assistant에 기능별 도구를 전달한다. 한 축 범위와 두 축 범위, 자동 스케일, 워크북 만들기 등을 기존 승인·Undo 경로에 연결했다. 동일한 한국어 요청 6개를 각 3회 실행했다. Qwen3.5-2B Q4_K_M은 0/18 → 9/18(5800X CPU, 중앙값 2.225 → 3.135초), Qwen3.5-9B Q4_K_M은 12/18 → 18/18(RTX 3060, 1.600 → 1.130초)였다. 2B는 모호한 요청에 임의의 범위를 적용해 그램 기본 후보 검증이 남았다. 전체 offscreen 테스트 766개 통과.
- 내장 Assistant에서 클라우드 Nemotron 3.5 Lightning(Kilo Gateway)과 로컬 Qwen3-4B(llama.cpp)로 X축을 1–9로 바꾸고 Undo/Redo와 .xyp 재열기를 확인했다. 패널 사용량은 실제 응답과 각각 일치했다. 클라우드는 입력 533 + 출력 139 = 672 토큰, 비용 USD 0.000000을 표시했다. 로컬은 입력 377 + 출력 40 = 417 토큰을 표시했다. 클라우드 모델에 두 축을 한꺼번에 요청한 시험에서는 X축 호출 한 건만 반환했다.
- Assistant 설정의 `External MCP…`에서 로컬 서버를 시작하고 URL과 Bearer 토큰을 확인한다. 설정을 닫은 뒤 같은 컴퓨터의 Streamable HTTP 클라이언트에 URL과 `Authorization: Bearer <token>` 헤더를 넣는다. 서버를 다시 시작하면 URL과 토큰이 바뀐다. MCP에서 시트 값을 읽으려면 `Share data values with MCP clients`를 켠다.
- MCP 도구는 `list_commands`, `project_summary`, `run_commands`, `approval_status`다. `run_commands`는 변경을 한 Undo 단계로 기록한다. 승인 요청의 `ticket`은 `approval_status`에서 조회한다.
- MCP Inspector CLI 2.18.0에서 도구 조회, 축 범위 일괄 변경, 저장 승인·취소와 .xyp 재열기를 검증했다. 독립 창과 Overview에서는 Edit 메뉴의 Undo/Redo를 확인했다. Overview에서 외부 명령이 프로젝트를 편집하면 메뉴가 프로젝트 Undo를 사용한다.
- Codex CLI 0.174.0-alpha.17의 실제 모델이 MCP로 두 축을 일괄 변경하고 그래프 삭제 승인을 요청했다. XYplane에서 승인한 뒤 모델이 완료 상태를 읽었다. Edit 메뉴에서 삭제를 Undo하고 두 축을 한 번 더 Undo했다. 축 Redo와 .xyp 재열기도 확인했다. 비대화형 Codex 실행에서는 테스트 세션의 `run_commands`만 미리 허용했다.
- C4 완료. 범주별 빈도·누적 백분율 파레토와 DOE 효과 파레토를 추가했다. Weibull 확률지, 등고선·반응표면, PCA 점수·바이플롯, 덴드로그램, 산점도 행렬, 주효과와 교호작용을 선택판에 연결했다.
- Plot 선택판은 검색, 분류 탐색, 선택한 열의 미리보기를 제공한다. Plot 하위 메뉴에서 사용 가능한 종류를 고르면 즉시 그린다.
- Overview와 보드의 Full screen은 현재 배열을 읽기 전용으로 보여 준다. Free에서는 Fit 배열을 쓴다. Save as board는 Overview 뒤, 그래프 도구 앞에 있다.
- Project 트리의 Overview 항목으로도 작업판을 열 수 있다. 항목은 프로젝트를 다시 열 때 생성한다.
- Overview에서 선택한 그래프에 포인터, 축 이동·확대, 글자와 도형 도구를 쓴다. Fit page는 Free에서 해당 카드를 화면에 맞추고 Grid에서는 카드가 보이도록 스크롤한다. 그래프 편집은 프로젝트 Undo에 기록한다.
- PCA 분석은 점수·적재·바이플롯·스크리 중 하나를 그린다. 선택판에서도 네 종류를 고를 수 있다.
- 빈 프로젝트에서 DOE 계획의 미리보기를 열 수 있다. 계획 Book은 Apply에서만 생성한다. 기존 계획을 다시 적용할 때 새 인자 이름이 사용자 열과 겹치면 오류를 표시하고 기존 데이터와 Undo/Redo 기록을 보존한다.
- 새 Taguchi L16 계획의 6–8인자 기본 열은 Ross의 기준표에 따라 1, 2, 4, 7, 8, 11, 13, 14 순서에서 필요한 수만큼 고른다. 이전 .xyp는 저장된 열을 사용하며, 같은 배열과 인자 수로 다시 Apply해도 실행 순서와 응답의 행 대응을 유지한다. [기준표 49쪽](https://srehsv.com/wp-content/uploads/2017/11/RAM10-C4_Martin-Farrington-Whats-the-Point-of-DOE.pdf#page=49)
- Reliability 메뉴에서 Probability Plot, Reliability and Hazard Plots, Accelerated Life 뒤에 Fatigue 하위 메뉴를 둔다. 독립 창과 Overview에서 같은 순서를 확인했다.
- 그래프 분석에서 새 결과 시트를 만들면 원본 그래프 바로 오른쪽에 Book 탭을 열어 결과를 표시한다. 기존 Book 탭은 재사용하며 결과 시트 이름과 분석 이름을 탭 제목과 도움말에 표시한다. 원본이나 Book이 독립 창에 있으면 기존 창 배치를 사용한다.
- 분석이 처음 만든 결과 그래프는 프로젝트 트리에 추가한 뒤 새 탭으로 연다. 같은 분석을 다시 Apply하면 기존 결과 그래프를 갱신하며 현재 탭을 유지한다.
- Properties의 Plot type에서 통계 그래프를 고르면 원본 시트의 열로 현재 탭을 변환한다. 여러 계열과 축 설정을 Undo 한 번으로 되돌릴 수 있다.
- 끝난 웨이브: 1, 1b, 2, 3, 4, 5. 위키 미구현 1묶음(`All series`·빈 기호/무늬·페이지 축소도 드래그)까지 마친 최종 offscreen 전체 테스트 761개 통과.
- 안티그래비티 인수 후 `7d3f253`에서 offscreen 전체 테스트 711개 통과를 다시 확인했다. Store판 Python은 샌드박스 안에서 실행되지 않아 샌드박스 밖에서 돌렸다.
- 같은 커밋에서 `packaging\build.ps1 -Clean`으로 exe와 zip(약 100 MB)을 만들었다. exe는 10초 뒤에도 살아 있었다. 에이전트 환경에서는 창 제목을 읽지 못해 "Untitled - XYplane" 확인은 사용자 화면에서 한다.
- 라이선스는 GPL-3.0-or-later, 저작권자는 `bokchoichalie`다. 루트에 `LICENSE`(gnu.org 원문), `THIRD_PARTY_NOTICES.txt`, `README.md`를 둔다. 고지 파일은 `tools\third_party_notices.py`가 `requirements.txt`의 실행 의존성에서 만든다. 의존성을 바꾸면 다시 실행한다. `build.ps1`도 빌드 때마다 다시 만들고 `LICENSE.txt`와 함께 exe 옆에 복사한다. About 창에 저작권, GPL 고지, 무보증 문구를 둔다.
- 공개 전 점검에서 추적 파일과 전체 기록에 API 키·토큰 형식 문자열과 상용 프로그램 이름은 없었다. `CLAUDE.md`의 개발 위키 주소와 `wiki/`는 공개 전에 둘지 정한다.
- GitHub Pages용 소개 웹페이지를 `docs/index.html`, `docs/favicon.svg`, `docs/img/workspace.png`, `docs/img/overview.png`로 만들고 공개 저장소의 `/docs`로 게시했다(`https://bokchoichalie.github.io/XYplane/`). `v0.1.0` Release를 생성해 `XYplane-0.1.0-win64.zip`을 올렸고 `docs/index.html`의 `DOWNLOAD_URL`을 직접 다운로드 주소에 연결했다.
- 앱 시작 시 `xyplane/app.py`의 `starter_project()`·`build_window()`가 프로젝트 트리에 `Project1` ▸ `Folder 1` ▸ `Book 1`을 만들고 `Book 1` 탭을 연 상태로 띄운다. 새 시트와 빈 시트는 `xyplane/ui/sheet.py`의 `MIN_DATA_ROWS = 32`에 맞춰 4개 머리 행 아래에 최소 32개 빈 데이터 행(또는 실제 행 수 + 1)을 표시하며, 빈 셀에 빈 값을 확정해도 실제 데이터 행은 늘리지 않는다.
- `WIKI.md`·`DESIGN.md` 미반영 항목을 정리했다: 프로젝트 트리 오른쪽 클릭 메뉴(`Open` 또는 `New ▸`, `Rename`/`F2`, `Duplicate`, `Delete`)와 Undo/Redo, Book ↔ Graph 선택 시 트리 배경 강조, 그래프 Properties `Book` 출처 클릭 시 원본 Book/시트 열기, `Help` 메뉴(`Documentation`, `Keyboard Shortcuts`, `Check for Updates`, `Report a Problem`, `Search commands`, `About XYplane`)를 구현했다.
- 그래프 계열 선택 시 작은 창이 여러 개 깜빡이며 버벅이던 문제(`xyplane/ui/picker.py` `PlotTile.note`를 부모 없이 `setVisible(True)` 호출하던 버그와 SVG 아이콘 매번 재파싱)를 수정하고, 목업 1묶음을 반영했다: 시트 Properties(`Formula`, `Role` 5버튼 바, `STATISTICS` 요약), 보드 `Copy` 버튼(`xyplane/ui/board.py`·`figure.py`), Overview 트리 선택 동기화, 상태줄 프로젝트 파일명 표시, 상단 바 아이콘·간격·색을 맞췄다.
- 목업 2묶음을 반영했다(`xyplane/plot/settings.py`, `scale.py`, `render.py`, `xyplane/ui/properties.py`): Plot frame 비율 `W:H`·±2 mm 크기 조절·1 mm 이동·정렬·여백 편집/초기화, 축 `Reverse`·눈금 방향(`In`/`Out`/`Both`)·눈금 색·라벨 형식(`Decimal`/`Scientific`/`Engineering`/`Thousands`·소수 자리·회전·색·굵게/기울임)·주/보조 격자선(`Grid` 섹션), 범례 `Items` 표시/숨김·순서 이동·초기화를 구현했다.
- 목업 3묶음을 반영했다(`xyplane/ui/board.py`, `mainwindow.py`, `picker.py`, `graph.py`): Board 탭에서도 Overview처럼 카드 안 그래프를 직접 선택·편집하고 `LAYOUT` + 그래프 `Properties`를 표시하며, Plot 선택판에 열 매핑 안내와 하단 `Plot into`·`Cancel`·`Plot` 바를 추가했다.
- 1단계(설정 기반·통합 `Settings`·최근 파일·창 상태 기억)를 반영했다(`xyplane/prefs.py`, `xyplane/ui/settings_dialog.py`, `mainwindow.py`, `graph.py`, `board.py`, `app.py`): 공통 `QSettings` 저장소, `File ▸ Settings` 통합 대화상자(General / Autosave / Assistant 탭, 새 그래프 글꼴·내보내기 기본 형식/DPI 적용), `File ▸ Open Recent`(최대 10개·없는 파일 자동 정리·마지막 폴더 기억), 창 크기·위치·최대화·패널 폭 저장/복원, `tests/conftest.py` 테스트 격리 및 단위 테스트 7개(`tests/test_settings_and_recent.py`)를 추가해 전체 offscreen 테스트 737개 통과.
- 2단계(안정성·데이터 보호: 크래시 로그 + 자동 저장/비정상 종료 복구)를 반영했다(`xyplane/crashlog.py`, `xyplane/recovery.py`, `xyplane/ui/mainwindow.py`, `xyplane/app.py`): 전역 예외 훅(`sys.excepthook`·`threading.excepthook`)과 시작 오류 시 `AppData\Local\XYplane\logs`에 로그 저장(최대 20개 유지), `Help ▸ Open Logs Folder` 메뉴 추가, 수정된 프로젝트의 주기적 임시 백업(`AppData\Local\XYplane\recovery`)·정상 저장/새 프로젝트/정상 종료 시 백업 정리·재실행 시 복구 대화상자(`Recover`/`Discard`/`Later`) 구현 및 단위 테스트 7개(`tests/test_recovery_and_crashlog.py`)를 추가해 전체 offscreen 테스트 744개 통과.
- 3단계(일상 사용성: 명령줄 파일 열기 + 실제 업데이트 확인)를 반영했다(`xyplane/updater.py`, `xyplane/app.py`, `xyplane/ui/mainwindow.py`): 실행 인자(`sys.argv`)로 `.xyp`/데이터 파일(`.csv`/`.xlsx`/`.opju`)을 전달하면 시작 시 바로 열기(드래그 앤 드롭은 `xyplane/ui/importer.py`의 `DropFilter`에 이미 구현됨 확인), `Help ▸ Check for Updates`가 비동기로 GitHub Releases 최신 버전을 조회해 최신 여부·다운로드·오류 시 릴리스 페이지 안내, 단위 테스트 5개(`tests/test_startup_and_updater.py`)를 추가해 전체 offscreen 테스트 749개 통과.
- 4단계(목업 잔여 기능: 그래프 툴바 확장 + 개별 점 서식 + 범례 직접 편집)를 반영했다(`xyplane/plot/render.py`, `xyplane/ui/graph.py`, `xyplane/ui/properties.py`): 그래프 툴바에 `Zoom`(영역 드래그 확대)·`Data reader`(가장 가까운 점 X/Y 읽기 십자선·배지·상태줄)·`Mask points`/`Unmask points`(클릭/박스 마스킹 및 자동 축 범위 제외, 원본 데이터 보존) 추가, 계열 Properties에 `Points` 섹션(개별 점 색상·크기·모양·초기화·마스킹 해제) 추가, 범례 항목 더블클릭 인라인 이름 편집(`Esc` 취소, Undo 지원) 구현 및 단위 테스트 5개(`tests/test_graph_tools_and_points.py`)를 추가해 전체 offscreen 테스트 754개 통과.
- 위키 미구현 1묶음(`All series` 2단계 서식·빈 기호/채움 무늬·페이지 축소도 드래그)을 반영했다(`xyplane/plot/settings.py`, `render.py`, `xyplane/ui/graph.py`, `properties.py`): 2개 이상 계열일 때 `Selection`에 `All series` 항목(`Plot type`·`Line`·`Symbol`·`Fill`, `Reset series overrides`) 추가 및 개별 계열 우선 적용, 기호 `Fill`(Filled/Hollow) 및 채움 `Pattern`(Solid/Diagonal/Crosshatch/Horizontal/Vertical/Dots) 렌더링·범례 반영, `Position` 섹션 상단에 `_FrameMinimap` 드래그 이동(페이지 범위 내 1단계 병합 Undo) 추가 및 단위 테스트 4개(`tests/test_wiki_batch_a.py`)를 추가해 전체 offscreen 테스트 761개 통과.
- 앱/브랜드 2단 아이콘 체계를 확정하고 반영했다(`tools/app_icon.py`, `branding/windows/xyplane-light.ico`, `branding/svg/xyplane-app-icon-light.svg`, `branding/png/app/`, `branding/web/`, `docs/favicon.svg`, `xyplane/ui/mainwindow.py`, `README.md`, `CLAUDE.md`, `DESIGN.md`, `tests/test_license.py`): 작업표시줄·시작메뉴·바탕화면·창·웹 파비콘용 작은 아이콘은 원본 4분할 종이비행기(`3.70x`, 기수 `912, 128`) 앞쪽 우하단(`536, 623`)에 배경색 윤곽선으로 분리한 각진 `XY` 모노그램을 조합한 최종안(`16`–`32px`·`docs/favicon.svg`는 바깥쪽 `24px`/`stroke-width="48"`, `48px` 이상·`xyplane-app-icon-light.svg`는 `16px`/`stroke-width="32"`, `16`–`256px` 7프레임 ICO 포함)으로 교체해 바탕화면 좌하단 바로가기 화살표를 회피했고, `About XYplane` 창(`96×96` 픽스맵)과 `README.md` 배너 등 큰 심볼 자리에는 기존 좌표평면·곡선·종이비행기 전체 로고(`branding/svg/xyplane-icon-light.svg`, `xyplane-logo-light.svg`)를 유지하도록 분리해 전체 offscreen 테스트 798개 통과를 확인했다.
- 5단계(Windows 설치 프로그램·CI/CD·문서)를 반영했다(`packaging/xyplane.iss`, `packaging/build.ps1`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `README.md`, `docs/index.html`, `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`, `.github/ISSUE_TEMPLATE/`, `tests/test_packaging_config.py`): Inno Setup 6 기반 `Setup.exe`(설치 폴더 선택·바로가기·`.xyp` 파일 연결·언인스톨러) 및 `SHA256SUMS.txt` 생성 지원, push/PR용 `ci.yml` 및 `v*` 태그용 `release.yml`, 최신 `0.1.1` 기준 `README.md`·`docs/index.html`(설치형+포터블 선택)·커뮤니티 문서를 추가하고 `ci.yml` Windows 러너 통과(`48681389538`)를 확인했다.
- 위키 미구현 2묶음(`Free` 모드 8 px 격자 스냅·`ColorButton` 벌집 색 패널)을 반영했다(`xyplane/ui/board.py`, `xyplane/ui/properties.py`, `tests/test_board.py`, `tests/test_wiki_batch_b.py`): `Free` 레이아웃에서 카드 드래그 시 기본 8 px 격자 스냅(`Alt` 키로 스냅 해제), 색 선택 팝업을 프리셋 14색 + 벌집 36색 + `Custom…` 패널로 교체하고 관련 묶음 136개 테스트 통과를 확인했다.
- Book·Graph·트리 UX 개선 묶음을 반영했다(`xyplane/ui/sheet.py`, `xyplane/ui/mainwindow.py`, `xyplane/plot/scale.py`, `xyplane/plot/render.py`, `tests/test_sheet_excel_and_ux.py`): Book 채우기 핸들(복사/선형 수열/`Ctrl` 단일 숫자 증가), Excel 키보드 탐색(`Enter`/`Shift+Enter`/`Ctrl+화살표`/`Ctrl+Shift+화살표`), 열 헤더 드래그 순서 변경, 열 헤더 우클릭 메뉴(`Delete columns` 등), 다중 X 세트 라벨(`X1`/`Y1`/`X2`/`Y2`/`Z2`), 프로젝트 트리 단일 클릭 탭 전환(`Ctrl`/`Shift` 다중 선택 유지), 초기 자동 스케일 여백(`0..10` → `-2..12`)을 구현하고 관련 10개 테스트 파일 238개 통과를 확인했다.
- 분석·피팅 및 그래프 패닝/확대 중 작은 창 깜빡임·끊김·커서 복귀를 수정했다(`xyplane/ui/graph.py`, `xyplane/ui/analysis_panel.py`, `xyplane/ui/analysis.py`, `xyplane/ui/mainwindow.py`, `tests/test_analysis_ui.py`, `tests/test_graph_tools_and_points.py`): 그래프 도화지(`page_w × page_h`) 밖 좌클릭 또는 우클릭 시 포인터 커서(`pointer`)로 복귀하고 해당 우클릭의 컨텍스트 메뉴를 억제했으며, 패닝/확대 등 분석 기록과 무관한 그래프 변경 시 `_on_graph_changed`/`refresh`가 폼 재구성·오버레이 재계산을 건너뛰도록 시그니처 캐싱(`_snapshot_state`/`force=True`)을 도입했고, `setParent(None)` 전 `hide()`·`_build_form` 일괄 갱신과 함께 관련 4개 테스트 묶음 237개 통과를 확인했다.
- DOE·Reliability 단계별 인터랙티브 가이드(웹 + 앱 내 Help 메뉴)를 추가했다(`tools/generate_guides.py`, `docs/img/guides/*.png`, `xyplane/ui/guides.py`, `xyplane/ui/mainwindow.py`, `packaging/xyplane.spec`, `docs/index.html`, `tests/test_guides.py`, `tests/test_mainwindow.py`): 실제 offscreen 실행 화면을 캡처한 DOE(`Full Factorial` → `Factorial` → `Effects Pareto`)·Reliability(`Bearing Life` → `Weibull` → `Probability Plot`) 4단계 스크린샷 8장을 생성하고, 자동 재생(`Play`/`Pause`)·클릭 이동(`1..4`, `Prev`/`Next`)을 지원하는 `GuidesDialog`(`Help ▸ DOE & Reliability Guides…`)와 `docs/index.html` `#guides` 위젯 및 PyInstaller 번들을 구현했으며 관련 3개 테스트 묶음 83개 통과를 확인했다.
- Note 편집기를 구현하고 등록했다(`xyplane/ui/note.py`, `xyplane/app.py`, `tests/test_note.py`): `NoteEditor`(`editor_kind = "note"`)와 `_NoteProperties`(Sans-serif/Monospace 글꼴, 크기 9–24 pt, 자동 줄바꿈, 실시간 줄/단어/글자 통계), 타임스탬프 삽입, 클립보드 복사, 짧은 시간 병합 Undo/Redo(`_NoteTextCommand`), `.xyp` 저장/불러오기를 구현했고 전체 offscreen 테스트 **805개** 통과를 확인했다.
- 화면을 목업 구조로 다시 짰다. 목업 부품을 `xyplane/ui/kit.py`(입력 칸, 분할 단추, 3열 섹션 격자, 패널 머리글, Copy·Export, 역할 칩, 배지, 말풍선, 팝오버)에 모으고 모든 화면이 이것을 쓴다. 메인 창 틀(`mainwindow.py`, `statusbar.py`, `theme.py`: 글자 12 px, 트리 24 px와 선택 막대, 패널 접기 빈 공간 수정), Book(`sheet.py`, `sheet_header.py`: 역할 칩, 고른 열 강조, COLUMN/VALUES/STATISTICS 패널, 탭 두 번 눌러 시트 이름 바꾸기), 그래프 탭(`graph.py`, `properties.py`, `analysis_panel.py`: 페이지 막대, Selection에서 Page 제거, 경로 줄, Frame 비율 상자, Copy graph format 줄, 패널 잘림 수정), 계열 기능(Error bars, Columns, 색 프리셋과 `color_picker.py`, All series 목록, 기호·선 목록, 점 패널. 옛 값은 가까운 새 값으로 읽는다), Overview(`board.py`: LAYOUT·FIGURE OPTIONS·PROPERTIES, 처음에 첫 그래프 선택), 선택판(`picker.py`), Assistant(`assistant.py`: 설정 팝오버, 답장 정렬 수정)를 바꿨다. API 키는 `xyplane/credentials.py`로 Windows 자격 증명 관리자에 저장한다. 테스트는 개발 PC의 실제 자격 증명을 읽지 않는다(`tests/conftest.py`). 전체 offscreen 테스트 **874개** 통과.
- 목업 남은 차이와 그래프 종류를 마쳤다. 계열 Drop lines, Columns 방향·쌓기, Border, Add error columns to every series(`plot/settings.py`, `data.py`, `render.py`, `ui/properties.py`). 선택판 열 칩과 Options(`picker.py`). Settings 창 Remember key·Forget key(`settings_dialog.py`). 페이지 막대 세 단계 접기(`graph.py`). 시작할 때 마지막 프로젝트 다시 열기(`app.py`). Free 가장자리 붙기(`board.py`). 떨어진 창의 ANALYSIS·상태 줄(`mainwindow.py`, `analysis_panel.py`, `statusbar.py`). 선택판 53종을 모두 그린다: 종류 등록소 `plot/kinds/`(`stats.py`, `three_d.py`, `special.py`, `parallel.py`)와 여러 축 레이아웃 `plot/layout.py`. 검토 2회 후 전체 offscreen 테스트 **1229개** 통과.
- `DESIGN.md` 남은 결정 3을 사용자와 정했다. 3D 그래프에 Rotate 3D 도구를 더했다(`plot/render.py` `Box3D`, `plot/kinds/three_d.py`, `ui/graph.py`, `ui/properties.py`, 아이콘 `icons/ui24/Rotate_3D.svg`). 기본 그림은 예전 고정 사선 투영과 같고, 끌면 턴테이블 정사영으로 돌아간다. 검토 후 3D Bars 면 선택과 그리는 순서, Undo 병합, 도구 켜짐 갱신, Overview Undo, 라벨 겹침을 고쳤다. 전체 offscreen 테스트 **1423개** 통과.
- 3D 축을 가장 왼쪽 바닥 꼭짓점 하나에 모았다(`Box3D._plan`). 뒤쪽 모서리를 지나는 바닥 축의 라벨은 나란한 앞 모서리에 쓴다. 바닥 격자를 기본으로 켜고 Properties의 Floor grid로 끈다(`floor_grid_3d`). 기본 그림은 Y 축 선과 바닥 격자, 꼭짓점 숫자 세 개 자리만 예전과 다르다. 전체 offscreen 테스트 **1433개** 통과.
- Analyze ▸ Materials ▸ Elastic Modulus를 더했다(`calc/materials.py`, `ui/analysis_ops.py` `materials.modulus`). Fit, Chord, Tangent 세 방법, 열 단위 읽기, 하중–변위 변환. 기본 구간은 없고 사용자가 X 구간을 넣는다.
- 그래프 페이지 막대를 바꿨다. W, H를 빼고(페이지 크기는 Properties Page에서만), 왼쪽에 Copy format [Style|All]·Paste, 오른쪽 Copy 옆에 형식·dpi·픽셀 크기를 붙였다. 좁으면 마지막에 Format 메뉴 단추 하나로 접는다. Properties 맨 아래 서식 줄은 Overview에만 남겼다.
- 창 폭 1100 이하에서 패널을 겹쳐 열지 않고 줄 안에 연다. 가운데 작업 영역이 줄어든다.
- 범례를 Pointer로 끌어 옮긴다(편 손/쥔 손 커서, Undo 한 번). Place `free`와 `legend.x_mm`, `y_mm`(축 상자 기준)로 저장한다.
- 아이콘 단추에 툴팁이 두 개 뜨던 문제를 고쳤다(`TipButton.event`가 Qt 기본 툴팁을 막는다).
- Properties Frame의 Ratio 줄을 이름 열 없이 패널 폭 전체로 넓혔다. 패널 240 px에서 숫자가 잘리던 문제다.
- 분석 Op에 `marks`(X 값 필드)를 더했다. 그 분석을 고르면 그래프에 빨간 점선 세로선으로 보이고 Pointer로 끈다. 값이 비었으면 프레임을 가로질러 끌어 구간을 정한다(`render.mark_positions`, `GraphView._mark_grab`, `AnalysisPanel._mark_overlays`). Elastic Modulus와 Offset Yield Strength가 쓴다. By Group과 Evenly Spaced는 `marks_blank="ends"`로 빈 From X·To X를 데이터 처음과 끝에 그린다. Evenly Spaced는 Range(All data / From X to X)를 고르고, Data Reduction 미리보기는 입력 계열 형식으로 그리고, `Show original`(패널 설정 `show_original`, 기본 켬)이 켜지면 원본을 옅게 남기고, 꺼지면 결과가 대신하는 원본 점(구간이 있으면 구간 안만)을 그리지 않는다(`Op.preview_points`, `render._draw_like`, `render._replacing`). Output 탭 Curves는 `This sheet` / `New sheet`. 여러 X: Y는 왼쪽 가장 가까운 X를 쓰고(`model.x_for`, `make_series`, 분석 기본 입력), 시트 머리 칩은 X1·Y1·X2·Y2로 번호 붙인다(`model.role_tags`, `sheet.ROLE_TAG`). 열 머리는 글자(A, B)만 보이고 Name은 툴팁·Properties에 있다. 머리 아래 줄 이름은 Title(`long_name`) / Unit / Legend(`comments`) / F(x)=. 빈 Title은 Name을 회색으로 보인다. 범례는 `model.legend_text`(Legend → Title → Name). 머리 아래 네 줄은 `theme.META_BG`로 칠한다. 편집기 탭(`#EditorTabs`, documentMode 끔)은 accent 테두리 판에 현재 탭이 열려 이어진다. 도구 줄: New·Open·Save | New Book(Ctrl+B)·Import(Ctrl+I, `importer.run_import`) | Overview | (Book) Plot | 열 단추. `add_to_toolbar(before=, after=)`, `add_toolbar_separator(before=)`. Overview 꺼짐은 색 없는 글자 단추. Book 탭은 Overview와 Plot 사이에 구분선이 없다. 패널 머리글은 `PANEL_HEAD` 띠와 INK 제목이다. 접히면 `ruled`가 꺼진다. 오른쪽 분할 `RightSplit`의 손잡이는 접힘 1 px·펼침 5 px로 `_split_panel`이 정한다. 패널 경계선은 `theme.PANEL_EDGE`다. `RightSplit`·`SideSplit`이 양옆 테두리, 도구 줄·상태 줄이 위·아래 선을 긋고, `MainSplit` 손잡이는 줄이 없다. 패널 바탕은 흰색이고 패널 안 QScrollArea 페이지는 투명이다. Properties의 `heading()`은 SectionTitle이다. 접기 단추는 `kit.FoldButton`(그린 꺾쇠). `PropertiesPanel`도 접힌다(`collapsed`, `folds_alone`). 보드에서는 `OverviewPanel.set_properties_open`이 머리글 아래만 숨긴다. `_split_panel(splitter, first_share)`은 두 패널의 접힘 상태로 높이를 정한다. 분석 숫자 칸은 치는 동안 미리보기를 바꾼다(`NumberField(live=True)`).
- Analyze ▸ Materials에 Offset Yield Strength, Tensile Strength, Toughness를 더했다(`calc/materials.py`, `ui/analysis_ops.py`). 넷이 같은 단위 처리(`_stress_strain`)를 쓴다.
- Assistant에 재료 분석 네 명령을 연결했다(`analysis.elastic_modulus`, `offset_yield`, `tensile_strength`, `toughness`). 질문에 X 구간이 있으면 바로 계산하고, 없으면 폼을 연다(`assistant_intent.MATERIALS`).

### 이어서 할 일

1. **지금**. 최신 로컬 커밋과 offscreen 테스트 기준선을 확인한다. 그다음 사용자가 승인한 작업부터 하나씩 진행한다.
2. **다음 배포 전 확인**. Anthropic·Google은 모의 테스트까지 완료했다. 실제 연결과 도구 호출은 다음 배포 준비 단계에서 확인한다. 현재 앱 버전(`__version__`)은 `0.1.1`로 올렸고 직전 릴리스 태그는 `v0.1.0`이다. 남은 단계와 5단계 패키징을 마친 뒤 `v0.1.1` 릴리스 태그와 맞춘다.
3. **사용자 확인**. `DESIGN.md` 남은 결정 3(새 그래프 종류의 임시 정의, 3D 보기 각도와 글자 크기, Free 격자 스냅)을 사용자와 정한다.
4. **Windows 환경에서 별도 진행**. 실제 화면의 125%·150% DPI, 모니터 이동, 탭 드래그와 Esc 취소, 독립 창의 최소화와 앞뒤 순서를 수동으로 확인한다. 자격 증명 관리자 저장의 실제 동작과 exe 빌드·실행 시험도 이 단계에 포함한다. GitHub Release 생성은 사용자 요청 후에 진행한다.

### 작업을 마칠 때

- 해당 설계를 읽고 구현과 테스트를 함께 작성한다. 전체 offscreen 테스트가 통과한 다음 작업으로 넘어간다. 테스트 기준은 3절의 명령과 위의 통과 개수를 사용한다.
- 변경을 다시 검토하며 Undo/Redo, .xyp 저장·재열기, 분리 창, Overview에서의 동작을 확인한다. 0절과 6절 표를 갱신하고 작업 하나당 영어 메시지로 커밋 하나를 만든다. 변경 파일, 전체 테스트 통과 개수, 남은 문제를 한국어로 짧게 보고한다.

## 1. 먼저 읽을 것

1. `CLAUDE.md`: 프로젝트 규칙.
2. `DESIGN.md`: 확정된 설계와 남은 결정. 작업 전에 해당 절을 읽는다. 결정이 바뀌면 이 파일을 고친다.
3. `xyplane/ui/__init__.py`: 화면 모듈 사이의 공개 API 설명. 새 API를 만들면 여기에 적는다.
4. `xyplane/plot/settings.py`: 그래프 settings 형식.

## 2. 지켜야 할 규칙

- UI 글자는 영어로 쓴다. 테마는 light 하나만 둔다.
- 다른 제품의 이름, 아이콘, 화면 배치를 쓰지 않는다. 식별자와 문자열에 상용 프로그램 이름을 쓰지 않는다. 예외는 `.opju` 확장자다.
- 주석은 코드가 왜 그런지 설명할 때만 쓴다. 날짜와 측정 기록은 쓰지 않는다.
- 계산 결과가 바뀌는 수정에는 테스트를 같이 쓴다.
- 커밋과 릴리스는 사용자가 요청할 때만 한다.
- 이전 프로그램 소스 폴더는 읽기 전용이다. 고치지 않는다.
- Windows PowerShell로 파일 내용을 바꾸지 않는다. 비ASCII 글자가 깨진다. 편집기 기능으로 고친다.
- `CLAUDE.local.md`는 커밋하지 않는다(.gitignore에 있다).
- git 커밋 메시지는 파일로 써서 `git commit -F 파일`로 한다. PowerShell here-string을 `-F -`로 넘기면 실패했다.

## 3. 환경

- Windows, Python 3.13, PySide6 6.12. 가상환경은 `.venv`.
- 처음 설정:
  ```powershell
  py -3.13 -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
  ```
- 실행: `run.bat` 또는 `.venv\Scripts\python.exe -m xyplane`.
- 테스트: `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider`. 화면 없는 환경에서는 `QT_QPA_PLATFORM=offscreen`을 쓴다.
- 화면 캡처(offscreen): `QT_QPA_PLATFORM=offscreen`, `QT_QPA_FONTDIR=C:/Windows/Fonts`를 두고 위젯을 `grab().save(...)`한다.
- 실행 파일 빌드: `powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1 -Clean`. 결과는 `dist\XYplane\XYplane.exe`와 `dist\XYplane-<버전>-win64.zip`(약 100 MB). 실행 시험: exe를 띄우고 10초 뒤 프로세스가 살아 있고 창 제목이 "Untitled - XYplane"인지 본다.

## 4. 코드 구조

| 경로 | 내용 |
|---|---|
| `xyplane/model.py` | Project, Folder, Book, Sheet(`origin`), Column, Graph, Board, Note |
| `xyplane/xypfile.py` | `.xyp` 저장과 열기. 새 필드는 없으면 기본값으로 읽어 옛 파일과 호환한다 |
| `xyplane/formula.py` | 열 수식 F(x). `log`는 자연로그 |
| `xyplane/calc/` | 피팅, 회귀, 통계, 검정, 신호, 피크, 분석 계산. `doe.py`, `reliability.py`, `multivariate.py` |
| `xyplane/io/` | CSV, Excel 읽기와 쓰기, `.opju` 가져오기 |
| `xyplane/plot/` | 그래프 렌더러(`overlays`로 미리보기 곡선), 축 눈금, 데이터 찾기(`resolve`), 내보내기(`write_painted`) |
| `xyplane/plot/kinds/` | 그래프 종류 모듈과 등록소. `__init__.py` 독스트링에 인터페이스가 있다. 새 종류는 이 폴더에 파일만 더한다 |
| `xyplane/plot/layout.py` | 여러 축·패널 레이아웃(`settings["layout"]`), 패널 프레임 계산, 오프셋 |
| `xyplane/ui/mainwindow.py` | 메인 창, 트리(번호 배지, 삭제 undo), 탭 분할, 떨어진 창, 도구 막대, Properties/ANALYSIS 패널, undo(`active_undo_stack`) |
| `xyplane/ui/sheet.py` | 데이터 시트 탭, 출처 줄, 배율, 고른 셀 통계 |
| `xyplane/ui/graph.py`, `properties.py`, `picker.py` | 그래프 탭, Properties, 그래프 선택판 |
| `xyplane/ui/board.py`, `figure.py` | 보드 탭, Overview(자체 undo 스택), Save as board, 카드 크기, Figure 내보내기 |
| `xyplane/ui/statusbar.py` | 상태 줄 배율 [Fit][−]NN%[+]와 통계, 배율 명령 |
| `xyplane/ui/importer.py` | 가져오기 화면 |
| `xyplane/ui/analysis*.py` | Analyze, Statistics 메뉴, ANALYSIS 패널, 자동 재계산, 출처(`origin_info`, `show_source`) |
| `xyplane/ui/doe_ops.py`, `reliability_ops.py` | DOE, Reliability 메뉴 |
| `xyplane/ui/splash.py` | 시작 화면 |
| `xyplane/app.py` | 시작 순서. 각 화면 모듈의 `install(window)`를 부른다 |

새 화면 모듈은 `install(window)`를 두고 `app.py`의 목록에 넣는다. 목록 순서가 도구 막대 순서다. 명령은 `window.commands.register(Command(...))`로 등록하고 `window.add_to_menu`, `window.add_to_toolbar(id, kind)`로 붙인다. 등록한 명령은 떨어진 창에도 붙는다.

## 5. 끝난 것

- 1–8단계: 빈 창, 데이터 모델과 `.xyp`, 데이터 시트, 그래프 렌더러와 그래프 탭과 Properties, 분석, 탭 분할과 보드와 Figure, 가져오기, 실행 파일.
- 분석 자동 재계산: 시트 편집과 재계산이 undo 한 단계다(`window.data_edited` 훅).
- 웨이브 1–3: 아래 표의 "완료" 항목.
- 저장소: 비공개 GitHub `XYplane`.

## 6. 남은 것

상태: 대기, 진행, 완료.

| # | 작업 | 주요 파일 | 상태 |
|---|---|---|---|
| A1 | 분석 미리보기 곡선(빨강), 선택 곡선 3 pt, Output의 Show on graph | `plot/render.py`, `ui/graph.py`, `ui/analysis_panel.py` | 완료 |
| A2 | 원본 그래프 오른쪽에 결과 시트 열기, 새 결과 그래프 탭, 출처 줄, Show graph, "Source deleted" | `ui/mainwindow.py`, `ui/sheet.py`, `ui/analysis_core.py`, `ui/analysis.py` | 완료. 첫 Apply에서 그래프 탭 열기, 재적용 시 기존 그래프 갱신, Undo/Redo, .xyp 재열기, 독립 창과 Overview 검증 |
| B1 | 보드: Overview 토글, Save as board, 트리 번호 표시, 카드 크기 조절, Full screen, 그래프 도구 | `ui/board.py`, `ui/mainwindow.py`, `ui/graph.py` | 완료. 트리에서 열기, Fit page, 그래프에 주석을 넣고 Undo/Redo 및 .xyp 저장 검증 |
| B2 | 상태 줄: 화면 배율, 고른 셀 통계(개수, 평균, 표준편차) | `ui/statusbar.py`, `ui/sheet.py`, `ui/graph.py`, `ui/board.py` | 완료 |
| B3 | 탭 떼어 내기(별도 창) | `ui/mainwindow.py` `_DetachedWindow` | 독립 창 후속 수정 완료 |
| B4 | 트리에서 항목 삭제를 undo로 되돌리기, Delete 키, Book 삭제 시 그래프 목록 | `ui/mainwindow.py` `RemoveNodesCommand` | 완료 |
| C1 | DOE 메뉴: 계획, 다구치, 반응표면, 최적화 | `calc/doe.py`, `ui/doe_ops.py`, `ui/analysis.py`, `ui/analysis_panel.py` | 완료. L16 6–8인자 기준표와 저장된 배치 호환성 검증. 빈 프로젝트의 미리보기, 충돌 처리 및 Apply Undo/Redo 검증 |
| C2 | Reliability 메뉴: Weibull, 확률지, 가속 수명, 피로 S–N, 열화, 신뢰성 성장, 시스템 | `calc/reliability.py`, `ui/reliability_ops.py`, `ui/analysis.py`, `ui/analysis_ops.py` | 완료. 설계 순서대로 메뉴를 배치하고 독립 창·Overview에서 확인 |
| C3 | Statistics ▸ Multivariate: PCA, 계층 군집, K-means, LDA, PLS, 상관 행렬 | `calc/multivariate.py`, `ui/analysis_ops.py` | 완료 |
| C4 | Weibull 확률지, 등고선·반응표면, 파레토 2종, PCA 점수·적재·바이플롯·스크리, 덴드로그램, 산점도 행렬, 주효과·교호작용 | `plot/statistical.py`, `plot/render.py`, `ui/picker.py`, `ui/properties.py`, 분석 모듈 | 완료. Properties에서 현재 그래프 전환과 한 단계 Undo/Redo 검증 |
| D1 | 좁은 창과 배율(100/125/150%) 글자 잘림 테스트와 수정 | `ui/graph.py`, `ui/mainwindow.py`, `tests/test_window_scaling.py` | 페이지 막대·패널 축약과 24개 조합 검증 완료. 실제 Windows 모니터 간 전환 검증 대기 |
| F1 | 시트 머리 행 고정(스크롤해도 Long name, Unit, Comments, F(x)= 행이 위에 남음) | `ui/sheet.py` | 완료. 목업 검토에서 찾은 머리글 잘림 수정 |
| F2 | 시트 단위 선택, 값 환산, 단위가 다른 수식 열 | `ui/sheet.py`, `units.py` | 완료. 독립 창, Undo/Redo와 .xyp 검증 |
| E1 | Assistant 패널(Anthropic, Google, OpenAI 호환, 로컬), 세션 키, 승인 카드, 데이터 값 전송 선택 | `ui/assistant.py`, `assistant_provider.py`, `ui/mainwindow.py` | 패널을 목업에 맞춤. 실제 OpenAI 호환 클라우드와 로컬 모델을 검증했다. Anthropic·Google은 모의 테스트 완료, 직접 연결은 배포 전 대기 |
| E1 로컬 | 기능별 도구로 명령 분리, 두 축 범위 한 번에 지정 | `assistant_provider.py`, `tests/test_assistant.py` | 완료. Qwen3.5-2B 9/18, 9B 18/18. 독립 창과 Overview Undo/Redo, .xyp 재열기, 실제 삭제 승인 및 전체 766개 테스트 검증. 그램 실기기 시험 대기 |
| E1 기능 연결 | Assistant 기능 목록, 선택한 열의 산점도와 선형 피팅 | `docs/ASSISTANT.md`, `ui/assistant.py`, `assistant_provider.py`, `ui/sheet.py`, `tests/test_assistant.py` | 완료. 결합 요청 Undo/Redo, .xyp 재열기, 분리 창·Overview 피팅, 실제 로컬 모델 호출 검증. 전체 770개 테스트 통과 |
| E1 자연어 시험 목록 | 미연결 기능의 한국어 요청과 채점 기준 | `docs/ASSISTANT_TEST_CASES.md`, `docs/ASSISTANT.md` | 목록 70개 작성 완료. 열 이름 지정과 동명 열 확인부터 기능 연결 및 모델 시험 대기 |
| E1 공학 후처리 사례 | 공학 용어의 계산 정의와 한국어 요청별 합격 기준 | `docs/ASSISTANT_ENGINEERING_CASES.md`, `docs/ASSISTANT_TEST_CASES.md` | 사례 36개 작성 완료. 스무딩과 탄성계수 등 도구 연결 및 모델 시험 대기 |
| E1 자연어 기준 시험 | 일반 70개·공학 36개를 현재 로컬 Assistant에서 실행 | `docs/ASSISTANT_TEST_CASES.md`, `docs/ASSISTANT_ENGINEERING_CASES.md` | 완료. 연결이 없는 기능을 요청했을 때 관련 없는 편집이나 승인 카드가 나오는 사례 확인. 기능별 연결과 합격 판정 시험 대기 |
| E1 요청 검증 | 미연결 명령 중단, 도구 인자 확인, 동명 열 질문과 번호 답변 | `assistant_intent.py`, `ui/assistant.py`, `assistant_provider.py`, `tests/test_assistant.py` | 완료. 106개 재시험에서 편집·승인 카드 0건. 기존 기능 대조군 3건과 전체 782개 통과. 이름 지정 실행과 공학 도구 연결 대기 |
| E1 제품 탑재 | 로컬 모델과 실행 환경의 제품 포함, 모델 다운로드·시작, 기본 모델 선택 | `docs/ASSISTANT.md` | 보류. 현재 진행 상황은 개발 검증 기록으로 유지하고, 제품 탑재는 사용자 결정 후 진행한다. |
| E1 후속 | 외부 MCP 서버, 등록 명령과 승인 카드 공유, 요청 단위 Undo | `ui/assistant_mcp.py`, `ui/assistant.py`, `ui/mainwindow.py`, `tests/test_assistant.py` | 완료. Inspector에서 저장 승인·취소, 독립 창과 Overview의 Undo/Redo를 검증했다. Codex CLI 실제 모델에서 축 일괄 변경, 삭제 승인, 완료 상태 조회, Undo/Redo 및 .xyp 재열기를 확인했다. |
| 배포 | Anthropic·Google 직접 연결, 앱 버전과 릴리스 태그 | `assistant_provider.py`, `xyplane/__init__.py` | `v0.1.0` 릴리스 완료. 직접 연결은 다음 배포 전 확인 |
| 라이선스 | GPL-3.0 LICENSE, 서드파티 고지, README, About 고지, 빌드 포함 | `LICENSE`, `THIRD_PARTY_NOTICES.txt`, `tools/third_party_notices.py`, `packaging/build.ps1`, `ui/mainwindow.py` | 완료. 저장소 공개 전환은 사용자 요청 후 |
| Windows | 실제 DPI·창 동작, 자격 증명 관리자, exe 빌드·실행 시험 | `ui/mainwindow.py`, `ui/assistant.py`, `packaging/` | exe 빌드와 프로세스 유지 확인. 창 제목, 실제 DPI·창 동작, 자격 증명 관리자는 대기 |
| 1단계 | 공통 설정·통합 `Settings`·`Open Recent`·창 상태 기억 | `prefs.py`, `ui/settings_dialog.py`, `ui/mainwindow.py`, `ui/graph.py`, `ui/board.py`, `app.py`, `tests/test_settings_and_recent.py` | 완료. General/Autosave/Assistant 통합 설정, 최근 프로젝트 10개, 마지막 폴더, 창·패널 폭 저장/복원 구현 및 737개 테스트 통과 |
| 2단계 | 크래시 로그·자동 저장/비정상 종료 복구 | `crashlog.py`, `recovery.py`, `ui/mainwindow.py`, `app.py`, `tests/test_recovery_and_crashlog.py` | 완료. 전역 예외 로그·`Open Logs Folder`, 주기적 복구 백업 및 재실행 복구 안내 구현, 744개 테스트 통과 |
| 3단계 | 명령줄 `.xyp`/데이터 열기·GitHub 업데이트 확인 | `updater.py`, `app.py`, `ui/mainwindow.py`, `tests/test_startup_and_updater.py` | 완료. `sys.argv` 파일 실행(드래그 앤 드롭은 `importer.py`에 기존 탑재)과 비동기 최신 릴리스 비교 구현, 749개 테스트 통과 |
| 4단계 | 그래프 툴바 확장(`Zoom`/`Data reader`/`Mask points`)·개별 점 서식·범례 직접 편집 | `plot/render.py`, `ui/graph.py`, `ui/properties.py`, `tests/test_graph_tools_and_points.py` | 완료. 영역 확대·좌표 읽기·점 마스킹·개별 점 `Points` 서식·범례 더블클릭 편집 구현 및 754개 테스트 통과 |
| 위키 1묶음 | `All series` 2단계 서식·빈 기호/채움 무늬·페이지 축소도 드래그 | `plot/settings.py`, `plot/render.py`, `ui/graph.py`, `ui/properties.py`, `tests/test_wiki_batch_a.py` | 완료. 다중 계열 일괄/개별 상속 서식, Hollow 마커, 7종 채움 무늬, 미니맵 드래그 구현 및 761개 테스트 통과 |
| 브랜딩 | 2단 아이콘 체계(OS/파비콘용 우하단 XY 시안과 큰 심볼용 풀 로고 분리) | `tools/app_icon.py`, `branding/`, `docs/favicon.svg`, `ui/mainwindow.py`, `README.md`, `CLAUDE.md`, `DESIGN.md`, `tests/test_license.py` | 완료. `3.70x` 비행기 + 우하단 `XY`(바로가기 화살표 회피) `xyplane-light.ico`(7프레임)·웹 파비콘 교체, About 창/README 풀 심볼 유지, 전체 798개 테스트 통과 |
| 5단계 | Windows 설치 파일(`Setup.exe`)·GitHub Actions CI/Release·문서·웹페이지 | `packaging/xyplane.iss`, `packaging/build.ps1`, `.github/workflows/`, `README.md`, `docs/index.html`, `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`, `.github/ISSUE_TEMPLATE/`, `tests/test_packaging_config.py` | 완료. Inno Setup 스크립트·해시 생성·CI/릴리스 워크플로우(`ci.yml` 통과)·커뮤니티 문서 반영 및 설정 테스트 검증 완료 |
| 위키 2묶음 | `Free` 모드 8 px 격자 스냅·`ColorButton` 벌집 색 패널 | `ui/board.py`, `ui/properties.py`, `tests/test_board.py`, `tests/test_wiki_batch_b.py` | 완료. `Alt` 스냅 해제·50색 프리셋/벌집 스와치 패널 구현 및 관련 묶음 136개 테스트 통과 |
| Book·Graph·트리 UX 개선 | 채우기 핸들·Excel 키 탐색·열 드래그 재정렬·헤더 우클릭 삭제·`X1/Y1` 세트 라벨·트리 클릭 탭 전환·자동 스케일 여백 | `ui/sheet.py`, `ui/mainwindow.py`, `plot/scale.py`, `plot/render.py`, `tests/test_sheet_excel_and_ux.py` | 완료. 구현 및 관련 10개 테스트 묶음 238개 통과(기존 미커밋 Assistant 파일 7개는 건드리지 않음) |
| 분석·그래프 패닝 깜빡임 및 커서 복귀 수정 | 도화지 밖/우클릭 포인터 복귀·패닝/확대 중 분석 폼 재구성 생략·`setParent(None)` 전 `hide()` | `ui/graph.py`, `ui/analysis_panel.py`, `ui/analysis.py`, `ui/mainwindow.py`, `tests/test_analysis_ui.py`, `tests/test_graph_tools_and_points.py` | 완료. 도화지 밖/우클릭 포인터 복귀, 패닝/확대 시 분석 재구성 0회·깜빡임 제거, 관련 4개 테스트 묶음 237개 통과 |
| DOE·Reliability 인터랙티브 가이드 | 실제 화면 8장 생성·앱 `Help ▸ DOE & Reliability Guides…` 대화상자·`docs/index.html` 단계별 안내·번들 포함 | `tools/generate_guides.py`, `docs/img/guides/`, `ui/guides.py`, `ui/mainwindow.py`, `packaging/xyplane.spec`, `docs/index.html`, `tests/test_guides.py` | 완료. 자동 재생·단계 클릭 전환 구현 및 관련 3개 테스트 묶음 83개 통과 |
| Note 편집기 | `NoteEditor`·`Properties` 패널·글꼴/크기/줄바꿈·타임스탬프·Undo/Redo·`.xyp` 왕복 | `ui/note.py`, `app.py`, `tests/test_note.py` | 완료. `build_window` 등록 및 전체 offscreen 테스트 805개 통과 |

각 작업의 상세 요구는 `DESIGN.md`의 해당 절에 있다.

## 7. 남은 결정

- 개발용 Python을 Store판에서 일반 설치판으로 바꿀지(`DESIGN.md` 남은 결정 2).
- 그래프 기본 서식: 기호 모양 순서, 선 그래프 첫 색(위키 o1).
- 로컬 모델의 제품 탑재(6절 E1 제품 탑재).

## 8. 알려진 작은 문제

- 작업표시줄·시작메뉴·바탕화면용 앱 아이콘은 `tools/app_icon.py`로 생성한 최종안(원본 4분할 종이비행기 `3.70x` 기수 `912, 128` + 우하단 `536, 623` 각진 `XY` + 배경색 윤곽선; `16`–`32px` 바깥쪽 `24px`, `48px` 이상 바깥쪽 `16px`)을 `branding/windows/xyplane-light.ico`(`16`–`256px` 7프레임)에 적용했다. 다음 exe 빌드 뒤 실제 Windows 작업표시줄·시작메뉴·바탕화면 바로가기에서의 표시를 확인한다.
- L16 9–15인자 등의 Taguchi 기본 배치는 기존 순서를 사용한다. 이번 기준표 반영 범위는 L16 6–8인자다.
- Overview에서 여러 그래프를 고르면 마지막으로 고른 그래프가 Properties 대상이다.
- 삭제를 undo하면 편집기를 새로 만든다. 시트 선택 같은 편집기 안 상태는 사라진다. 비어서 닫힌 분할 영역은 다시 만들지 않는다.
- 보드 배율 범위는 10–800%다(시트와 그래프는 25–400%).
- `.opju`의 사용자 함수와 수식은 가져오지 않는다. 가져오게 되면 `log(`를 `log10(`으로 바꿔야 한다(원래 프로그램은 상용로그).
- 실제 마우스로 탭 끌기, 끌기 중 Esc 취소, 실제 화면의 DPI 배율은 사람이 직접 확인하지 않았다.
- 앱 안 버전 값은 `xyplane/__init__.py`의 `__version__`(0.1.1)이다. 다음 릴리스 태그(`v0.1.1`)와 맞출 때 같이 확인한다.
