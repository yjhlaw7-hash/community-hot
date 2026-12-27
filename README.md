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

## 로컬 실행

```bash
pip install -r requirements.txt
python scripts/fetch_posts.py
python -m http.server 8000   # http://localhost:8000/
```
