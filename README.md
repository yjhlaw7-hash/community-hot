# 커뮤니티 인기글

국내 커뮤니티 19곳의 인기글을 한 화면에 모아 보는 정적 웹 포털입니다.

- 사이트: https://yjhlaw7-hash.github.io/community-hot/
- 30분마다 GitHub Actions가 `scripts/fetch_posts.py`를 실행해 `data/posts.json`을 갱신합니다.
- 제목(또는 `원문 열기`)을 누르면 새 탭에서 원문이 바로 열립니다.

## 수집 대상 (19곳)

- 이슈링크 커뮤니티 베스트 15곳: 더쿠, 클리앙, 뽐뿌, MLB파크, 인벤, 인스티즈, 웃긴대학, 이토랜드, 82쿡, SLR클럽, 보배드림, 오늘의유머, 웃긴자료, 펨코, 루리웹
- 직접 파서 4곳: 네이트판(톡커들의 선택), 개드립(인기글), 아카라이브(베스트 라이브), 디시인사이드(실시간 베스트)

## 구조

- `index.html` — 정적 페이지. `data/posts.json`을 읽어 시간 범위(1·3·6·12·24시간), 정렬(인기·조회·댓글·최신), 주제 탭(전체·유머·정치·경제·연예·IT), 사이트별 포함·제외, 검색, 키워드 숨김, 저장함, 다크 모드를 브라우저에서 처리합니다.
- `scripts/fetch_posts.py` — 수집 스크립트. 이슈링크 3·6·12·24시간 창(각 1·2페이지)과 직접 파서 4곳을 돌려 `data/posts.json`을 만듭니다. 직전 `data/posts.json`에 없던 글에는 `is_new: true`를 붙입니다. 사이트별 실패는 `sites_failed`에 기록하고 계속 진행합니다.
- `data/posts.json` — 마지막 수집 결과 (`updated_at` KST, `sites_ok`, `sites_failed`, `new_count`, `items`).
- `og-image.png` — 1200×630 Open Graph / Twitter Card 썸네일(Pillow로 제작, `head`의 `og:image`·`twitter:image`에 연결).
- `.github/workflows/update.yml` — 30분마다(`*/30 * * * *`) + 수동 실행(`workflow_dispatch`). 변경이 있으면 `[skip ci]`로 자동 커밋·푸시합니다.

## 읽음 표시 · NEW · ▲ 급상승

- **읽음 표시** — 제목이나 `원문 열기`를 누른 글의 URL을 `localStorage`(`read:urls`, 최근 1,000건)에 저장하고, 읽은 글은 제목을 살짝 흐리게(`.is-read`) 표시합니다.
- **NEW** — `fetch_posts.py`의 `is_new: true`를 우선 표시하고, 없으면 브라우저가 직전 방문 스냅샷(`seen:urls`)과 비교해 새로 뜬 글에 배지를 붙입니다(`new:map`에 만료 시각을 두어 30분 유지). 첫 방문에는 200개가 전부 NEW가 되지 않도록 최근 45분 이내 작성 글만 표시합니다.
- **▲ 급상승** — 현재 목록에서 `(조회수 + 6×댓글) ÷ 작성 경과 시간(시간, 최소 0.5)`이 높은 상위 8건(커뮤니티당 최대 2건)에 표시합니다.

## 주제별 빠른 탭

- `전체 · 유머 · 정치 · 경제 · 연예 · IT` 칩을 시간·정렬·커뮤니티 필터와 함께 조합해 쓸 수 있고, 칩마다 현재 조건의 건수가 보입니다.
- 분류는 `index.html`의 `TOPIC_KW` 키워드 규칙(`classifyTopic(title, site)`)으로 제목을 보고 정치 → 경제 → IT → 연예 → 유머 순으로 판정합니다. 어느 규칙에도 맞지 않는 글은 `전체`에만 나옵니다. `유머`는 유머 표현(ㅋㅋ·ㅎㅎ·ㅠㅠ 등), 동물·귀여움 키워드, 유머 커뮤니티(웃대·오유·와고) 글에 붙습니다.

## 공유 버튼 · SEO

- 각 행의 별표 옆 공유 아이콘: 모바일에서는 `navigator.share`(제목+원문 URL)를, PC·미지원 환경에서는 `제목 - URL` 클립보드 복사 후 `링크 복사됨!` 토스트를 보여 줍니다.
- `<head>`에 `description`, `canonical`, Open Graph(`og:type`·`og:title`·`og:description`·`og:url`·`og:image`), Twitter Card(`summary_large_image`) 메타 태그가 들어 있습니다. 사이트 주소가 바뀌면 `canonical`·`og:url`·`og:image`·`twitter:image`의 도메인도 함께 바꿔 주세요.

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

## 로컬 실행

```bash
pip install -r requirements.txt
python scripts/fetch_posts.py
python -m http.server 8000   # http://localhost:8000/
```
