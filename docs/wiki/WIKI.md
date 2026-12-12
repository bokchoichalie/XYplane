# XYplane 개발 위키 (내보낸 사본)

원본은 claude.ai artifact 위키의 데이터베이스다(steps, tasks, decisions, links, log). 이 파일은 그 내용을 옮긴 읽기용 사본이다. 2026-12-11 UI 재구성까지 반영했다. 자세한 작업 내역은 `docs/HANDOFF.md`를 본다.

## 단계

| n | 단계 | 상태 |
|---|---|---|
| 1 | 빈 Qt 창 | done |
| 2 | 데이터 모델과 .xyp | done |
| 3 | 데이터 시트 탭 | done |
| 4 | 그래프 렌더러, Inspector | done |
| 5 | 분석 | done |
| 6 | 분할, 보드, Figure | done |
| 7 | 가져오기 | done |
| 8 | 배포 파일 | done |
| 9 | 목업 구조로 UI 재구성 | active |

## 할 일

| 단계 | 할 일 | 상태 | 메모 |
|---|---|---|---|
| 3 | 모델 보강: Comments, F(x), Z 역할 | done | `.xyp`에 저장한다. 이전 파일도 열린다. |
| 3 | F(x) 수식 계산 | done | `xyplane/formula.py`. ast 해석, 허용 함수만 실행, 의존 순서 계산, 순환 참조 검출. |
| 3 | F(x)= 행 입력과 오류 표시 | done | F(x)= 행과 Column 패널의 Formula. 셀을 고치면 `recalculate`를 부른다. |
| 3 | 24 px 아이콘 96개 | done | `icons/ui24/`, `tools/ui_icons.py` |
| 3 | 이전 아이콘 `icons/svg/` 336개 지우기 | done | `icons/svg/`는 없다. |
| 3 | 데이터 시트 탭 화면 | done | 트리, Book 탭과 시트 탭, 머리 행, 셀 편집, 열 추가와 삭제 |
| 3 | 스플래시 창 구현 | done | QPainter frameless 창, 로딩 단계, 오류 표시 |
| 3 | 상태 줄 통계 | done | 고른 열의 Count, Mean, SD. 오른쪽에 줌 묶음(Fit, −, NN%, +). |
| 4 | 그래프 기본 서식 | done | 예시 그림 2개(점, 선) 기준 |
| 4 | 그래프 탭과 Inspector 목업 | done | `docs/mockups/GraphTab.dc.html` |
| 4 | 48 px 그래프 아이콘 44개 | done | `icons/plot48/`, `tools/plot_icons.py` |
| 4 | 그래프 선택판 | done | 5개 분류와 Recent, 미리보기, 못 쓰는 이유 표시 |
| 4 | 좁은 창과 배율 잘림 테스트 | done | D1 검증. `tests/test_window_scaling.py`. 창 폭 1100 이하에서 양쪽 패널을 아이콘 줄로 접는다. |
| 5 | 이전 계산 모듈 옮기기 | done | matrix는 빼고 옮겼다. 이전 코드와 200개 사례 비교 일치. |
| 5 | 입력 변경 시 자동 다시 계산 | done | `window.data_edited` 훅으로 입력이 바뀌면 다시 계산한다. |
| 5 | 분석 미리보기 곡선, 결과 시트 출처 줄과 Show graph | done | 미리보기 곡선, 결과 시트 출처 줄과 Show graph. |
| 6 | 보드 남은 기능 | done | Overview 토글, Save as board, 트리 번호, 카드 크기 조절, Free 격자 스냅. |
| 9 | 목업 부품 kit.py와 화면 재구성 | done | 메인 창, Book, 그래프 탭과 Properties, ANALYSIS, Overview, 선택판, Assistant. 커밋 6cbcfab. |
| 9 | 계열 Error bars, Columns, 색 선택기, All series 목록 | done | 기호·선 목록, 점 패널 포함. 옛 값은 가까운 새 값으로 읽는다. |
| 9 | Assistant 키를 자격 증명 관리자에 저장 | done | `xyplane/credentials.py`. Remember key, Forget key. 실제 Windows에서의 동작 확인은 남았다. |
| 9 | 계열 목업 남은 섹션 | done | Drop lines(To X/Y 축·선 굵기·스타일), Columns 방향·쌓기, Border 색·굵기·스타일, Add error columns to every series(계열마다 빈 YErr 열을 Y 열 바로 오른쪽에). |
| 9 | 선택판 머리줄 열 칩과 Options 영역 | done | 열 칩(빼기·넣기, X와 마지막 Y는 고정, 꺼진 YErr/Z는 +), 칩 줄 가로 스크롤, Options 영역과 열 매핑 격자. |
| 9 | Settings 창 Assistant 탭의 키 저장 | done | Remember key(기본 켬)·Forget key를 Settings ▸ Assistant 탭에도 둔다. 로컬 공급자에서는 숨긴다. |
| 9 | 좁은 창에서 페이지 막대 잘림 | done | 세 단계로 접는다: 약 695 px 아래 형식 드롭다운, 약 570 px 아래 Page… 팝오버. 잘림 없음. |
| 9 | 새 그래프 종류 임시 정의 확인 | done | 사용자가 정함(d44). 3D는 Rotate 3D 도구를 더한다. |
| 9 | Rotate 3D 도구 | done | 그래프 도구 막대 Rotate 3D. 끌면 turn/tilt, 더블클릭 리셋, Properties View 줄. 기본 그림은 예전과 같다. |
| 9 | 3D 축 한 꼭짓점과 바닥 격자 | done | X, Y, Z 축이 가장 왼쪽 바닥 꼭짓점에서 만난다. 뒤쪽 축 라벨은 앞 모서리에. 바닥 격자 기본 켬(Properties Floor grid). |
| 9 | 탄성계수 분석 | done | Analyze ▸ Materials ▸ Elastic Modulus. Fit, Chord, Tangent. 열 단위 읽기, 하중–변위 변환. 기본 구간 없음(d47). |
| 9 | 그래프에서 분석 구간 끌기 | done | Op.marks 세로선, Pointer로 끌기, 빈 구간은 가로질러 끌기(d49). |
| 9 | 항복 강도, 인장 강도, 인성 | done | Analyze ▸ Materials(d50). |
| 9 | 재료 분석 Assistant 연결 | done | 네 명령, 구간이 없으면 폼을 연다(d51). |
| 9 | Windows 수동 확인 | todo | 125%·150% DPI, 모니터 이동, 탭 드래그와 Esc, 자격 증명 관리자 실제 저장, exe 빌드·실행. |

