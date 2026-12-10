# 화면 목업

화면을 만들 때 모양과 배치를 이 목업에 맞춘다. 목업과 `DESIGN.md`가 다르면 `DESIGN.md`를 따른다.

| 파일 | 화면 |
|---|---|
| `Main.dc.html` | 메인 창 전체 배치 |
| `Sheet.dc.html` | 데이터 시트 탭 |
| `GraphTab.dc.html` | 그래프 탭과 Properties |
| `PlotPicker*.dc.html`, `PlotCatalog.dc.html` | 그래프 종류 선택판 |
| `Overview*.dc.html`, `Board1.dc.html` | Overview와 보드 |
| `Assistant.html` | Assistant 패널 |
| `Splash.dc.html` | 시작 화면 |
| `IconStyles.dc.html`, `IconStroke.dc.html` | 아이콘 모양 기준 |

`.dc.html` 파일은 디자인 도구에서 만들었다. 실행에 필요한 `support.js`는 저장소에 없다. 그래서 브라우저에서 바로 열면 화면이 나오지 않을 수 있다. 그때는 HTML 안의 마크업과 CSS(색, 크기, 간격)를 읽어서 기준으로 쓴다.
