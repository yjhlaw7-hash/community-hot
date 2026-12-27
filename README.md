# 커뮤니티 인기글

국내 커뮤니티 19곳의 인기글을 한 화면에 모아 보는 정적 웹 포털입니다.

- 사이트: https://yjhlaw7-hash.github.io/community-hot/
- 30분마다 GitHub Actions가 `scripts/fetch_posts.py`를 실행해 `data/posts.json`을 갱신합니다.
- 제목(또는 `원문 열기`)을 누르면 새 탭에서 원문이 바로 열립니다.

## 수집 대상 (19곳)

- 이슈링크 커뮤니티 베스트 15곳: 더쿠, 클리앙, 뽐뿌, MLB파크, 인벤, 인스티즈, 웃긴대학, 이토랜드, 82쿡, SLR클럽, 보배드림, 오늘의유머, 웃긴자료, 펨코, 루리웹
- 직접 파서 4곳: 네이트판(톡커들의 선택), 개드립(인기글), 아카라이브(베스트 라이브), 디시인사이드(실시간 베스트)

## 구조

- `index.html` — 정적 페이지. `data/posts.json`을 읽어 시간 범위(1·3·6·12·24시간), 정렬(인기·조회·댓글·최신), 사이트별 포함·제외, 검색, 키워드 숨김, 저장함, 다크 모드를 브라우저에서 처리합니다.
- `scripts/fetch_posts.py` — 수집 스크립트. 이슈링크 3·6·12·24시간 창(각 1·2페이지)과 직접 파서 4곳을 돌려 `data/posts.json`을 만듭니다. 사이트별 실패는 `sites_failed`에 기록하고 계속 진행합니다.
- `data/posts.json` — 마지막 수집 결과 (`updated_at` KST, `sites_ok`, `sites_failed`, `items`).
- `.github/workflows/update.yml` — 30분마다(`*/30 * * * *`) + 수동 실행(`workflow_dispatch`). 변경이 있으면 `[skip ci]`로 자동 커밋·푸시합니다.

## 요약·광고 설정

- **오늘의 핫이슈 3줄 요약** — `data/summary.json`이 있고 `lines`에 1~3개 항목이 들어 있으면 그 내용을 우선 표시하고, 파일이 없거나 비어 있으면 `data/posts.json`의 실시간 상위 3건(기본 보기와 같은 3시간·인기순·기본 제외 사이트)에서 자동으로 뽑아 표시합니다. `keywords`를 따로 넣지 않으면 상위 10건 제목에서 핵심 키워드를 자동 추출합니다.
  ```json
  {
    "updated_at": "2026-12-28T01:00:00+09:00",
    "keywords": ["키워드1", "키워드2"],
    "lines": [
      { "text": "한 줄 요약", "title": "원 제목", "site": "theqoo", "site_name": "더쿠", "views": 1234, "url": "https://..." }
    ]
  }
  ```
- **광고 슬롯** — `index.html` 스크립트 맨 위 `const AD_CONFIG = { showPlaceholders: true, adfitTop: '', adfitMid: '' };` 한 줄로 켜고 끕니다. `showPlaceholders: true`이면 광고 코드가 비었을 때 옅은 점선 안내를 보여 주고, `adfitTop`(1~5위 아래 가로 배너) · `adfitMid`(20위 아래 중간 슬롯)에 애드핏 광고단위 ID(`DAN-...`) 또는 애드핏·애드센스 광고 HTML 코드를 넣으면 바로 광고가 뜹니다.
- **하단 유입 배너** — 푸터 직전 `.inflow` 섹션에 `60초 실시간 뉴스` · `무료 생활법률 도구 모음` 카드 2개가 정적으로 들어 있습니다.

## 로컬 실행

```bash
pip install -r requirements.txt
python scripts/fetch_posts.py
python -m http.server 8000   # http://localhost:8000/
```