## 결정

| 번호 | 영역 | 내용 |
|---|---|---|
| d01 | 기본 | Windows 데스크톱, Python + PySide6. UI 글자는 영어, 테마는 light 하나. |
| d02 | 기본 | 프로젝트 파일은 `.xyp`. 가져오기는 CSV, Excel, `.opju`. |
| d03 | 화면 | 한 창 구성: 왼쪽 트리, 가운데 탭, 오른쪽 Properties 패널. 모달 대화상자는 최소로. |
| d04 | 화면 | 여러 그래프: 탭 분할(최대 2×2), 보드 탭, 탭 떼어 내기, Figure(mm 단위, 90/180 mm). |
| d05 | 데이터 | 열: 이름, 긴 이름, 단위, 역할(X, Y, Z, YErr, Label), Comments, 식, 값. |
| d06 | 데이터 | 단위 변환: 같은 종류는 Convert values 또는 Label only. 다른 종류는 F(x)=로 새 열. |
| d07 | 수식 | 열 이름 직접 참조, 긴 이름은 `{Stress}`. `where`, 행 번호 `i`, 집계 mean/std/median/sum/min/max. |
| d08 | 수식 | 짧은 열은 NaN으로 채운다. log(0)은 -inf, 0/0은 NaN. 계산을 멈추지 않는다. |
| d09 | 그래프 선택판 | B안: Recent와 5개 분류. 2D 10종. 변형은 Properties 옵션과 검색 별칭으로. |
| d10 | 아이콘 | A안(선만). 1.25 px 고정, 역할 색 4가지, 글자 대신 도형, 눈금은 안쪽. |
| d11 | 아이콘 | 두 벌: 24 px 95개(`icons/ui24/`, 도구 막대 32 px 단추, 메뉴, 트리), 48 px 44개(`icons/plot48/`, 선택판 타일). |
| d12 | 아이콘 | 24 px 목록은 XYplane 명령에서 뽑는다. 이전 프로그램의 336개 목록은 쓰지 않는다. |
| d13 | 그래프 기본 서식 | 페이지 272 × 208 mm, 단위 pt, 축 틀 1.5 pt, 눈금 안쪽 8/4 pt, 숫자 18 pt, 제목 22 pt(Arial), 기호 9 pt, 데이터 선 0.5 pt. 300 dpi면 3216 × 2462 px. |
| d14 | 그래프 기본 서식 | 계열 색 순서 12개: #515151, #F14040, #1A6FDF, #37AD6B, #B177DE, #CC9900, #00CBCC, #7D4E4E, #8E8E00, #FB6501, #6699CC, #6FB802. |
| d15 | 그래프 기본 서식 | 데이터(선, 기호, 오차 막대)는 축 상자 안쪽만 그린다. 경계에 걸친 기호는 상자 선에서 잘린다. 범례와 글자는 자르지 않는다. |
| d16 | 화면 | 계열을 고르면 그 계열의 선과 기호만 강조한다. 축, 범례, 축 상자, 페이지만 점선 상자와 손잡이로 표시한다. |
| d17 | 화면 | Properties 패널은 섹션으로 나눈다. 이전 설정 대화상자 기능을 모두 여기로 옮긴다. 고급 대화상자는 없다. 여러 개 선택 시 공통 값 편집. 서식 옮기기는 Copy Format, Paste Format. |
| d18 | 화면 | Properties: Selection 밑에 섹션 단추(고정 영역). 누른 섹션 하나만 보인다. 마지막 섹션은 객체 종류마다 기억. 축은 면마다 따로 고른다: X axis, Y axis, Top axis, Right axis. Top/Right는 X/Y 범위를 따르고 숫자는 숨김. |
| d19 | 화면 | 페이지는 Selection 대상이 아니다. 그래프 탭 줄 밑 페이지 막대에서 크기와 내보내기를 정한다. 그래프 바깥을 누르면 선택 표시만 사라지고 Properties는 그대로. |
| d20 | 화면 | Plot frame: 비율은 폭 칸과 높이 칸에 따로 입력(Set, Enter). 비율 상자 왼쪽 위에 현재 비율, 변의 화살표 2 mm. 페이지 축소도에서 끌기, 1 mm 이동, 정렬(숫자와 제목 포함, 여백 안). 페이지 막대에 Copy(즉시 클립보드). 그래프 위 커서 색 없음. 단추 글자 여백 10 px 고정. |
| d21 | 화면 | 페이지 크기 = 그래프(숫자, 제목 포함) + 네 면 여백. 비율, 폭, 높이를 바꾸면 여백은 그대로 두고 페이지가 늘거나 준다. 기본 여백 좌우 30.57, 상하 17.78 mm. 끌기와 1 mm 이동은 양쪽 여백을 주고받는다. 정렬은 남는 간격을 나눈다. Reset size, Reset position(가운데), Reset margins. |
| d22 | 화면 | 계열 Properties의 Plot type: 선택판과 같은 5개 분류, 44종 타일. 쓸 수 있는지는 Book 열로 정하고, 못 쓰는 타일은 흐리게 두고 이유를 적는다. 2D 밖으로 바꾸면 레이어 축이 바뀐다. 오차 막대: 그릴 때 YErr 열을 고르면 처음부터 그린다. |
| d23 | 분석 | Analyze: 이전 프로그램 분석 기능을 Matrix만 빼고 모두 옮기고 Envelope를 더한다. 메뉴 배치와 분류 이름은 XYplane 기준(Recent, Fitting, Statistics, Signal, Calculus, Peaks, Curves, Data Reduction). 계산 동작은 이전 프로그램과 같게. |
| d24 | 그래프 선택판 | Plot 메뉴: Plot…(선택판), 선택판 분류와 같은 하위 메뉴, Add Data to Graph…, Bar(가로 막대), Board 하위 메뉴(배치 방식, 확대·축소, 메모, 보드 복제, Save as board, Paste graph format). 하위 메뉴에서 고르면 바로 그린다. 못 그리는 종류는 흐리게. |
| d25 | 분석 | 분석 설정은 대화상자 없이 Properties(Input, Method, Parameters, Output). 메뉴에서 고르면 기본값으로 바로 계산, 미리보기, Apply로 확정, 다시 골라 고침. 큰 결과와 설정이 많은 분석(Nonlinear Fit, Global Fit, Multi-peak Fit)은 별도 탭. |
| d26 | 화면 | 프로젝트 트리: 묶음은 폴더. 그래프는 Book 밑에 두지 않는다. Book과 그래프 관계는 고를 때 강조로, 출처 이름 누르면 Book 탭, 지울 때 쓰는 그래프 목록. 분석 결과는 원본 그래프 밑, 번호는 그래프마다. |
| d27 | 분석 | 결과 탭: 이름 "그래프 · Fit 1", 원본 그래프 탭 오른쪽에 열기, 맨 위 출처 줄과 Show graph. 탭을 닫아도 결과는 트리에 남는다. 원본 그래프를 지우면 결과는 남고 "Source deleted". |
| d28 | 메뉴 | (d30으로 바뀜) 메뉴 9개. Statistics는 Analyze에서 꺼낸다. DOE와 Reliability는 새로 만든다. Settings는 File 맨 아래. |
| d29 | 메뉴 | Statistics ▸ Multivariate: PCA, 계층 군집, K-means, LDA, PLS 회귀, 상관 행렬과 산점도 행렬. 결과 그림은 선택판 Statistics & Quality에도. |
| d30 | 메뉴 | View 메뉴를 뺀다. 메뉴 8개: File, Data, Plot, Analyze, Statistics, DOE, Reliability, Help. 패널은 항상 켜 둔다. 화면 배율은 상태 줄 [Fit] [−] NN% [+], 25–400%, Ctrl+=/−/0(Fit)/1(100%), Ctrl+휠. 작업 영역에만 적용, 탭마다 기억. |
| d31 | 화면 | 글자와 도형 서식은 Properties에서만 바꾼다(서식 막대 없음). Text: Text, Box, Position. Line/Arrow: Line, Ends, Position. Rectangle/Ellipse: Line, Fill, Position. 글자는 두 번 눌러 그래프 위에서 입력. |
| d32 | 화면 | Copy graph format은 Properties 맨 아래 고정 줄: "Copy graph format" 글자, [Style|All] 분할 단추, 오른쪽 [Paste]. 늘 그래프 전체. Style은 모양만, All은 데이터만 빼고. 계열은 순서대로, 축 제목 글자는 빼고, Overview에서 여러 그래프에 한꺼번에 붙인다. |
| d33 | Assistant | PROJECT 아래 ASSISTANT 패널. 명령 등록 하나를 메뉴·Ctrl+K·Assistant·MCP가 공유. 제공자: Anthropic, Google, OpenAI 호환, 로컬. 키는 Windows 자격 증명 관리자(Remember key 기본 켬, Forget key, 못 쓰면 세션 메모리). 저장한 키는 저장한 주소에만. 설정은 톱니 단추 아래 팝오버. 삭제·저장·내보내기는 승인 카드. 데이터 값은 Send data values 켜야 전송. |
| d34 | 화면 | 스플래시: 600×320 흰 창, 왼쪽 그래프 그림(3차 곡선, 비행기 8.5° 회전), 오른쪽 로고 글자·버전·진행 문구와 %·막대·저작권. 애니메이션 끄기 설정이면 멈춤. 메인 창이 뜨면 바로 닫는다. 오류는 Copy details. 시작 페이지는 없음. |
| d35 | 화면 | 화면 부품은 `xyplane/ui/kit.py`에서만 가져온다. 목업 CSS 값 그대로: 입력 칸 26 px(반경 4, 테두리 #CBD8E6), 분할 단추 28 px, 도구 막대 단추 32 px, 섹션 단추는 3열 균등 격자, 패널 머리글 32 px 대문자 자간 .04em, 숫자 칸은 화살표 없이 휠·방향키. 본문 12 px, 트리 행 24 px와 선택 행 왼쪽 2 px #0992AA 막대. |
| d36 | 화면 | Overview와 보드 오른쪽 패널: LAYOUT, FIGURE OPTIONS(처음에 접힘), PROPERTIES 순서, 스크롤 없음. Columns·Rows는 Grid에서만. 내보내기 형식 PNG, TIF, JPG, PDF, SVG(벡터는 dpi 숨김). 확대·축소, 메모, 보드 복제, Save as board는 도구 막대와 Plot › Board 메뉴. Overview를 켜면 첫 그래프를 고른다. |
| d37 | 데이터 | Book 열 머리는 열 글자 + 역할 칩(X, Y, Z, YErr, Label). 고른 열은 머리와 본문에 옅은 색. X1/Y1 번호 표시는 두지 않는다. Column 패널: 제목 "Column B"와 경로 줄, COLUMN(Name, Long name, Unit, Role), VALUES(Type, Decimals, Formula), STATISTICS. 시트 이름은 탭을 두 번 눌러 바꾼다. |
| d38 | 그래프 서식 | 선 스타일 5종(Solid, Dash, Dot, Dash-dot, Long dash), 기호 채우기 Solid/Light/White/None. Error bars: Bars 또는 Band, 방향, 끝선 폭(기본 6 pt), 선 굵기, 색, 보이기. 색 프리셋 Default, Rainbow, Pastel, Deep, Grays, Shades of this color. 직접 고르는 색은 S/B 사각형 + 색상 막대 + hex 칸. 옛 값은 가까운 새 값으로 읽는다. 기본 그림은 d13–d15 그대로. |
| d39 | 메뉴 | Help: Documentation, DOE & Reliability Guides…, Keyboard Shortcuts, Check for Updates, Report a Problem, Open Logs Folder, Search commands, About XYplane. 그래프 페이지 막대와 보드 내보내기에 SVG를 둔다. |
| d40 | 그래프 종류 | 선택판 53종을 모두 그린다. 2D 10종은 계열(series), 여러 축·패널 7종은 레이아웃(settings["layout"], 계열 키 layer, 축 이름 y2·x3), 나머지(통계, 3D, 특수 좌표, Parallel)는 xyplane/plot/kinds/의 종류 모듈로 그린다. 새 종류는 파일만 더한다. 저장은 settings["stat_plot"] = {kind, columns, options}. 그리기 오류는 "This plot cannot be drawn."만 보이고 로그에 남긴다. |
| d41 | 시작 | 시작 순서: 명령줄 파일 > 복구 > 마지막 프로젝트 > 새 프로젝트. 마지막 프로젝트는 창을 띄운 뒤 연다. 열지 못하면 창을 막지 않고 한 줄로 알린다. |
| d42 | 보드 | Free의 창은 작업 공간 가장자리나 다른 창 가장자리에서 8 px 안이면 붙는다. 가장자리에 붙지 않으면 8 px 격자에 붙는다(Alt로 끔). 작업 공간(보이는 영역) 밖으로 나가지 않는다. |
| d43 | 화면 | 떨어진 창도 ANALYSIS 패널과 상태 줄을 가진다. 상태 메시지와 분석 미리보기는 활성 창으로 간다. 선택판 머리줄은 열 칩과 Options 영역을 둔다. 페이지 막대는 약 695 px에서 형식 드롭다운, 약 570 px에서 Page… 팝오버로 접는다. |
| d45 | 그래프 종류 | Rotate 3D 도구(그래프 도구 막대, Zoom 뒤): 3D Surface와 3D 5종에서만 켜진다. 가로 끌기 turn, 세로 끌기 tilt, 한 번 끌기가 Undo 한 단계, 더블클릭은 기본 보기. settings["view_3d"] = {turn, tilt}(기본 대비 차이, 도). 전체 앙각은 −89°…89°. Properties에 View 줄(Turn, Tilt, Reset view). 기본 그림은 예전 고정 사선 투영과 같다. 돌린 보기에서 겹치는 눈금 숫자는 뺀다. |
| d60 | 화면 | 편집기 탭 줄은 도구 줄 아래 선에서 5 px 띄운다. 탭 아이콘과 이름은 Project 트리 줄처럼 놓는다(16 px 아이콘을 대문자 가운데에 맞추고, 이름까지 6 px). 그래프 페이지 막대의 Export와 오른쪽 가장자리 사이는 Copy–Export 간격과 같은 6 px다. |
| d59 | 화면 | 패널 경계선은 진한 회청 #8696AC 1 px다. 왼쪽·오른쪽 열 양옆, 패널 사이, 도구 줄 아래, 상태 줄 위에 쓴다. 틈은 두지 않는다. 패널 바탕은 흰색이다. 패널 안 구분선은 옅은 LINE이다. |
| d58 | 화면 | 접기 단추는 그린 꺾쇠(열림 ∨, 접힘 ＞). PROPERTIES도 접힌다. 하나가 접히면 다른 하나가 나머지 높이를 갖는다. 보드에서는 PROPERTIES 머리글 아래만 숨는다. |
| d57 | 화면 | 패널 머리글은 옅은 회청 띠(#EDF2F8)와 INK 제목으로 패널 안 소제목과 구분한다. 접힌 머리글은 아래 줄이 없고, 분할 손잡이는 패널 쪽에 1 px 줄만 긋는다. Properties 이름 칸은 모두 84 px이고, 스크롤 막대가 생기면 오른쪽 끝을 맞춘다. Overview 아래 줄은 "Copy format", 좌우 14 px. |
| d56 | 화면 | 도구 줄: New·Open·Save | New Book(Ctrl+B)·Import(Ctrl+I) | Overview는 모든 탭에 보인다. Book 탭은 그 뒤에 Plot, 열 단추. Import는 확장자로 CSV·Excel·.opju를 고른다. Overview 꺼짐은 색 없음, 켜짐만 주황. 시트 격자선 LINE2, 열 머리 글자 보통 굵기·가운데. |
| d55 | 화면 | 시트 머리 아래 네 줄(Title~F(x)=)은 옅은 민트로 칠한다. 편집기 탭 영역은 accent 테두리 판이고 현재 탭이 판으로 열려 이어진다. 다른 탭 아래에도 같은 선을 그어 윗선이 끊기지 않는다. 시트 탭 줄 아래 6 px 여백. |
| d54 | 시트 | 열 머리는 글자(A, B)와 역할 칩만 보인다. Name은 Properties·툴팁에 둔다. 머리 아래 줄은 Title(축 제목, 비면 Name을 회색으로) / Unit / Legend(범례) / F(x)=. 범례는 Legend → Title → Name. 파일 필드 이름은 그대로(long_name, comments). |
| d53 | 시트 | X가 여러 개면 각 Y는 왼쪽에서 가장 가까운 X를 쓴다(선택에 X가 있으면 그 안에서). 시트 머리 칩은 X1·Y1·X2·Y2처럼 번호를 붙인다. |
| d52 | 분석 | Evenly Spaced에 Range(All data 기본 / From X to X)를 둔다. 구간은 Every N points에도 쓴다. Spacing "Number of points"는 같은 X 폭 칸 N개. Data Reduction 세 기능의 미리보기는 입력 계열 형식으로 그린다. `Show original`(기본 켬)이면 원본을 옅게 남기고, 끄면 결과가 대신하는 원본 점(구간이 있으면 구간 안만)을 숨긴다. Output Curves는 This sheet / New sheet. 분석 숫자 칸은 치는 동안 미리보기를 바꾼다. |
| d51 | Assistant | 재료 분석 네 명령(탄성계수, 오프셋 항복 강도, 인장 강도, 인성)을 선형 피팅과 같은 대상에 연결한다. 요청 하나에 한 가지. 탄성계수와 항복 강도는 질문의 X 구간 하나로 바로 계산하고, 없으면 구간을 지어내지 않고 폼을 연다. |
| d50 | 분석 | Materials: Offset Yield Strength(구간 탄성선을 Offset 기본 0.2 %만큼 옮겨 곡선과 처음 만나는 점), Tensile Strength(최고 응력과 파단점, 표만), Toughness(마지막 점까지 사다리꼴 넓이, MJ/m³, 표만). 단위 처리는 Elastic Modulus와 같다. |
| d49 | 분석 | 분석의 X 값 필드(Op.marks)를 그래프에 빨간 점선 세로선으로 그리고 두 선 사이를 칠한다. Pointer로 선을 끌고, 값이 비었으면 프레임을 가로질러 끌어 정한다. 움직임 없는 클릭은 원래 선택. 끈 값은 폼에 써서 Undo 한 단계. 내보내기에는 없다. 빈 값이 데이터 전체인 필드(By Group, Evenly Spaced)는 선을 데이터 처음과 끝에 두고 움직인 필드만 쓴다. |
| d48 | 화면 | 그래프 페이지 막대: 왼쪽 Copy format [Style|All]·Paste, 오른쪽 형식·dpi·픽셀 크기·Copy·Export. 페이지 크기는 Properties에서만 고친다. 창 폭 1100 이하에서는 패널을 아이콘 줄로 접고, 열면 줄 안에 자리를 잡아 작업 영역이 줄어든다. |
| d47 | 분석 | Analyze ▸ Materials ▸ Elastic Modulus: Fit(구간 회귀), Chord(현계수), Tangent(접선계수). 기본 구간은 두지 않고 사용자가 From X, To X를 넣는다. 최고 응력까지의 오르는 부분만 쓴다. 열 단위를 읽고, 하중–변위는 단면적과 표점 길이로 바꾼다. 결과 GPa 또는 MPa. 구간은 그래프에서도 정한다(d49). |
| d46 | 그래프 종류 | 3D 축: X, Y, Z 축은 화면에서 가장 왼쪽인 바닥 꼭짓점 하나에서 만나고, 돌리면 함께 옮겨 간다. 축 선과 바닥 격자는 데이터 뒤에 그린다. 뒤쪽 모서리를 지나는 바닥 축의 라벨은 나란한 앞 모서리(상자 윤곽)에 쓴다. 바닥 격자는 기본으로 켜고 Properties Floor grid로 끈다(settings["floor_grid_3d"] = False). |

### 남은 결정

| 번호 | 영역 | 내용 | 상태 |
|---|---|---|---|
| o1 | 그래프 기본 서식 | 기호 모양 순서, 선 그래프 첫 색(검정 또는 #515151). | 열림 |
| o2 | 개발용 Python | Store판을 계속 쓸지, 일반 설치판으로 바꿀지. | 열림 |
| o3 | 글자와 도형 위치 기준 | 글자·사각형·타원은 Page, 선·화살표는 Data. | 정함 |
| d44 | 그래프 종류 | 통계 정의는 그대로(Box 사분위수 선형 보간, Q-Q (i − 0.5)/n, 관리도 σ = 이동 범위 평균 / 1.128). 3D 기본 각도는 그대로 두고 Rotate 3D 도구로 돌려 본다. 3D 글자는 기본 서식보다 작게. Free는 8 px 격자 스냅 유지(Alt로 끔), 작업 공간은 보이는 영역. | 정함 |

## 링크

| 이름 | 위치 | 메모 |
|---|---|---|
| 메인 창 목업 | https://claude.ai/artifact/TXP5F2u4QLRDmrp68qqA6W | 메인 창, 그래프 선택판 A/B안, 아이콘 양식 비교. 사본은 `docs/mockups/` |
| 48 px 아이콘 검토 | https://claude.ai/artifact/EsDKZBMdqaAuGFWaxsrh9j | 확정된 44개 |
| 24 px 아이콘 검토 | https://claude.ai/artifact/2vVXhwxHXgN5774En8VB7q | 초안 96개 |
| 그래프 기본 서식 선택 | https://claude.ai/artifact/8Sr6ngfGF8oy2w8LSvRyg8 | 쓰지 않음. 예시 그림 기준으로 정했다. |
| 설계 문서 | `DESIGN.md` | |

## 변경 기록 (요약)

자세한 화면 규칙은 `DESIGN.md`에 있다. 아래는 위키 기록의 제목과 요점이다.

### 2026-12-07
- 1단계: 빈 Qt 창. PySide6 창, 앱 아이콘, `run.bat`.
- 2단계: 데이터 모델과 `.xyp`. `.xyp`는 zip이고 숫자 열은 pickle 없는 `.npy`. 저장은 임시 파일을 거친다.
- 화면 목업과 그래프 선택판 B안 결정. 도구 막대 아이콘 24 px, 단추 32 px.
- 아이콘 A안과 48 px 그래프 아이콘. 역할 색: frame `#8A9BB2`, ink `#0B2242`, data `#0992AA`, accent `#FF6D1A`.
- 모델 보강과 F(x) 계산. `eval` 없이 ast로 해석. `^`도 거듭제곱. 행 번호 `i`는 1부터.
- 24 px 아이콘 목록을 XYplane 명령에서 새로 뽑아 96개 확정. 모두 직접 그렸다.
- 그래프 기본 서식 확정(예시 그림 측정). 선 굵기 단위는 pt.
- 그래프 탭 목업: 데이터 자르기, 계열 선택 표시, Inspector를 Properties로 바꿈, 섹션 단추, Top/Right 축, 페이지 막대, 가로세로 비율과 위치 조절, Copy.

### 2026-12-08
- Plot frame 비율 입력, 가운데 정렬, 여백, Reset. 페이지 막대 입력 칸 잘림 수정.
- 계열 Plot type 타일(44종, 데이터에 맞게 켜짐), Error bars 섹션.
- 범례 항목 편집, 범례 기본 글자(Y 열 Comments 또는 열 이름).
- 점 하나 서식, 색 패널(프리셋, 벌집, 자유 선택).
- All series 설정: 색, 기호, 선, Plot type. 두 단계(계열 값이 All series보다 우선).
- 사용자가 만드는 심볼 목록, 속채움, 무늬. 선 스타일 목록, 열 테두리.
- Pan and scale 도구: 끌기는 이동, 휠은 Y, Shift+휠은 X.
- Book 도구 막대를 ui24로 바꿈. Plot 아이콘은 종이비행기.
- Overview: 토글, Properties로 고른 그래프 편집, Layout 패널(Fit, Grid, Free, Full screen), 잘라 낸 그래프와 탭, 트리에서 끌어 놓기, 간격(mm), 축 상자 정렬, 접는 탭과 번호 배지, 회색 바탕, 배치 복사와 내보내기.

### 2026-12-09
- 범례 Place: 안쪽 3곳, 바깥 왼쪽/오른쪽. 바깥이면 페이지가 늘어난다.
- Edit 메뉴와 Sort 제거.
- Analyze 메뉴 범위 결정(d23).

### 2026-12-10
- Analyze 메뉴 목업, Smooth와 Fit 탭, ANALYSIS 패널(접힘), 결과 링크와 트리.
- 메뉴 8개, 상태 줄 배율.
- Graph format 바닥 줄(Copy graph format [Style|All] Paste), 계열 스타일 오른쪽 클릭 메뉴.
- Assistant 패널 목업과 도구 막대 풍선 도움말.
- 스플래시 목업과 최종 모양.
- 3–8단계 구현, 검토 2회(33건 수정), 테스트 403개, PyInstaller exe 빌드, GitHub 비공개 저장소.
- 이후 웨이브 1–3: `docs/HANDOFF.md` 참고.

### 2026-12-11
- 다른 도구 작업 정리(커밋 22개): Settings 통합 창, Open Recent, 크래시 로그와 자동 저장·복구, 업데이트 확인, 설치 프로그램과 CI, Note 편집기, DOE·Reliability 가이드, Book 채우기 핸들, 그래프 도구(Zoom, Data reader, Mask points), 앱 아이콘 2단 체계.
- UI를 목업 구조로 다시 짰다. 목업 부품을 `xyplane/ui/kit.py`에 모으고 모든 화면이 쓴다. 메인 창, Book(역할 칩, 고른 열 강조, Column 패널), 그래프 탭(페이지 막대, 경로 줄, Frame 비율 상자, Copy graph format 줄, 패널 잘림 수정), ANALYSIS, Overview(LAYOUT·FIGURE OPTIONS·PROPERTIES), 선택판, Assistant(설정 팝오버, 답장 정렬 수정).
- 계열 Error bars 설정, Columns 폭, 색 프리셋과 색 선택기, All series 목록, 기호·선 목록, 점 패널.
- API 키를 Windows 자격 증명 관리자에 저장. 테스트 874개 통과. 커밋 6cbcfab.

### 2026-12-12
- 계열 Drop lines, Columns 방향·쌓기, Border, Add error columns to every series. 선택판 열 칩과 Options. Settings 창 키 저장. 페이지 막대 세 단계 접기.
- 시작할 때 마지막 프로젝트 다시 열기, Free 가장자리 붙기, 떨어진 창의 ANALYSIS·상태 줄.
- 선택판 53종을 모두 그린다. 종류 등록소 `xyplane/plot/kinds/`(통계 9, 3D 6, 특수 좌표 6, Parallel)와 여러 축 레이아웃 `xyplane/plot/layout.py`(Double Y, Multiple Y, Panels, Stacked, Offset, Waterfall, Marginal). 2D 5종은 계열로.
- 검토 2회. 전체 offscreen 테스트 1229개 통과.
- 남은 결정 3을 정했다(d44). 3D 그래프에 Rotate 3D 도구(d45). 검토 후 3D Bars 면과 순서, Undo, 도구 켜짐, 라벨 겹침 수정. 전체 offscreen 테스트 1423개 통과.
- 3D 축을 한 꼭짓점에 모으고 바닥 격자를 더했다(d46). 전체 offscreen 테스트 1433개 통과.
- 페이지 막대: W, H를 빼고 서식 복사·붙여넣기를 왼쪽에, 내보내기 설정을 Copy 옆에 뒀다. 좁은 창에서 패널을 줄 안에 열어 작업 영역이 줄어든다. 아이콘 툴팁 중복을 없앴다(d48). 범례를 끌어 옮길 수 있다.
- Analyze ▸ Materials ▸ Elastic Modulus를 더했다(d47). 계산 `xyplane/calc/materials.py`, 테스트 `tests/calc/test_materials.py`, `tests/test_materials_ui.py`.

### 2026-12-13
- Frame Ratio 줄이 패널 240 px에서 잘리던 문제를 고쳤다.
- 분석의 X 구간을 그래프에서 끌어 정한다(d49). Materials에 Offset Yield Strength, Tensile Strength, Toughness를 더했다(d50). Assistant에 재료 분석 네 명령을 연결했다(d51).
- Evenly Spaced에 Range(All data / From X to X)를 더하고, Data Reduction 미리보기에 점을 찍었다(d52).
- 여러 X: Y는 왼쪽 X와 짝짓고, 시트 칩에 X1·Y1 번호를 붙였다(d53).
- 열 머리를 글자로 바꾸고 Long name→Title, Comments→Legend로 이름을 바꿨다(d54).
