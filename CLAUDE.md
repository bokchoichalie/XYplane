# XYplane

XYplane은 과학 그래프와 데이터 분석을 위한 Windows 데스크톱 프로그램이다. Qt(PySide6) 기반이다.

## 문서

- `DESIGN.md`: 결정된 설계와 남은 결정. 작업 전에 읽는다. 결정이 바뀌면 여기에 고친다.
- `branding/`: 두 벌의 브랜드 자산(기본 테마는 light).
  - 작은 OS·브라우저 아이콘(작업표시줄·시작메뉴·바탕화면·창·파비콘): `branding/windows/xyplane-light.ico`, `branding/svg/xyplane-app-icon-light.svg`, `branding/png/app/`, `branding/web/`, `docs/favicon.svg`. `tools/app_icon.py`로 생성하며, 원본 4분할 종이비행기(`3.70x`, 기수 `912, 128`) 우하단(`536, 623`)에 배경색 윤곽선으로 분리한 각진 `XY` 모노그램(`16`–`32px`·파비콘은 바깥쪽 `24px`, `48px` 이상은 `16px`)을 배치해 바탕화면 바로가기 화살표와 겹치지 않게 한다.
  - 큰 브랜드 심볼·배너(96px 이상, README·About 창·문서·인스톨러): `branding/svg/xyplane-icon-light.svg`, `branding/svg/xyplane-logo-light.svg`, `branding/png/light/`. 좌표평면·궤적·종이비행기 전체 로고를 유지한다.
- `icons/`: 앱 안에서 쓰는 SVG 아이콘. 24 px는 `icons/ui24/`(목록 `index.csv`), 48 px 그래프 아이콘은 `icons/plot48/`. 둘 다 `tools/`의 스크립트로 만든다.
- 개발 위키: https://claude.ai/artifact/P4uJpc1zP5ogp1fhAgoKsT (slug `b2b4846f-1fd8-4b9b-b6fa-3b7199cf4636`). 페이지 원본은 `wiki/index.html`, 내용은 artifact db에 있다.
  - 컬렉션: `steps`(n, title, status: done|active|todo), `tasks`(title, status: doing|todo|done, step, note), `log`(date, title, items, files), `decisions`(area, text, order, open), `links`(title, url, note, order). 모든 문서에 `at`(ms)을 쓴다.
  - 작업을 끝내면 `db_write`로 tasks, log, steps를 갱신한다. 결정이 바뀌면 decisions도 고친다.

## 규칙

- UI 글자는 영어로 쓴다. 테마는 light 하나만 둔다.
- 다른 제품의 이름, 화면 캡처, 아이콘, 화면 배치를 가져오지 않는다.
- 주석은 코드가 왜 그런지 설명할 때만 쓴다. 측정 기록이나 작업 날짜는 주석에 쓰지 않는다.
- 계산 결과가 바뀌는 수정에는 테스트를 같이 쓴다.
- 커밋과 릴리스는 사용자가 요청할 때만 한다.
