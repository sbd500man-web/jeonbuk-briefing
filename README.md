# 전북 정책브리핑 모니터

정부 정책브리핑(korea.kr) 보도자료 가운데 '전북'과 도내 14개 시군(전주·군산·익산·정읍·남원·김제·완주·진안·무주·장수·임실·순창·고창·부안)이 언급된 자료를 매일 아침 정리하는 페이지입니다.

- 페이지: GitHub Pages (`docs/index.html`)
- 갱신: `.github/workflows/daily.yml` — 매일 08:30(KST) 예약 실행, Actions 탭에서 수동 실행 가능
- 수집: `scripts/collect.py` — 최근 3일 목록에서 처음 보는 자료만 열어 본문·첨부·게시 시각·보도시점·배포 시각을 읽고, 키워드가 있으면 `data/items.json`에 추가
- 요약: 저장소 Secret `ANTHROPIC_API_KEY`가 있으면 Claude(claude-opus-5-5)로 요약·분류, 없으면 본문 발췌만 표시
- 페이지 생성: `scripts/build.py` — 최근 7일치를 `scripts/template.html`에 넣어 `docs/index.html` 생성

로컬 실행:

```
python scripts/collect.py
python scripts/build.py
```
