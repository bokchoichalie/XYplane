# XYplane 인수인계 문서

이 문서는 다른 코딩 도구(예: Antigravity)가 작업을 이어받을 때 읽는다. 작업이 한 단계 끝날 때마다 갱신한다.

## 0. 지금 상태 (여기서 이어서 한다)

- 마지막 커밋: 웨이브 3 (B2 상태 줄, B3 탭 떼어 내기, B4 트리 삭제 undo, 검토 수정). 저장소 `main` 브랜치에 push했다.
- 테스트 646개가 모두 통과한다(약 2분).
- 끝난 웨이브: 1, 1b, 2, 3. 남은 웨이브: 4(F1, D1), 5(E1). 그 밖에 C4와 아래 "이어서 할 일"이 남았다.
- 시험용 빌드는 Releases `v0.1.1`(웨이브 1 이전 상태)뿐이다. 웨이브 1–3이 든 새 빌드는 아직 만들지 않았다.

### 이어서 할 일 (순서대로)

1. **떨어진 창이 메인 창 위에 늘 뜨는 문제** (B3 후속, 작음)
   - 원인: `ui/mainwindow.py` `_DetachedWindow.__init__`이 `super().__init__(main, Qt.Window)`로 메인 창을 부모로 둔다. Windows에서 소유 창이 되어 늘 위에 뜨고, 메인 창을 최소화하면 같이 숨는다.
   - 고칠 방법:
     1. 부모 없이 만들고 메인 창의 `_detached` 목록으로 추적한다.
     2. MainWindow에 `all_editors(kind=None)`를 둔다. 메인 탭 영역과 떨어진 창의 편집기를 모두 돌려준다.
     3. `window.findChildren(SheetEditor)`로 편집기를 찾는 곳을 `all_editors`로 바꾼다. 알려진 곳: `ui/sheet.py` `refresh_book_editors`(225줄 부근), `ui/analysis_core.py`(458줄 부근). 다른 곳은 `findChildren(`로 찾는다.
     4. 메인 창을 닫으면 떨어진 창도 닫히는지 확인한다.
   - 테스트: 떨어진 창의 `parent()`가 None, 떨어진 시트가 `refresh_book_editors`로 갱신됨, 메인 창 닫기.
2. **웨이브 4**: F1 시트 머리 행 고정, D1 좁은 창과 DPI 배율 테스트.
3. **웨이브 5**: E1 Assistant 패널.
4. **C4**: 새 그래프 종류.
5. **마무리**: `xyplane/__init__.py`의 `__version__`을 올리고, 빌드하고, 실행 시험을 하고, GitHub Release를 만든다(릴리스는 사용자가 요청할 때만).

각 웨이브는 구현 → 전체 테스트 → 검토 → 수정 → 커밋 → push 순서로 했다.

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
- 실행 파일 빌드: `powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1 -Clean`. 결과는 `dist\XYplane\XYplane.exe`와 `dist\XYplane-<버전>-win64.zip`(약 86 MB). 실행 시험: exe를 띄우고 10초 뒤 프로세스가 살아 있고 창 제목이 "Untitled - XYplane"인지 본다.

## 4. 코드 구조

