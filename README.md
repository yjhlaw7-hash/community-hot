# 베스트 이슈

국내 커뮤니티 22곳의 인기글을 한 화면에 모아 보는 정적 웹 포털입니다.

- 사이트: https://bestissue.kr/ (GitHub Pages 커스텀 도메인 · `CNAME` = `bestissue.kr` · 이전 `yjhlaw7-hash.github.io/community-hot/` 주소는 301로 넘어옵니다)
- 10분마다 GitHub Actions가 `scripts/fetch_posts.py`를 실행해 `data/posts.json`을 갱신합니다.
- 검색엔진 등록용 `robots.txt`·`sitemap.xml`(https://bestissue.kr/sitemap.xml)이 사이트 루트에 있습니다.
- 제목(또는 `원문 열기`)을 누르면 새 탭에서 원문이 바로 열립니다 — 이슈링크를 거치지 않고 원문 커뮤니티 직링크로 연결됩니다.

## 수집 대상 (22곳)

- 화면의 커뮤니티 필터 칩은 `전체 보기` 맨 앞 고정, 그 뒤 **국내 이용자·규모 순(추정 — 디시·펨코·더쿠·인티·뽐뿌·루리·보배·클량·네이트판·엠팍·인벤·웃대·개드립·해연갤·이토·디미토리·82쿡·오유·가생이·딜바다·와고·SLR)**으로 놓이며, 수집이 실패한 칩(빨간 점)도 같은 순서를 따릅니다. 푸터의 커뮤니티 목록도 같은 순서입니다. 이 순서는 일반적으로 알려진 규모·활성도를 바탕으로 한 추정치이며 정확한 실시간 순위가 아닙니다.
- 이슈링크 커뮤니티 베스트 15곳: 더쿠, 클리앙, 뽐뿌, MLB파크, 인벤, 인스티즈, 웃긴대학, 이토랜드, 82쿡, SLR클럽, 보배드림, 오늘의유머, 웃긴자료, 펨코, 루리웹
- 직접 파서 7곳: 네이트판(톡커들의 선택), 개드립(인기글), 디시인사이드(실시간 베스트), 가생이(메인 페이지 실시간 베스트), 딜바다(국내핫딜·해외핫딜 게시판), 디미토리(이슈/유머 게시판), 해연갤(전체 개념글 모아보기)
- 아카라이브는 해외(GitHub Actions 러너) IP에서 Cloudflare 403으로 막혀 2026-12-28 제거했습니다.
- 해외 러너에서 접속해 보니 403·봇 챌린지·타임아웃·로그인 필요로 제외한 후보: 다모앙(403 Cloudflare), 미코(403 Cloudflare), 기글하드웨어(403), 퀘이사존(403 Cloudflare), 쿨엔조이(타임아웃), 알구몬(봇 챌린지), PGR21(Anubis 챌린지), 도탁스(Daum 카페 목록 AJAX 403), 블라인드·에브리타임·잡플래닛(로그인/403), 오르비(국내 전용 403), NBA매니아·세리에매니아(429 보안 확인), 팍스넷(제목이 javascript 링크라 직링크 불가), 오토스파이넷(인기게시물 날짜 필터 결과 0건).

## 구조

- `index.html` — 정적 페이지. `data/posts.json`을 읽어 시간 범위(전체·1·3·6·12·24시간), 정렬(인기·조회·댓글·최신), 주제 탭(전체·유머·정치·경제·연예·IT), 사이트별 포함·제외, 검색, 키워드 숨김, 저장함, 다크 모드를 브라우저에서 처리합니다.
  - **실시간 뉴스** — 목록 맨 위 `#newsBox`(슬림 블록, 행 높이 30~32px, 제목 한 줄 말줄임, 언론사 배지 + 제목 + 원문↗). `data/posts.json`의 `news`가 비어 있으면 숨습니다.
  - **행 높이 슬림화** — 게시글 한 행을 압축해 한 화면에 더 많은 순위가 보입니다(2026-12-28). 데스크톱(900px 이상)은 `순위 · 커뮤니티 · 제목 · 메타 · 공유/별` 5열 한 줄로 행 높이 **35px**, 제목(`.row-title`)은 15px·굵기 600·한 줄 말줄임(`white-space: nowrap; text-overflow: ellipsis`)·라이트 `#111827` / 다크 `#F9FAFB`입니다. 모바일(390px)은 2줄 카드형(행 높이 약 **50px**)으로 1줄에 제목(14px·굵기 600·한 줄 말줄임)+우측 `[댓글수]`, 2줄에 `커뮤니티 태그 [NEW/▲급상승] · 조회 · 시간 · 원문↗`+우측 `[공유][별]`이 놓입니다(작성자 이름은 모바일에서 숨김, 380px 이하에서는 원문 라벨 대신 아이콘만). 첫 화면 노출은 1280×800에서 14위(15위 일부), 390×844에서 11위(12위 일부)까지입니다.
  - **초기 기본값(v2 필터)** — 첫 방문(그리고 v2 이전에 저장된 필터가 있는 기존 방문 1회)은 커뮤니티 `전체 보기`(제외 없음) · 시간 `전체` · 주제 `전체` · 정렬 `인기`이며, 수집된 모든 커뮤니티 글(현재 약 900건)이 `더 보기` 없이 첫 목록에 그대로 나옵니다(`LIMIT = 1000`, 목록 머리에는 실제 노출 건수와 그 글에 들어 있는 커뮤니티 수를 표시). 필터 기본값 버전은 `localStorage`의 `set:ver`(현재 `"2"`)로 관리하고, 그 뒤 사용자가 바꾼 필터는 계속 유지됩니다.
- `scripts/fetch_posts.py` — 수집 스크립트. 이슈링크 3·6·12·24시간 창(각 1·2페이지)과 직접 파서 7곳을 돌려 `data/posts.json`을 만듭니다. 직전 `data/posts.json`에 없던 글에는 `is_new: true`를 붙입니다. 사이트별 실패는 `sites_failed`에 기록하고 계속 진행합니다.
- `data/posts.json` — 마지막 수집 결과 (`updated_at` KST, `sites_ok`, `sites_failed`, `new_count`, `links`, `items`, `news`). 이슈링크에서 온 항목은 `il`(이슈링크 URL) 필드를 함께 가져 다음 회차 링크 캐시로 재사용합니다. `news` 필드에는 실시간 뉴스 TOP 5(Google 뉴스 한국 주요 뉴스, 서로 다른 언론사 5곳, 원문 직링크)가 들어갑니다.
- `og-bestissue.png` — 1200×630 Open Graph / Twitter Card 썸네일(베스트 이슈 배너, Pillow로 제작, `head`의 `og:image`·`twitter:image`에 연결). 예전 `og-image.png`는 더 이상 참조하지 않습니다.
- `manifest.json` · `sw.js` · `icon-192.png` · `icon-512.png` · `icon-maskable-512.png` · `apple-touch-icon.png` · `favicon.ico`/`favicon.svg`/`favicon-16·32·64x64.png` — PWA(홈 화면에 추가)용 매니페스트·서비스워커·아이콘·파비콘(2026-12-29 `베스트 이슈` v2 디자인, `.scratch/make_icons_v2.py`로 Pillow 제작).
- `.github/workflows/update.yml` — 10분마다(`*/10 * * * *`) + 수동 실행(`workflow_dispatch`). 변경이 있으면 `[skip ci]`로 자동 커밋·푸시합니다.

## 원문 직링크 전환 (이슈링크 Location 해석)

- 이슈링크 글 링크(`/community/go/{site}/{id}`)는 `301/302/303/307/308 + Location: <원문 URL>`로 답합니다. `scripts/fetch_posts.py`의 `resolve_issuelink_links()`가 리다이렉트를 따라가지 않고(원문 사이트로 요청하지 않음) `Location` 헤더만 읽어 `url`을 원문 직링크로 바꿔 끼웁니다. HEAD 우선, 실패 시 GET, 동시 4요청·건당 6초·전체 180초 예산.
- 해외 러너에서 원문 사이트가 403·406·430·timeout으로 막힌 곳(뽐뿌·보배드림·오유·펨코·루리 등)도 사용자 링크는 원문 직링크가 됩니다.
- 이미 해석한 링크는 항목의 `il` 필드로 `data/posts.json`에 남아 다음 회차엔 다시 요청하지 않습니다(캐시). 실패하면 그 항목만 이슈링크 URL을 유지합니다. 결과 비율은 `links.direct_pct`과 Actions 로그 `직링크: N/N건 (100.0%)`으로 확인합니다.
- `is_new` 판정은 `url`과 `il`을 모두 직전 수집본과 비교해, 링크 형식이 바뀌어도 기존 글이 NEW로 잘못 뜨지 않습니다.

## PWA (홈 화면에 추가)

- `manifest.json` — `name: 베스트 이슈`, `short_name: 베스트 이슈`, `start_url/scope: ./`, `display: standalone`, `theme_color/background_color: #0F1216`, 아이콘 `icon-192.png?v=2`·`icon-512.png?v=2`(any) + `icon-maskable-512.png?v=2`(maskable, 중앙 80% 안전 영역). `index.html`은 `apple-touch-icon.png?v=2`(180×180)와 `favicon.ico`/`favicon.svg`/`favicon-16x16.png`/`favicon-32x32.png?v=2`를 연결합니다.
- `sw.js` — 정적 셸(`/`, `index.html`, `manifest.json`, 아이콘·파비콘, `og-bestissue.png`)은 캐시 우선 + 백그라운드 갱신, `data/posts.json`은 **네트워크 우선**(항상 최신, 오프라인일 때만 캐시 폴백). `index.html`의 `load` 이벤트에서 `./sw.js`를 등록합니다. 캐시 버전은 `v19-2026-12-29`.
- 설치 안내 — Android/Chrome은 `beforeinstallprompt`가 오면 하단 배너(`홈 화면에 앱으로 추가` + `추가` 버튼)를 띄우고, 버튼을 누르면 네이티브 설치 프롬프트를 호출합니다. iOS Safari(미설치)는 1회 닫을 수 있는 `공유 버튼 → 홈 화면에 추가` 안내를 보여 줍니다. 닫으면 Android는 14일, iOS는 계속 숨깁니다(`localStorage: ui:installDismissed`).

## 읽음 표시 · NEW · ▲ 급상승

- **읽음 표시** — 제목이나 `원문 열기`를 누른 글의 URL을 `localStorage`(`read:urls`, 최근 1,000건)에 저장하고, 읽은 글은 제목을 살짝 흐리게(`.is-read`) 표시합니다.
- **NEW** — `fetch_posts.py`의 `is_new: true`를 우선 표시하고, 없으면 브라우저가 직전 방문 스냅샷(`seen:urls`)과 비교해 새로 뜬 글에 배지를 붙입니다(`new:map`에 만료 시각을 두어 30분 유지). 첫 방문에는 200개가 전부 NEW가 되지 않도록 최근 45분 이내 작성 글만 표시합니다.
- **▲ 급상승** — 현재 목록에서 `(조회수 + 6×댓글) ÷ 작성 경과 시간(시간, 최소 0.5)`이 높은 상위 8건(커뮤니티당 최대 2건)에 표시합니다.

## 주제별 빠른 탭

- `전체 · 유머 · 정치 · 경제 · 연예 · IT` 칩을 시간·정렬·커뮤니티 필터와 함께 조합해 쓸 수 있고, 칩마다 현재 조건의 건수가 보입니다.
- 분류는 `index.html`의 `TOPIC_KW` 키워드 규칙(`classifyTopic(title, site)`)으로 제목을 보고 정치 → 경제 → IT → 연예 → 유머 순으로 판정합니다. 어느 규칙에도 맞지 않는 글은 `전체`에만 나옵니다. `유머`는 유머 표현(ㅋㅋ·ㅎㅎ·ㅠㅠ 등), 동물·귀여움 키워드, 유머 커뮤니티(웃대·오유·와고) 글에 붙습니다.

## 공유 버튼 · SEO

- `robots.txt` — `User-agent: * / Allow: / / Disallow: /admin.html / Sitemap: https://bestissue.kr/sitemap.xml`.
- `sitemap.xml` — `https://bestissue.kr/`(priority 1.0, changefreq hourly) · `https://bestissue.kr/privacy.html`(priority 0.3, changefreq monthly).

- 각 행의 별표 옆 공유 아이콘: 모바일에서는 `navigator.share`(제목+원문 URL)를, PC·미지원 환경에서는 `제목 - URL` 클립보드 복사 후 `링크 복사됨!` 토스트를 보여 줍니다.
- `<head>`에 `description`, `canonical`, Open Graph(`og:type`·`og:title`·`og:description`·`og:url`·`og:image`), Twitter Card(`summary_large_image`) 메타 태그가 들어 있습니다. `canonical`·`og:url`·`og:image`·`twitter:image`와 `privacy.html`의 `canonical`은 모두 `https://bestissue.kr/` 기준입니다. 사이트 주소가 바뀌면 이 도메인도 함께 바꿔 주세요.

## 실시간 뉴스 TOP 5 · 광고 설정

- **실시간 뉴스 TOP 5 (2026-12-29 복원)** — 인기글 목록 위에 슬림한 `실시간 뉴스` 블록으로 1~5번 기사를 보여 줍니다(제목 + 언론사 배지 + 새 탭 원문 직링크, 건수·갱신 시각 문구 없음). `scripts/fetch_posts.py`의 `fetch_news_gnews()`가 Google 뉴스 한국 ‘주요 뉴스’ RSS에서 서로 다른 언론사 최대 5곳을 골라 `batchexecute`로 원문 직링크를 풀고 HTTP 200을 확인해 `data/posts.json`의 `news` 필드(및 로컬 `data/summary.json`)에 넣습니다. 5건을 못 채우거나 실패하면 연합뉴스 ‘이 시각 많이 본 뉴스’(조회수 순)로 폴백합니다. 페이지는 `data/posts.json`의 `news`만 읽습니다.
- **광고 슬롯** — `index.html` 스크립트 맨 위 `const AD_CONFIG = { showPlaceholders: false, adfitTop: '', adfitMid: '' };` 한 줄로 켜고 끕니다. 기본값 `showPlaceholders: false`라 광고 코드가 비어 있을 때는 방문자 화면에 아무 자리 표시도 보이지 않습니다. 애드핏·애드센스 승인 뒤 `showPlaceholders: true`로 바꾸거나 `adfitTop`(1~5위 아래 가로 배너) · `adfitMid`(20위 아래 중간 슬롯)에 애드핏 광고단위 ID(`DAN-...`) 또는 광고 HTML 코드를 넣으면 바로 광고가 뜹니다.

## 관리자 · 광고단가 계산기 페이지 (`/admin.html`)

- `https://bestissue.kr/admin.html` — 사이트 운영 현황(마지막 수집 시각, 성공/실패 커뮤니티 수, 총 글 수, 실패 사유), **광고단가·예상 수익 시뮬레이터**, 수집·링크 건강 체크 표를 한 화면에 모은 관리자 전용 페이지입니다. `<meta name="robots" content="noindex, nofollow">`로 검색 노출을 막았고, 사이트 어디에서도 링크하지 않습니다.
- 시뮬레이터 입력값(일일 UV, PV/UV, CTR, 배너 CPC·RPM, 직접 광고 CPM)은 서버로 보내지 않고 브라우저 `localStorage`(`admin:sim:v1`)에만 저장됩니다. 도메인 비용 기준은 연 12,540원(비아웹 .kr)입니다.
- **GA4 연동** — Google Analytics 4 계정 `bestissue` · 속성 `bestissue.kr`(보고 시간대 대한민국 GMT+09:00, 통화 대한민국 원 ₩) · 웹 스트림 `bestissue.kr`(https://bestissue.kr, 스트림 ID 16640190371)가 연동되어 있고, `index.html` `<head>` 상단 `const GA_MEASUREMENT_ID = 'G-19MVMHSFSC';` 한 줄로 `gtag.js`가 로드되어 방문자(UV)·페이지뷰(PV)·실시간 접속자가 GA4에 쌓입니다. 값을 비우면 스크립트를 불러오지 않아 추적 요청 0건입니다. `admin.html`은 이 값을 `index.html`에서 읽어 연동 상태(미연동/연동됨)를 표시합니다.
- `sw.js` — `admin.html`·`index.html`·`privacy.html`은 Network-First(`no-store`), `data/*.json`도 Network-First라 관리자 페이지는 항상 최신 HTML·데이터를 봅니다. 캐시 버전은 `v21-2026-12-30`.
- **📡 실시간 접속 현황 (익명 카운터, 2026-12-30 추가)** — `admin.html` 상단 카드에만 표시합니다(현재 접속자=최근 3분 활성 세션, 오늘 KST UV/PV, 누적 UV/PV, 15초 자동 갱신 + `지금 새로고침` 버튼). `index.html`은 화면 표시 없이 `https://bestissue-cron.yjhlaw7.workers.dev/ping?sid=…&pv=1`로 익명 핑만 보냅니다(페이지 로드 1회 PV, 표시 중 60초 하트비트, 탭 비활성 시 중단). 세션 토큰은 `localStorage` `stat:sid`(무작위 24자리), IP·기기 정보는 저장하지 않습니다. 집계 API는 `GET https://bestissue-cron.yjhlaw7.workers.dev/stats`(JSON).

## 개인정보처리방침 (`/privacy.html`)

- `https://bestissue.kr/privacy.html` — 카카오 애드핏·구글 애드센스 심사 제출용 개인정보처리방침입니다. `index.html` 푸터(`footer.foot`)의 `개인정보처리방침` 링크로 연결되며, 본문 상·하단에 `← 메인으로 돌아가기` 링크가 있습니다.
- 수집 항목(회원가입 없음·서버 미저장, 브라우저 `localStorage`의 읽음 기록·저장함·화면 필터·방문 기록·화면 상태·익명 접속 토큰 `stat:sid`만 저장), 쿠키·익명 이용 정보(Google Analytics, 카카오 애드핏·Google AdSense 등 제3자 광고 플랫폼), ④ 익명 접속 통계(자체 카운터 — 익명 토큰·접속 시각만 전송, IP·기기 정보 미저장), 외부 사이트 링크, 보유·이용 기간 및 파기, 문의처(`yjhlaw7@gmail.com`, 운영자 양주호), 시행일(2026년 12월 28일) 및 개정 고지 안내를 담았습니다.
- 다크·라이트 모드와 390px 모바일 화면에 대응하며, `GA_MEASUREMENT_ID` 자리와 테마 전환 버튼은 `index.html`과 동일하게 동작합니다.

## 로컬 실행

```bash
pip install -r requirements.txt
python scripts/fetch_posts.py
python -m http.server 8000   # http://localhost:8000/
```
