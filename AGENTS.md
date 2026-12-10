# AGENTS.md

이 저장소의 규칙은 `CLAUDE.md`에 있다. 작업 전에 아래 순서로 읽는다.

1. `CLAUDE.md`: 프로젝트 규칙.
2. `docs/HANDOFF.md`: 지금 상태와 이어서 할 일. 0절부터 읽는다.
3. `DESIGN.md`: 확정된 설계. 작업할 기능의 절을 읽는다.
4. `xyplane/ui/__init__.py`: 화면 모듈 사이의 공개 API.
5. `docs/wiki/WIKI.md`: 개발 위키 사본(결정 d01–d34, 변경 기록).
6. `docs/mockups/`: 화면 목업. 새 화면이나 고치는 화면은 목업의 색, 크기, 간격, 배치에 맞춘다.

## 추가 규칙

- 사용자에게는 한국어로, 짧은 문장으로 보고한다.
- 커밋 전에 전체 테스트를 돌린다: `python -m pytest -q -p no:cacheprovider`. 화면이 없으면 `QT_QPA_PLATFORM=offscreen`을 둔다.
- 작업 하나를 끝내면 `docs/HANDOFF.md`의 0절과 6절 상태 표를 갱신한다.
- 이전 프로그램의 소스 폴더가 주어져도 읽기만 한다. 그 코드의 주석, 독스트링, 날짜 기록은 가져오지 않는다. 이름에 든 상용 프로그램 이름은 기능 이름으로 바꾼다.
- 개발 위키(claude.ai artifact)는 고치지 않는다. 바뀐 점은 `docs/HANDOFF.md`에 적는다.