| 경로 | 내용 |
|---|---|
| `xyplane/model.py` | Project, Folder, Book, Sheet(`origin`), Column, Graph, Board, Note |
| `xyplane/xypfile.py` | `.xyp` 저장과 열기. 새 필드는 없으면 기본값으로 읽어 옛 파일과 호환한다 |
| `xyplane/formula.py` | 열 수식 F(x). `log`는 자연로그 |
| `xyplane/calc/` | 피팅, 회귀, 통계, 검정, 신호, 피크, 분석 계산. `doe.py`, `reliability.py`, `multivariate.py` |
| `xyplane/io/` | CSV, Excel 읽기와 쓰기, `.opju` 가져오기 |
| `xyplane/plot/` | 그래프 렌더러(`overlays`로 미리보기 곡선), 축 눈금, 데이터 찾기(`resolve`), 내보내기(`write_painted`) |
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
| A2 | 결과 시트 맨 위 출처 줄, Show graph, "Source deleted" | `ui/sheet.py`, `ui/analysis_core.py` | 완료(결과 탭을 원본 오른쪽에 여는 것은 못 함: 탭 위치 API 없음) |
| B1 | 보드: Overview 토글, Save as board, 트리 번호 표시, 카드 크기 조절 | `ui/board.py`, `ui/mainwindow.py` | 완료(트리의 Overview 항목 없음. Overview에서 포인터·글자 같은 도구 단추와 Fit page는 꺼짐) |
| B2 | 상태 줄: 화면 배율, 고른 셀 통계(개수, 평균, 표준편차) | `ui/statusbar.py`, `ui/sheet.py`, `ui/graph.py`, `ui/board.py` | 완료 |
| B3 | 탭 떼어 내기(별도 창) | `ui/mainwindow.py` `_DetachedWindow` | 완료. 후속: 늘 위에 뜨는 문제(0절 1번) |
| B4 | 트리에서 항목 삭제를 undo로 되돌리기, Delete 키, Book 삭제 시 그래프 목록 | `ui/mainwindow.py` `RemoveNodesCommand` | 완료 |
| C1 | DOE 메뉴: 계획, 다구치, 반응표면, 최적화 | `calc/doe.py`, `ui/doe_ops.py` | 완료 |
| C2 | Reliability 메뉴: Weibull, 확률지, 가속 수명, 피로 S–N, 열화, 신뢰성 성장, 시스템 | `calc/reliability.py`, `ui/reliability_ops.py` | 완료 |
| C3 | Statistics ▸ Multivariate: PCA, 계층 군집, K-means, LDA, PLS, 상관 행렬 | `calc/multivariate.py`, `ui/analysis_ops.py` | 완료 |
| C4 | 새 그래프 종류: Weibull 확률지 축, 등고선·반응표면, 파레토, 바이플롯, 덴드로그램, 산점도 행렬(DESIGN 238). 지금은 결과 시트에 좌표 열만 쓴다 | `plot/render.py`, `ui/picker.py` | 대기 |
| D1 | 좁은 창과 배율(100/125/150%) 글자 잘림 테스트와 수정 | `tests/` | 대기 |
| F1 | 시트 머리 행 고정(스크롤해도 Long name, Unit, Comments, F(x)= 행이 위에 남음) | `ui/sheet.py` | 대기 |
| E1 | Assistant 패널(제공자 Anthropic, Google, OpenAI 호환, 로컬. 키는 Windows 자격 증명 관리자. 승인 카드. "Send data values"를 켤 때만 데이터 값 전송. DESIGN 결정 d33) | 새 `ui/assistant.py`, `ui/mainwindow.py` | 대기 |

각 작업의 상세 요구는 `DESIGN.md`의 해당 절에 있다.

## 7. 남은 결정

- 개발용 Python을 Store판에서 일반 설치판으로 바꿀지(`DESIGN.md` 남은 결정 2).

## 8. 알려진 작은 문제

- Taguchi L8, L16, L27에서 다섯째 이후 인자의 열 순서는 선형 그래프 관례로 정했고 표 출처로 확인하지 않았다(`calc/doe.py` `_TAGUCHI_ORDER`).
- 프로젝트에 Book이 하나도 없으면 메뉴에서 DOE ▸ Create Design 미리보기를 만들 수 없다("Open a sheet or a graph first.").
- 계획표를 다시 Apply할 때 사용자 열 이름이 새 인자 이름과 같으면 충돌한다.
- Reliability 메뉴에서 하위 메뉴 없는 항목이 하위 메뉴 뒤에 나온다.
- 분석이 만든 그래프는 트리에만 더하고 탭을 열지 않는다.
- Overview 도구 막대에서 그래프 단추가 보드 단추보다 앞에 온다(DESIGN 117과 반대). 순서는 `app.py`의 install 순서가 정한다.
- Overview에서 여러 그래프를 고르면 마지막으로 고른 그래프가 Properties 대상이다.
- 떨어진 창에는 ANALYSIS 패널과 상태 줄이 없다. 메인 창의 것을 쓴다.
- 삭제를 undo하면 편집기를 새로 만든다. 시트 선택 같은 편집기 안 상태는 사라진다. 비어서 닫힌 분할 영역은 다시 만들지 않는다.
- 보드 배율 범위는 10–800%다(시트와 그래프는 25–400%).
- `.opju`의 사용자 함수와 수식은 가져오지 않는다. 가져오게 되면 `log(`를 `log10(`으로 바꿔야 한다(원래 프로그램은 상용로그).
- 실제 마우스로 탭 끌기, 끌기 중 Esc 취소, 실제 화면의 DPI 배율은 사람이 직접 확인하지 않았다.
- 앱 안 버전 값은 `xyplane/__init__.py`의 `__version__`(0.1.0)이다. 릴리스 태그와 맞출 때 같이 고친다.
