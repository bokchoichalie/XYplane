# XYplane 인수인계 문서

이 문서는 다른 코딩 도구(예: Antigravity)가 작업을 이어받을 때 읽는다. 작업이 한 단계 끝날 때마다 갱신한다.

## 1. 먼저 읽을 것

1. `CLAUDE.md`: 프로젝트 규칙.
2. `DESIGN.md`: 확정된 설계와 남은 결정. 작업 전에 해당 절을 읽는다. 결정이 바뀌면 이 파일을 고친다.
3. `xyplane/ui/__init__.py`: 화면 모듈 사이의 공개 API 설명.
4. `xyplane/plot/settings.py`: 그래프 settings 형식.

## 2. 지켜야 할 규칙

- UI 글자는 영어로 쓴다. 테마는 light 하나만 둔다.
- 다른 제품의 이름, 아이콘, 화면 배치를 쓰지 않는다. 식별자와 문자열에 상용 프로그램 이름을 쓰지 않는다. 예외는 `.opju` 확장자다.
- 주석은 코드가 왜 그런지 설명할 때만 쓴다. 날짜와 측정 기록은 쓰지 않는다.
- 계산 결과가 바뀌는 수정에는 테스트를 같이 쓴다.
- 커밋과 릴리스는 사용자가 요청할 때만 한다.
- 이전 프로그램 소스 폴더는 읽기 전용이다. 고치지 않는다.
- Windows PowerShell로 파일 내용을 바꾸지 않는다. 비ASCII 글자가 깨진다. 편집기 기능으로 고친다.

## 3. 환경

- Windows, Python 3.13, PySide6 6.12. 가상환경은 `.venv`.
- 처음 설정:
  ```powershell
  py -3.13 -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
  ```
- 실행: `run.bat` 또는 `.venv\Scripts\python.exe -m xyplane`.
- 테스트: `.venv\Scripts\python.exe -m pytest -q`. 화면 없는 환경에서는 `QT_QPA_PLATFORM=offscreen`을 쓴다.
- 실행 파일 빌드: `powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Clean`. 결과는 `dist\XYplane\XYplane.exe`와 `dist\XYplane-<버전>-win64.zip`.

## 4. 코드 구조

| 경로 | 내용 |
|---|---|
| `xyplane/model.py` | Project, Folder, Book, Sheet, Column, Graph, Board, Note |
| `xyplane/xypfile.py` | `.xyp` 저장과 열기 |
| `xyplane/formula.py` | 열 수식 F(x) |
| `xyplane/calc/` | 피팅, 회귀, 통계, 검정, 신호, 피크, 분석 계산 |
| `xyplane/io/` | CSV, Excel 읽기와 쓰기, `.opju` 가져오기 |
| `xyplane/plot/` | 그래프 렌더러, 축 눈금, 데이터 찾기(`resolve`), 내보내기(`write_painted`) |
| `xyplane/ui/mainwindow.py` | 메인 창, 트리, 탭 분할, 도구 막대, Properties/ANALYSIS 패널, undo |
| `xyplane/ui/sheet.py` | 데이터 시트 탭 |
| `xyplane/ui/graph.py`, `properties.py`, `picker.py` | 그래프 탭, Properties, 그래프 선택판 |
| `xyplane/ui/board.py`, `figure.py` | 보드 탭, Figure 내보내기 |
| `xyplane/ui/importer.py` | 가져오기 화면 |
| `xyplane/ui/analysis*.py` | Analyze, Statistics 메뉴와 ANALYSIS 패널, 자동 재계산 |
| `xyplane/ui/splash.py` | 시작 화면 |
| `xyplane/app.py` | 시작 순서. 각 화면 모듈의 `install(window)`를 부른다 |

새 화면 모듈은 `install(window)`를 두고 `app.py`의 목록에 넣는다. 명령은 `window.commands.register(Command(...))`로 등록하고 `window.add_to_menu`, `window.add_to_toolbar(id, kind)`로 붙인다.

## 5. 끝난 것

- 1–8단계: 빈 창, 데이터 모델과 `.xyp`, 데이터 시트, 그래프 렌더러와 그래프 탭과 Properties, 분석, 탭 분할과 보드와 Figure, 가져오기, 실행 파일.
- 분석 자동 재계산: 시트 편집과 재계산이 undo 한 단계다(`window.data_edited` 훅).
- 테스트 424개 통과.
- 저장소: 비공개 GitHub `XYplane`. 시험용 빌드는 Releases의 `v0.1.1`.

## 6. 남은 것

진행 상태는 아래 표에 적는다. 상태: 대기, 진행, 완료.

| # | 작업 | 주요 파일 | 상태 |
|---|---|---|---|
| A1 | 분석 미리보기 곡선(빨강), 선택 곡선 3 pt, Output의 Show on graph | `plot/render.py`, `ui/graph.py`, `ui/analysis_panel.py` | 완료 |
| A2 | 결과 시트 맨 위 출처 줄, Show graph, "Source deleted" | `ui/sheet.py`, `ui/analysis_core.py` | 완료(결과 탭을 원본 오른쪽에 여는 것은 못 함: 탭 위치 API 없음) |
| B1 | 보드: Overview 토글, Save as board, 트리 번호 표시, 카드 크기 조절 | `ui/board.py`, `ui/mainwindow.py` | 완료(트리의 Overview 항목, Overview에서 그래프 도구 단추는 아직) |
| B2 | 상태 줄: 화면 배율 [Fit] [−] NN% [+], 고른 열 통계(개수, 평균, 표준편차) | `ui/mainwindow.py`, `ui/sheet.py`, `ui/graph.py`, `ui/board.py` | 대기 |
| B3 | 탭 떼어 내기(별도 창) | `ui/mainwindow.py` | 대기 |
| B4 | 트리에서 항목 삭제를 undo로 되돌리기(지금은 삭제가 undo 스택에 없다) | `ui/mainwindow.py` | 대기 |
| C1 | DOE 메뉴: 계획, 다구치, 반응표면, 최적화 | `calc/doe.py`, `ui/doe_ops.py` | 완료 |
| C2 | Reliability 메뉴: Weibull, 확률지, 가속 수명, 피로 S–N, 열화, 신뢰성 성장, 시스템 | `calc/reliability.py`, `ui/reliability_ops.py` | 완료 |
| C3 | Statistics ▸ Multivariate: PCA, 계층 군집, K-means, LDA, PLS, 상관 행렬 | `calc/multivariate.py`, `ui/analysis_ops.py` | 완료 |
| C4 | 새 그래프 종류: Weibull 확률지 축, 등고선·반응표면, 파레토, 바이플롯, 덴드로그램, 산점도 행렬(DESIGN 238). 지금은 결과 시트에 좌표 열만 쓴다 | `plot/render.py`, `ui/picker.py` | 대기 |
| D1 | 좁은 창과 배율(100/125/150%) 글자 잘림 테스트와 수정 | `tests/` | 대기 |
| F1 | 시트 머리 행 고정(스크롤해도 Long name, Unit, Comments, F(x)= 행이 위에 남음) | `ui/sheet.py` | 대기 |
| E1 | Assistant 패널(제공자 연결, 승인 카드, 키는 Windows 자격 증명 관리자) | 새 `ui/assistant.py`, `ui/mainwindow.py` | 대기 |

진행 순서(사용자 승인): 웨이브 1 A1, C1·C2 계산, C3 → 웨이브 1b DOE·Reliability 메뉴 연결 → 웨이브 2 A2, B1 → 웨이브 3 B2, B3 → 웨이브 4 F1, D1 → 웨이브 5 E1. 웨이브마다 검토, 수정, 커밋, push한다.

각 작업의 상세 요구는 `DESIGN.md`의 해당 절에 있다.

## 7. 남은 결정

- 개발용 Python을 Store판에서 일반 설치판으로 바꿀지(`DESIGN.md` 남은 결정 2).

## 8. 알려진 작은 문제

- Taguchi L8, L16, L27에서 다섯째 이후 인자의 열 순서는 선형 그래프 관례로 정했고 표 출처로 확인하지 않았다(`calc/doe.py` `_TAGUCHI_ORDER`).
- 계획표 생성 분석을 다시 Apply하면 계획표 Book을 하나 더 만든다.
- Reliability 메뉴에서 하위 메뉴 없는 항목이 하위 메뉴 뒤에 나온다.
- 분석이 만든 그래프는 트리에만 더하고 탭을 열지 않는다.

- `.opju`의 사용자 함수와 수식은 가져오지 않는다. 가져오게 되면 `log(`를 `log10(`으로 바꿔야 한다(원래 프로그램은 상용로그).
- 실제 마우스로 탭 끌기, 실제 화면의 DPI 배율은 사람이 직접 확인하지 않았다.
- 앱 안 버전 값은 `xyplane/__init__.py`의 `__version__`(0.1.0)이다. 릴리스 태그와 맞출 때 같이 고친다.
