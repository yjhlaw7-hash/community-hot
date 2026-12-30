#!/usr/bin/env python3
"""커뮤니티 인기글 — 정적 사이트(GitHub Pages)용 수집 스크립트.

`mini-apps/community-hot/app.py` 의 파서를 그대로 재사용해
이슈링크 골라보기(15개 커뮤니티, 3·6·12·24시간 창)와
네이트판·개드립·디시인사이드·가생이·딜바다·디미토리·해연갤 직접 파서(7곳)를 돌리고
`data/posts.json` 을 만든다.

함께 Google 뉴스 한국 '주요 뉴스'(서로 다른 언론사 최대 5곳, 원문 직링크)에서
주요·인기 뉴스 TOP 5를 골라 `data/summary.json` 에 저장하고, 같은 내용을 `data/posts.json` 의 `news` 필드에도 넣는다.
Google 뉴스가 실패(503·타임아웃·빈 결과·5건 미달)하면 직전 정상 Google 뉴스 결과를 그대로 유지하고,
이전 정상 결과가 없는 최초 실행 등에만 연합뉴스 '이 시각 많이 본 뉴스'로 폴백한다
(update.yml 이 `data/posts.json` 만 커밋하므로, 페이지는 둘 중 더 최신 것을 보여 준다).

- 한 사이트가 실패해도 나머지는 정상 저장하고 `sites_failed` 에 이유를 남긴다.
- 아무것도 수집하지 못하면 기존 `data/posts.json` 을 덮어쓰지 않고 종료코드 1 로 끝난다.
"""
import html as html_lib
import json
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(ROOT, "data", "posts.json")

# 시간 창(이슈링크는 최소 3시간). 1시간 보기는 3시간 결과에서 클라이언트가 골라낸다.
ISSUELINK_WINDOWS = (3, 6, 12, 24)
ISSUELINK_PAGES = (1, 2)
RETRIES = 1

KST = timezone(timedelta(hours=9))

FILTER_URL = (
    "https://www.issuelink.co.kr/community/filterview/"
    "{exclude}/{hours}/{sort}/_self/blank/blank/blank"
)

# 화면 칩 순서와 같은 커뮤니티 목록 (왼쪽 → 오른쪽).
# 펨코·루리·디시는 맨 오른쪽에 두고 기본 제외한다.
SITES = [
    ("theqoo", "더쿠"),
    ("clien", "클량"),
    ("ppomppu", "뽐뿌"),
    ("mlbpark", "엠팍"),
    ("inven", "인벤"),
    ("instiz", "인티"),
    ("humoruniv", "웃대"),
    ("etoland", "이토"),
    ("82cook", "82쿡"),
    ("slr", "SLR"),
    ("bobae", "보배"),
    ("todayhumor", "오유"),
    ("ygosu", "와고"),
    ("pann", "네이트판"),
    ("dogdrip", "개드립"),
    ("gasengi", "가생이"),
    ("dealbada", "딜바다"),
    ("dmitory", "디미토리"),
    ("hygall", "해연갤"),
    ("fmkorea", "펨코"),
    ("ruliweb", "루리"),
    ("dcinside", "디시"),
]
SITE_NAME = dict(SITES)
SITE_ORDER = [code for code, _ in SITES]

# 이슈링크가 대신 긁어 주는 15곳 (URL 의 exclude 파라미터에는 이 코드만 넣어야 한다)
ISSUELINK_CODES = [
    "theqoo", "clien", "ppomppu", "mlbpark", "inven", "instiz",
    "humoruniv", "etoland", "82cook", "slr", "bobae", "todayhumor",
    "ygosu", "fmkorea", "ruliweb",
]
ISSUELINK_SET = set(ISSUELINK_CODES)

SORTS = {"adj": "인기순", "read": "조회순", "comment": "댓글순", "time": "최신순"}
HOURS_ALLOWED = (1, 3, 6, 12, 24)
DEFAULT_EXCLUDE = ["fmkorea", "ruliweb", "dcinside"]
DEFAULT_HOURS = 3
DEFAULT_SORT = "adj"
DEFAULT_LIMIT = 200
MAX_LIMIT = 200

CACHE_TTL = 60            # 초: 이 안에는 다시 부르지 않는다
STALE_MAX_AGE = 6 * 3600  # 초: 장애 시 이보다 오래된 캐시는 쓰지 않는다
SITE_TIMEOUT = 12         # 초: 새 사이트 하나당 타임아웃 (GitHub Actions 해외 러너 기준)
ISSUELINK_TIMEOUT = 15    # 초: 이슈링크 한 페이지 타임아웃
RESOLVE_WORKERS = 4       # 이슈링크 아웃링크 → 원문 직링크 해석 동시 요청 수
RESOLVE_TIMEOUT = 6       # 초: 직링크 한 건 해석 타임아웃
RESOLVE_BUDGET = 180      # 초: 해석 단계 전체 시간 예산 (10분 잡 타임아웃 안에 넉넉히)
RESOLVE_FAIL_STREAK = 12  # 연속 실패가 이만큼 이어지면 해석 중단(이슈링크 URL 유지)
UPSTREAM_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
# 2026-12-30 21:00 KST 부터 issuelink.co.kr 이 해외 IP 의 데스크톱 브라우저 UA 요청을 403 으로 막는다
# (한국 IP 데스크톱·모바일 UA·봇 UA 는 200). 이슈링크 요청과 아웃링크(community/go) 해석에만
# 모바일 브라우저 UA 를 쓰고, 403 이면 두 번째 모바일 UA 로 한 번 더 시도한다.
ISSUELINK_UA = (
    "Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)
ISSUELINK_UA_FALLBACK = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1"
)

MAX_TITLE_LEN = 160
MAX_AUTHOR_LEN = 40

# ── 공통 ──────────────────────────────────────────────────────────────────
TAG_RE = re.compile(r"<[^>]+>")


def _int(text):
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else 0


def _clean(text):
    text = TAG_RE.sub("", text or "")
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _rel_time(ts, now=None):
    """ts(초) -> '2시간 10분 전' 같은 표시 문자열."""
    if not ts:
        return ""
    now = now or time.time()
    d = max(0, int(now - ts))
    if d < 60:
        return "방금"
    m = d // 60
    if m < 60:
        return "%d분 전" % m
    h = m // 60
    if h < 24:
        return "%d시간 전" % h
    return "%d일 전" % (h // 24)


def _get_html(url, timeout, referer=None, user_agent=None):
    headers = {
        "User-Agent": user_agent or UPSTREAM_UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "ko-KR,ko;q=0.9",
    }
    if referer:
        headers["Referer"] = referer
    resp = requests.get(url, timeout=timeout, headers=headers)
    resp.raise_for_status()
    return resp.content.decode("utf-8", "replace") if resp.content else resp.text


def _get_issuelink_html(url, timeout, referer="https://www.issuelink.co.kr/community/filterview"):
    """이슈링크 HTML 을 모바일 UA 로 가져온다. 403 이면 보조 모바일 UA 로 한 번 더."""
    last = None
    for ua in (ISSUELINK_UA, ISSUELINK_UA_FALLBACK):
        try:
            return _get_html(url, timeout, referer=referer, user_agent=ua)
        except requests.HTTPError as exc:
            last = exc
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status not in (403, 429):
                raise
    raise last


def _item(code, title, url, comments=0, views=0, author="", ts=0, time_rel=""):
    return {
        "rank": 0,
        "site": code,
        "site_name": SITE_NAME.get(code, code),
        "title": (title or "")[:MAX_TITLE_LEN],
        "comments": int(comments or 0),
        "views": int(views or 0),
        "author": (author or "")[:MAX_AUTHOR_LEN],
        "time_rel": time_rel or "",
        "url": url,
        "ts": int(ts or 0),
    }


# ── 이슈링크 HTML 파싱 ─────────────────────────────────────────────────────
TR_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
RANK_RE = re.compile(
    r'<td[^>]*class="[^"]*\brank_bg\b[^"]*\bs_bg_([a-z0-9_]+)[^"]*"[^>]*>\s*(\d+)',
    re.S | re.I,
)
RANK_SMALL_RE = re.compile(r"<small>\s*([^<]*?)\s*</small>")
LINK_RE = re.compile(
    r"<span[^>]*class=\"title\"[^>]*>\s*<a[^>]*?href=['\"]([^'\"]+)['\"][^>]*>(.*?)</a>",
    re.S | re.I,
)
CMT_RE = re.compile(r"<small>\s*\[\s*([\d,]+)\s*\]\s*</small>\s*$", re.S)
DATE_RE = re.compile(
    r"<div[^>]*class=\"second_date\"[^>]*>\s*<span>\s*([^<]*?)\s*</span>\s*<span>\s*\(([^)]*)\)\s*</span>",
    re.S | re.I,
)
HIT_RE = re.compile(r"<span[^>]*class=\"hit\"[^>]*>\s*([^<]*?)\s*</span>", re.S | re.I)
NICK_RE = re.compile(r"<span[^>]*class=\"nick\"[^>]*>\s*<a[^>]*>(.*?)</a>", re.S | re.I)


def _fmt_rel(raw):
    """ '(2 시간, 33 분전)' -> '2시간 33분 전' """
    s = re.sub(r"\s+", " ", (raw or "").strip())
    if not s:
        return ""
    m = re.match(r"^(\d+)\s*시간\s*,\s*(\d+)\s*분\s*전$", s)
    if m:
        return "%s시간 %s분 전" % (m.group(1), m.group(2))
    m = re.match(r"^(\d+)\s*일\s*,\s*(\d+)\s*시간\s*전$", s)
    if m:
        return "%s일 %s시간 전" % (m.group(1), m.group(2))
    m = re.match(r"^(\d+)\s*(시간|분|일)\s*전$", s)
    if m:
        return "%s%s 전" % (m.group(1), m.group(2))
    return s


def _parse_ts(date_text):
    text = re.sub(r"\s+", " ", (date_text or "").strip())
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y.%m.%d %H:%M:%S"):
        try:
            return int(datetime.strptime(text, fmt).replace(tzinfo=KST).timestamp())
        except Exception:
            continue
    return 0


def _abs_url(href):
    href = html_lib.unescape(href or "").strip()
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return "https://www.issuelink.co.kr" + href
    if not href.startswith(("http://", "https://")):
        return "https://www.issuelink.co.kr/" + href.lstrip("./")
    return href


# ── 이슈링크 아웃링크 → 원문 직링크 해석 (Location 헤더) ───────────────────
# 이슈링크의 /community/go/{site}/{id} 는 303/307 + Location: <원문 URL> 로 답한다.
# 리다이렉트를 따라가지 않고(원문 사이트로 요청하지 않음) Location 만 읽어 원문 직링크로 바꿔 끼운다.
# 해외 러너에서 원문 사이트가 403/Cloudflare 로 막혀 있어도 사용자 링크는 원문이 된다.
ISSUELINK_HOST_RE = re.compile(r"(^|\.)issuelink\.co\.kr$", re.I)
_resolver_local = threading.local()


def is_issuelink_url(url):
    try:
        host = (urlsplit((url or "").strip()).hostname or "").lower()
    except Exception:
        return False
    return bool(ISSUELINK_HOST_RE.search(host))


def _resolve_session():
    session = getattr(_resolver_local, "session", None)
    if session is None:
        session = requests.Session()
        session.headers.update({
            "User-Agent": ISSUELINK_UA,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "ko-KR,ko;q=0.9",
        })
        _resolver_local.session = session
    return session


def resolve_issuelink_target(url):
    """이슈링크 아웃링크의 Location(원문 URL)을 읽는다. 실패하면 ("", 이유)."""
    session = _resolve_session()
    last_err = "no Location"
    for ua in (ISSUELINK_UA, ISSUELINK_UA_FALLBACK):
        session.headers["User-Agent"] = ua
        for method in ("HEAD", "GET"):
            try:
                resp = session.request(method, url, timeout=RESOLVE_TIMEOUT, allow_redirects=False)
            except Exception as exc:  # noqa: BLE001 - 한 건 실패를 기록하고 계속
                last_err = _err_text(exc)
                continue
            loc = (resp.headers.get("Location") or "").strip()
            if loc.startswith("//"):
                loc = "https:" + loc
            if resp.status_code in (301, 302, 303, 307, 308) and loc.startswith(("http://", "https://")):
                if not is_issuelink_url(loc):
                    return loc, ""
                last_err = "Location 이 이슈링크 내부"
            else:
                last_err = "HTTP %d" % resp.status_code
                if resp.status_code == 403:
                    break  # 보조 모바일 UA 로 한 번 더
    return "", last_err


def resolve_issuelink_links(items, prev_links):
    """이슈링크 항목의 url 을 원문 직링크로 바꾼다(직전 수집본 캐시를 먼저 사용).

    prev_links: {이슈링크 URL: 원문 URL} — 직전 data/posts.json 의 `il` 필드에서 복원.
    실패·시간 예산 초과 항목은 이슈링크 URL 을 그대로 둔다.
    """
    stats = {"candidates": 0, "cache": 0, "resolved": 0, "failed": 0, "kept": 0, "errors": []}
    todo = []
    for it in items or []:
        url = (it.get("url") or "").strip()
        if not is_issuelink_url(url):
            continue
        stats["candidates"] += 1
        cached = prev_links.get(url)
        if cached and not is_issuelink_url(cached):
            it["il"] = url
            it["url"] = cached
            stats["cache"] += 1
        else:
            todo.append(it)

    if todo:
        lock = threading.Lock()
        state = {"next": 0, "stop": False, "fail_streak": 0}
        deadline = time.time() + RESOLVE_BUDGET

        def worker():
            while True:
                with lock:
                    if state["stop"] or state["next"] >= len(todo):
                        return
                    it = todo[state["next"]]
                    state["next"] += 1
                if time.time() > deadline:
                    with lock:
                        state["stop"] = True
                    return
                loc, err = resolve_issuelink_target(it["url"])
                with lock:
                    if loc:
                        it["il"] = it["url"]
                        it["url"] = loc
                        stats["resolved"] += 1
                        state["fail_streak"] = 0
                    else:
                        stats["failed"] += 1
                        state["fail_streak"] += 1
                        if len(stats["errors"]) < 10:
                            stats["errors"].append("%s → %s" % (it["url"].rsplit("/", 1)[-1], err))
                        if state["fail_streak"] >= RESOLVE_FAIL_STREAK:
                            state["stop"] = True

        threads = [threading.Thread(target=worker, daemon=True)
                   for _ in range(min(RESOLVE_WORKERS, len(todo)))]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=max(1.0, deadline - time.time()) + RESOLVE_TIMEOUT + 2)

    for it in items or []:
        if is_issuelink_url(it.get("url") or ""):
            stats["kept"] += 1
    return stats


def parse_items(page):
    """이슈링크 골라보기 HTML 에서 글 목록을 뽑는다. 구조가 달라도 예외를 내지 않는다."""
    items = []
    seen = set()
    if not page:
        return items
    for m_tr in TR_RE.finditer(page):
        row = m_tr.group(1)
        m_rank = RANK_RE.search(row)
        if not m_rank:
            continue
        m_link = LINK_RE.search(row)
        if not m_link:
            continue

        site = m_rank.group(1).lower()
        rank = _int(m_rank.group(2))
        url = _abs_url(m_link.group(1))
        if not url.startswith("http") or url in seen:
            continue

        title_html = m_link.group(2)
        comments = 0
        m_cmt = CMT_RE.search(title_html)
        if m_cmt:
            comments = _int(m_cmt.group(1))
            title_html = title_html[: m_cmt.start()]
        title = _clean(title_html)[:MAX_TITLE_LEN]
        if not title:
            continue

        # 순위 칸 안의 <small>약칭</small>
        first_cell_end = row.find("</td>")
        head = row[:first_cell_end] if first_cell_end > 0 else row[:400]
        m_nm = RANK_SMALL_RE.search(head)
        site_name = (_clean(m_nm.group(1)) if m_nm else "") or SITE_NAME.get(site, site)
        site_name = site_name[:12]

        m_date = DATE_RE.search(row)
        date_str = m_date.group(1) if m_date else ""
        time_rel = _fmt_rel(m_date.group(2)) if m_date else ""
        ts = _parse_ts(date_str)

        m_hit = HIT_RE.search(row)
        views = _int(m_hit.group(1)) if m_hit else 0

        m_nick = NICK_RE.search(row)
        author = _clean(m_nick.group(1))[:MAX_AUTHOR_LEN] if m_nick else ""

        seen.add(url)
        items.append(
            {
                "rank": rank,
                "site": site,
                "site_name": site_name,
                "title": title,
                "comments": comments,
                "views": views,
                "author": author,
                "time_rel": time_rel,
                "url": url,
                "ts": ts,
            }
        )
    return items


# ── 새 커뮤니티 파서 ───────────────────────────────────────────────────────
DC_URL = "https://gall.dcinside.com/board/lists/?id=dcbest"
# 대체 경로: www.dcinside.com 첫 화면의 '실시간 베스트' 가 쓰는 공개 JSON(AJAX).
# 2026-12-30 09:00 KST 부터 gall.dcinside.com 이 Cloudflare 챌린지(403 'Just a moment...')로
# 막혀 www 쪽 JSON 으로 수집한다. 페이지당 카드 4 + 행 24 = 28건, page=1 이 가장 최신.
DC_WWW_URL = "https://www.dcinside.com/main/realtime_best_page"
DC_WWW_PAGES = 2
DC_WWW_HEADERS = {
    "User-Agent": UPSTREAM_UA,
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "ko-KR,ko;q=0.9",
    "Referer": "https://www.dcinside.com/",
    "X-Requested-With": "XMLHttpRequest",
}
DC_ROW_RE = re.compile(
    r'<tr[^>]*class="[^"]*\bus-post\b[^"]*"[^>]*>(.*?)</tr>', re.S | re.I
)
DC_TIT_RE = re.compile(r'<td[^>]*class="gall_tit[^"]*"[^>]*>(.*?)</td>', re.S | re.I)
DC_A_RE = re.compile(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
DC_REPLY_RE = re.compile(r'<span[^>]*class="reply_num"[^>]*>\s*\[\s*([\d,]+)')
DC_NICK_RE = re.compile(r'data-nick="([^"]*)"')
DC_DATE_RE = re.compile(r'<td[^>]*class="gall_date"[^>]*title="([^"]+)"')
DC_VIEW_RE = re.compile(r'<td[^>]*class="gall_count"[^>]*>\s*([^<]*)</td>')
DC_REC_RE = re.compile(r'<td[^>]*class="gall_recommend"[^>]*>\s*([^<]*)</td>')


def _dc_www_ts(raw, now):
    """www JSON 의 conv_copy_date('10:21' / '12-29') → KST epoch 초."""
    s = (raw or "").strip()
    kst_now = datetime.fromtimestamp(now, KST)
    m = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if m:
        try:
            dt = kst_now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
            if dt.timestamp() > now + 300:  # 자정 직후엔 어제 시각
                dt -= timedelta(days=1)
            return int(dt.timestamp())
        except Exception:
            return 0
    m = re.match(r"^(\d{1,2})-(\d{1,2})$", s)
    if m:
        try:
            dt = datetime(kst_now.year, int(m.group(1)), int(m.group(2)), tzinfo=KST)
            if dt > kst_now:
                dt = dt.replace(year=dt.year - 1)
            return int(dt.timestamp())
        except Exception:
            return 0
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        try:
            return int(datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=KST).timestamp())
        except Exception:
            return 0
    return 0


def _fetch_dcinside_www(now):
    """www.dcinside.com 실시간 베스트 JSON → 디시 글 목록."""
    def one(page_no):
        resp = requests.get(
            DC_WWW_URL,
            params={"page": page_no, "_dcbest": 10},
            timeout=SITE_TIMEOUT,
            headers=DC_WWW_HEADERS,
        )
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            return []
        return (data.get("cards") or []) + (data.get("items") or [])

    entries = []
    last_err = None
    with ThreadPoolExecutor(max_workers=DC_WWW_PAGES) as pool:
        futs = [pool.submit(one, n) for n in range(1, DC_WWW_PAGES + 1)]
        for f in futs:
            try:
                entries.extend(f.result() or [])
            except Exception as exc:  # noqa: BLE001 - 한 페이지 실패는 다른 페이지로 계속
                last_err = exc
    if not entries and last_err is not None:
        raise last_err
    items = []
    seen = set()
    for x in entries:
        no = str(x.get("no") or "").strip()
        subject = _clean(x.get("subject") or "")
        if not no or not subject or no in seen:
            continue
        seen.add(no)
        gall = _clean(x.get("gall_name") or "")
        title = ("[%s] %s" % (gall, subject)) if gall else subject
        ts = _dc_www_ts(x.get("conv_copy_date"), now)
        items.append(
            _item(
                "dcinside",
                title,
                "https://gall.dcinside.com/board/view/?id=dcbest&no=" + no,
                comments=_num(x.get("total_comment")),
                views=_num(x.get("hit")),
                author="",
                ts=ts,
                time_rel=_rel_time(ts, now),
            )
        )
    return items


def _fetch_dcinside_gall(now):
    """디시인사이드 실시간 베스트 — 갤러리 목록 HTML(Cloudflare 차단 시 403)."""
    page = _get_html(DC_URL, SITE_TIMEOUT, referer="https://gall.dcinside.com/")
    items = []
    for row in DC_ROW_RE.findall(page):
        m_tit = DC_TIT_RE.search(row)
        if not m_tit:
            continue
        cell = m_tit.group(1)
        m_a = DC_A_RE.search(cell)
        if not m_a:
            continue
        href = html_lib.unescape(m_a.group(1)).strip()
        title = _clean(m_a.group(2))
        if not title or "/board/view/" not in href:
            continue
        if href.startswith("//"):
            url = "https:" + href
        elif href.startswith("/"):
            url = "https://gall.dcinside.com" + href
        else:
            url = href

        m_cmt = DC_REPLY_RE.search(cell)
        m_nick = DC_NICK_RE.search(row)
        m_date = DC_DATE_RE.search(row)
        ts = 0
        if m_date:
            try:
                ts = int(
                    datetime.strptime(m_date.group(1).strip(), "%Y-%m-%d %H:%M:%S")
                    .replace(tzinfo=KST)
                    .timestamp()
                )
            except Exception:
                ts = 0
        m_view = DC_VIEW_RE.search(row)
        items.append(
            _item(
                "dcinside",
                title,
                url,
                comments=_int(m_cmt.group(1)) if m_cmt else 0,
                views=_int(m_view.group(1)) if m_view else 0,
                author=_clean(m_nick.group(1)) if m_nick else "",
                ts=ts,
                time_rel=_rel_time(ts, now),
            )
        )
    return items


def fetch_dcinside(now):
    """디시인사이드 실시간 베스트 (로그인 없이 공개).

    1순위 gall.dcinside.com 목록 HTML, 비면/막히면(403 Cloudflare 챌린지) www.dcinside.com JSON.
    """
    gall_err = None
    try:
        items = _fetch_dcinside_gall(now)
        if items:
            return items
        gall_err = "empty result"
    except Exception as exc:  # noqa: BLE001 - www 경로로 폴백
        gall_err = exc
    try:
        items = _fetch_dcinside_www(now)
        if items:
            return items
    except Exception as exc:  # noqa: BLE001 - 두 경로 모두 실패 시 원인 병기
        raise RuntimeError("gall: %s / www: %s" % (_err_text(gall_err), _err_text(exc)))
    raise RuntimeError("gall: %s / www: empty result" % _err_text(gall_err))


PANN_URL = "https://pann.nate.com/talk/ranking"
PANN_LIST_RE = re.compile(
    r'<ul[^>]*class="[^"]*\bpost_wrap\b[^"]*"[^>]*>(.*?)</ul>', re.S | re.I
)
PANN_LI_RE = re.compile(r"<li[^>]*>(.*?)</li>", re.S | re.I)
PANN_RANK_RE = re.compile(r'class="no\d*"[^>]*>\s*<span>\s*(\d+)')
PANN_TITLE_RE = re.compile(
    r'<h2>\s*<a[^>]*href="(/talk/\d+)"([^>]*)>(.*?)</a>', re.S | re.I
)
PANN_TATTR_RE = re.compile(r'title="([^"]*)"')
PANN_CMT_RE = re.compile(r'class="reple-num"[^>]*>\s*\(?\s*([\d,]+)')
PANN_CNT_RE = re.compile(r'class="count"[^>]*>\s*조회\s*([\d,]+)')
PANN_RCM_RE = re.compile(r'class="rcm"[^>]*>\s*추천\s*([\d,]+)')


def fetch_pann(now):
    """네이트판 '톡커들의 선택' 랭킹. 목록에 작성 시각이 없어 일간 랭킹(ts=0)으로 둔다."""
    page = _get_html(PANN_URL, SITE_TIMEOUT, referer="https://pann.nate.com/")
    m_list = PANN_LIST_RE.search(page)
    block = m_list.group(1) if m_list else ""
    items = []
    for li in PANN_LI_RE.findall(block):
        m_t = PANN_TITLE_RE.search(li)
        if not m_t:
            continue
        href = html_lib.unescape(m_t.group(1)).strip()
        m_attr = PANN_TATTR_RE.search(m_t.group(2) or "")
        title = (
            _clean(html_lib.unescape(m_attr.group(1))) if m_attr else _clean(m_t.group(3))
        )
        if not title:
            continue
        m_cmt = PANN_CMT_RE.search(li)
        m_cnt = PANN_CNT_RE.search(li)
        items.append(
            _item(
                "pann",
                title,
                "https://pann.nate.com" + href,
                comments=_int(m_cmt.group(1)) if m_cmt else 0,
                views=_int(m_cnt.group(1)) if m_cnt else 0,
                ts=0,
                time_rel="일간 랭킹",
            )
        )
    return items


DOGDRIP_URL = "https://www.dogdrip.net/index.php?mid=dogdrip&sort_index=popular"
DOG_ROW_RE = re.compile(
    r'<li[^>]*class="[^"]*\bwebzine\b[^"]*"[^>]*>(.*?)</li>', re.S | re.I
)
DOG_A_RE = re.compile(
    r'<a[^>]*href="([^"]+)"[^>]*class="[^"]*title-link[^"]*"[^>]*>(.*?)</a>',
    re.S | re.I,
)
DOG_CMT_RE = re.compile(
    r'</a>\s*<span[^>]*class="[^"]*text-primary[^"]*"[^>]*>\s*([\d,]+)\s*</span>',
    re.S | re.I,
)
DOG_TIME_RE = re.compile(r'fa-clock[^>]*>\s*</i>\s*([^<]+?)\s*</span>', re.S | re.I)
DOG_NICK_RE = re.compile(
    r'<a[^>]*class="[^"]*member_\d+[^"]*"[^>]*>(.*?)</a>', re.S | re.I
)
REL_TIME_RE = re.compile(r"(\d+)\s*(초|분|시간|일)\s*전")


def _rel_text_to_ts(text, now):
    m = REL_TIME_RE.search(text or "")
    if not m:
        if "방금" in (text or ""):
            return int(now)
        return 0
    n = int(m.group(1))
    unit = m.group(2)
    mul = {"초": 1, "분": 60, "시간": 3600, "일": 86400}.get(unit, 60)
    return int(now - n * mul)


def fetch_dogdrip(now):
    """개드립 인기글 (조회수는 목록에 없어 0)."""
    page = _get_html(DOGDRIP_URL, SITE_TIMEOUT, referer="https://www.dogdrip.net/")
    items = []
    for row in DOG_ROW_RE.findall(page):
        m_a = DOG_A_RE.search(row)
        if not m_a:
            continue
        href = html_lib.unescape(m_a.group(1)).strip()
        title = _clean(m_a.group(2))
        if not title:
            continue
        if href.startswith("//"):
            url = "https:" + href
        elif href.startswith("/"):
            url = "https://www.dogdrip.net" + href
        else:
            url = href
        m_cmt = DOG_CMT_RE.search(row)
        m_time = DOG_TIME_RE.search(row)
        ts = _rel_text_to_ts(m_time.group(1), now) if m_time else 0
        m_nick = DOG_NICK_RE.search(row)
        author = _clean(m_nick.group(1)) if m_nick else ""
        if author == "회원정보보기":
            author = ""
        items.append(
            _item(
                "dogdrip",
                title,
                url,
                comments=_int(m_cmt.group(1)) if m_cmt else 0,
                views=0,
                author=author,
                ts=ts,
                time_rel=_rel_time(ts, now),
            )
        )
    return items


SHORT_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
SHORT_MD_RE = re.compile(r"^(\d{1,2})[.\-/](\d{1,2})$")
SHORT_YMD_RE = re.compile(r"^(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})$")


def _parse_short_date(text, now):
    """목록의 짧은 시각 표기('15:38' · '12-24' · '2026.12.22') → epoch(KST). 못 읽으면 0.

    - 'HH:MM' 은 오늘 시각으로 보고, 지금보다 미래(자정 직후의 어제 글)면 하루 앞으로 당긴다.
    - 'MM-DD' 는 올해 날짜로 보고, 지금보다 하루 넘게 미래면 작년으로 본다.
    """
    t = (text or "").strip()
    if not t:
        return 0
    now_dt = datetime.fromtimestamp(now, KST)
    m = SHORT_TIME_RE.match(t)
    if m:
        dt = now_dt.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        if dt.timestamp() > now + 120:
            dt -= timedelta(days=1)
        return int(dt.timestamp())
    m = SHORT_MD_RE.match(t)
    if m:
        try:
            dt = datetime(now_dt.year, int(m.group(1)), int(m.group(2)), tzinfo=KST)
        except Exception:
            return 0
        if dt.timestamp() > now + 86400:
            try:
                dt = dt.replace(year=now_dt.year - 1)
            except Exception:
                return 0
        return int(dt.timestamp())
    m = SHORT_YMD_RE.match(t)
    if m:
        try:
            return int(datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=KST).timestamp())
        except Exception:
            return 0
    return 0


# ── 가생이닷컴 (메인 페이지 '실시간 베스트' 위젯) ───────────────────────────
GASENGI_URL = "https://www.gasengi.com/"
GASENGI_H3_RE = re.compile(r"<h3[^>]*>\s*실시간\s*베스트\s*</h3>")
GASENGI_LI_RE = re.compile(r'<li class="list-group-item d-flex">(.*?)</li>', re.S | re.I)
GASENGI_A_RE = re.compile(
    r'<a href="([^"]*board\.php\?[^"]*wr_id=\d+[^"]*)"[^>]*class="[^"]*flex-grow-1[^"]*"[^>]*>(.*?)</a>',
    re.S | re.I,
)
GASENGI_CMT_RE = re.compile(r'badge rounded-pill text-bg-danger">\s*([\d,]+)\s*<')
GASENGI_TIME_RE = re.compile(r'small text-secondary">\s*([^<]+?)\s*<')
GASENGI_SPAN_RE = re.compile(r'<span[^>]*class="[^"]*(?:badge|text-secondary)[^"]*"[^>]*>.*?</span>', re.S | re.I)


def fetch_gasengi(now):
    """가생이닷컴 실시간 베스트 (메인 페이지 위젯, 원문 직링크)."""
    page = _get_html(GASENGI_URL, SITE_TIMEOUT, referer="https://www.gasengi.com/")
    m_h3 = GASENGI_H3_RE.search(page)
    if not m_h3:
        return []
    block = page[m_h3.end():]
    nxt = block.find("<h3")
    if nxt > 0:
        block = block[:nxt]
    items = []
    for li in GASENGI_LI_RE.findall(block):
        m_a = GASENGI_A_RE.search(li)
        if not m_a:
            continue
        url = html_lib.unescape(m_a.group(1)).strip()
        inner = m_a.group(2)
        title = _clean(GASENGI_SPAN_RE.sub(" ", inner))
        if not url.startswith("http") or not title:
            continue
        m_cmt = GASENGI_CMT_RE.search(inner)
        m_time = GASENGI_TIME_RE.search(inner)
        ts = _rel_text_to_ts(m_time.group(1), now) if m_time else 0
        items.append(
            _item(
                "gasengi",
                title,
                url,
                comments=_int(m_cmt.group(1)) if m_cmt else 0,
                ts=ts,
                time_rel=_rel_time(ts, now) if ts else (m_time.group(1) if m_time else ""),
            )
        )
    return items


# ── 딜바다 (국내핫딜·해외핫딜 게시판) ──────────────────────────────────────
DEALBADA_BOARDS = (
    "https://www.dealbada.com/bbs/board.php?bo_table=deal_domestic",
    "https://www.dealbada.com/bbs/board.php?bo_table=deal_oversea",
)
DEALBADA_ROW_RE = re.compile(r'<tr class="(?!bo_notice)[^"]*">(.*?)</tr>', re.S | re.I)
DEALBADA_SUB_RE = re.compile(r'<td class="td_subject">(.*?)</td>', re.S | re.I)
DEALBADA_A_RE = re.compile(
    r'<a href="([^"]*board\.php\?bo_table=[a-z_]+&amp;wr_id=\d+[^"]*)"[^>]*>(.*?)</a>',
    re.S | re.I,
)
DEALBADA_DATE_RE = re.compile(r'<td class="td_date">\s*([^<]+?)\s*</td>', re.S | re.I)
DEALBADA_VIEW_RE = re.compile(
    r'<td class="td_date">.*?</td>\s*<td class="td_num">\s*([\d,]+)\s*</td>', re.S | re.I
)
DEALBADA_CMT_RE = re.compile(r'class="cnt_cmt">\s*([\d,]+)\s*<')
DEALBADA_SPAN_RE = re.compile(r"<span[^>]*>.*?</span>", re.S | re.I)


def fetch_dealbada(now):
    """딜바다 국내핫딜·해외핫딜 게시판 (실시간 핫딜 글, 원문 직링크)."""
    items = []
    for board_url in DEALBADA_BOARDS:
        page = _get_html(board_url, SITE_TIMEOUT, referer="https://www.dealbada.com/")
        for row in DEALBADA_ROW_RE.findall(page):
            m_sub = DEALBADA_SUB_RE.search(row)
            if not m_sub:
                continue
            m_a = DEALBADA_A_RE.search(m_sub.group(1))
            if not m_a:
                continue
            href = html_lib.unescape(m_a.group(1)).strip()
            if href.startswith("//"):
                href = "https:" + href
            elif href.startswith("/"):
                href = "https://www.dealbada.com" + href
            title = _clean(DEALBADA_SPAN_RE.sub(" ", m_a.group(2)))
            if not href.startswith("http") or not title:
                continue
            m_date = DEALBADA_DATE_RE.search(row)
            m_view = DEALBADA_VIEW_RE.search(row)
            m_cmt = DEALBADA_CMT_RE.search(m_sub.group(1))
            ts = _parse_short_date(m_date.group(1), now) if m_date else 0
            items.append(
                _item(
                    "dealbada",
                    title,
                    href,
                    comments=_int(m_cmt.group(1)) if m_cmt else 0,
                    views=_int(m_view.group(1)) if m_view else 0,
                    ts=ts,
                    time_rel=_rel_time(ts, now),
                )
            )
    return items


# ── 디미토리 (이슈/유머 게시판) ────────────────────────────────────────────
DMITORY_URL = "https://www.dmitory.com/issue"
DMITORY_TR_RE = re.compile(r"<tr>(.*?)</tr>", re.S | re.I)
DMITORY_TITLE_RE = re.compile(r'<td class="title">(.*?)</td>', re.S | re.I)
DMITORY_A_RE = re.compile(
    r'<a href="(https://www\.dmitory\.com/issue/\d+)"[^>]*>(.*?)</a>', re.S | re.I
)
DMITORY_CMT_RE = re.compile(r'class="replyNum"[^>]*>\s*([\d,]+)\s*<')
DMITORY_TIME_RE = re.compile(r'<td class="time"[^>]*>\s*([^<]+?)\s*<', re.S | re.I)
DMITORY_VIEW_RE = re.compile(r'<td class="m_no">\s*([\d,]+)\s*<', re.S | re.I)


def fetch_dmitory(now):
    """디미토리 '이슈/유머' 게시판 (실시간 이슈·유머 글, 원문 직링크)."""
    page = _get_html(DMITORY_URL, SITE_TIMEOUT, referer="https://www.dmitory.com/")
    items = []
    for row in DMITORY_TR_RE.findall(page):
        m_td = DMITORY_TITLE_RE.search(row)
        if not m_td:
            continue
        m_a = DMITORY_A_RE.search(m_td.group(1))
        if not m_a:
            continue
        title = _clean(m_a.group(2))
        if not title:
            continue
        m_cmt = DMITORY_CMT_RE.search(m_td.group(1))
        m_time = DMITORY_TIME_RE.search(row)
        m_view = DMITORY_VIEW_RE.search(row)
        ts = _parse_short_date(m_time.group(1), now) if m_time else 0
        items.append(
            _item(
                "dmitory",
                title,
                m_a.group(1),
                comments=_int(m_cmt.group(1)) if m_cmt else 0,
                views=_int(m_view.group(1)) if m_view else 0,
                ts=ts,
                time_rel=_rel_time(ts, now),
            )
        )
    return items


# ── 해연갤 (전체 개념글 모아보기) ──────────────────────────────────────────
HYGALL_URL = "https://hygall.com/?mid=ex_all&best=10"
HYGALL_PAGES = (1, 2)
HYGALL_ROW_RE = re.compile(r'<tr class="docList[^"]*"[^>]*>(.*?)</tr>', re.S | re.I)
HYGALL_A_RE = re.compile(r'<a class="exJsHotTrackA" href="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
HYGALL_CMT_RE = re.compile(r'<span class="replies"[^>]*>\s*\[([\d,]+)\]\s*</span>')
HYGALL_NICK_RE = re.compile(r'<td class="nick_name">\s*([^<]*?)\s*</td>', re.S | re.I)
HYGALL_TIME_RE = re.compile(r'<td class="regdate">\s*([^<]+?)\s*</td>', re.S | re.I)
HYGALL_VIEW_RE = re.compile(r'<td class="readed_count">\s*([\d,]+)\s*</td>', re.S | re.I)


def fetch_hygall(now):
    """해연갤 전체 개념글 (실시간 인기글, 원문 직링크)."""
    items = []
    seen = set()
    for page_no in HYGALL_PAGES:
        url = HYGALL_URL + (("&page=%d" % page_no) if page_no > 1 else "")
        page = _get_html(url, SITE_TIMEOUT, referer="https://hygall.com/")
        for row in HYGALL_ROW_RE.findall(page):
            m_a = HYGALL_A_RE.search(row)
            if not m_a:
                continue
            href = html_lib.unescape(m_a.group(1)).strip()
            title = _clean(m_a.group(2))
            if not title or not href.startswith("http") or href in seen:
                continue
            seen.add(href)
            m_cmt = HYGALL_CMT_RE.search(row)
            m_nick = HYGALL_NICK_RE.search(row)
            m_time = HYGALL_TIME_RE.search(row)
            m_view = HYGALL_VIEW_RE.search(row)
            ts = _parse_short_date(m_time.group(1), now) if m_time else 0
            items.append(
                _item(
                    "hygall",
                    title,
                    href,
                    comments=_int(m_cmt.group(1)) if m_cmt else 0,
                    views=_int(m_view.group(1)) if m_view else 0,
                    author=_clean(m_nick.group(1)) if m_nick else "",
                    ts=ts,
                    time_rel=_rel_time(ts, now),
                )
            )
    return items


# 코드, 화면 이름, 수집 함수 — ThreadPoolExecutor 로 병렬 조회
EXT_SITES = [
    ("pann", "네이트판", fetch_pann),
    ("dogdrip", "개드립", fetch_dogdrip),
    ("dcinside", "디시", fetch_dcinside),
    ("gasengi", "가생이", fetch_gasengi),
    ("dealbada", "딜바다", fetch_dealbada),
    ("dmitory", "디미토리", fetch_dmitory),
    ("hygall", "해연갤", fetch_hygall),
]




# ── 이슈링크 조회 ──────────────────────────────────────────────────────────
def fetch_issuelink_page(page_no, exclude, hours, sort):
    slug = ",".join(exclude) if exclude else "none"
    url = FILTER_URL.format(exclude=slug, hours=hours, sort=sort)
    if page_no and page_no > 1:
        url = url + "/%d" % page_no
    page = _get_issuelink_html(url, ISSUELINK_TIMEOUT)
    return parse_items(page)


def fetch_issuelink(exclude, hours, sort):
    """1페이지(1~100위) + 2페이지(101~200위)를 동시에 불러 합친다."""
    futs = {}
    pages = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for n in (1, 2):
            futs[n] = pool.submit(fetch_issuelink_page, n, exclude, hours, sort)
        done, _ = wait(list(futs.values()), timeout=ISSUELINK_TIMEOUT + 0.4)
    for n, f in futs.items():
        if f in done:
            try:
                pages[n] = f.result() or []
            except Exception:
                pages[n] = []
        else:
            pages[n] = []
    p1 = pages.get(1) or []
    p2 = pages.get(2) or []
    if not p1:
        return p2
    if len(p1) >= 90:
        seen = {it["url"] for it in p1}
        for it in p2:
            if it["url"] not in seen:
                p1.append(it)
                seen.add(it["url"])
    return p1




def _num(v):
    try:
        return int(v or 0)
    except Exception:
        return 0


def _merge(il_items, ext_lists, exclude, hours, sort, now):
    """이슈링크 15곳 + 새 사이트들을 시간 창으로 거르고, 정렬별 점수로 섞은 뒤 순위를 다시 매긴다."""
    cutoff = now - hours * 3600
    groups = {}
    order_codes = []

    def add(code, it):
        if code not in groups:
            groups[code] = []
            order_codes.append(code)
        groups[code].append(it)

    for it in il_items or []:
        code = (it.get("site") or "").lower()
        if code not in ISSUELINK_SET or code in exclude:
            continue
        ts = _num(it.get("ts"))
        if ts > 0 and ts < cutoff:
            continue
        if ts <= 0 and hours == 1:
            continue
        add(code, it)

    for code, _name, _fn in EXT_SITES:
        if code in exclude:
            continue
        for it in ext_lists.get(code) or []:
            ts = _num(it.get("ts"))
            if ts > 0 and ts < cutoff:
                continue
            if ts <= 0 and hours == 1:  # 시각 없는 일간 랭킹(네이트판)은 1시간 보기에서 뺀다
                continue
            add(code, it)

    scored = []
    if sort == "adj":
        # 각 커뮤니티 안의 순위(1위→)를 점수로 바꿔 여러 커뮤니티가 번갈아 섞이게 한다
        for code in order_codes:
            for idx, it in enumerate(groups[code]):
                score = 1.0 / (1.0 + idx)
                scored.append((score, it))
        scored.sort(
            key=lambda p: (
                -p[0],
                -(_num(p[1].get("views")) + 3 * _num(p[1].get("comments"))),
                -_num(p[1].get("ts")),
            )
        )
    elif sort in ("read", "comment"):
        field = "views" if sort == "read" else "comments"
        other = "comments" if sort == "read" else "views"
        for code in order_codes:
            lst = groups[code]
            mx = max([_num(it.get(field)) for it in lst] or [0])
            for idx, it in enumerate(lst):
                val = _num(it.get(field))
                score = (val / float(mx)) if mx > 0 else 0.0
                scored.append((score, it))
        scored.sort(
            key=lambda p: (
                -p[0],
                -_num(p[1].get(field)),
                -_num(p[1].get(other)),
                -_num(p[1].get("ts")),
            )
        )
    else:  # time
        for code in order_codes:
            for it in groups[code]:
                scored.append((0.0, it))
        scored.sort(
            key=lambda p: (
                0 if _num(p[1].get("ts")) > 0 else 1,
                -_num(p[1].get("ts")),
            )
        )

    out = []
    for i, (_score, it) in enumerate(scored):
        it = dict(it)
        it["rank"] = i + 1
        out.append(it)
    return out


def shape(items, q, limit):
    """검색어 필터를 적용하고 limit 까지 자른다."""
    out = items
    if q:
        tokens = [t.lower() for t in q.split(" ") if t]
        if tokens:
            def hit(it):
                hay = (it.get("title", "") + " " + it.get("author", "")).lower()
                return all(t in hay for t in tokens)
            out = [it for it in out if hit(it)]
    return out[:limit], len(out)




# ── 수집 ────────────────────────────────────────────────────────────────────
def _err_text(exc):
    return ("%s: %s" % (type(exc).__name__, exc))[:200]


def fetch_issuelink_all():
    """이슈링크 골라보기(모든 15개 커뮤니티 포함)를 시간 창마다 1·2페이지(최대 200위) 수집.

    같은 글이 여러 창에 나오면 가장 높은 순위(가장 작은 rank)를 남긴다.
    """
    def one(hours, page_no):
        url = FILTER_URL.format(exclude="none", hours=hours, sort="adj")
        if page_no > 1:
            url = url + "/%d" % page_no
        last = None
        for attempt in range(RETRIES + 1):
            try:
                page = _get_issuelink_html(url, ISSUELINK_TIMEOUT)
                return hours, page_no, parse_items(page), ""
            except Exception as exc:  # noqa: BLE001 - 사이트별 실패를 기록하고 계속
                last = exc
                if attempt < RETRIES:
                    time.sleep(1.5 + attempt)
        return hours, page_no, None, _err_text(last)

    jobs = [(h, p) for h in ISSUELINK_WINDOWS for p in ISSUELINK_PAGES]
    pages = {}
    errors = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(one, h, p) for h, p in jobs]
        for fut in as_completed(futs):
            h, p, items, err = fut.result()
            if items is None:
                errors.append("hours=%dh page=%d: %s" % (h, p, err))
            else:
                pages[(h, p)] = items

    merged = {}
    window_counts = {}
    ok_windows = 0
    for h in ISSUELINK_WINDOWS:
        p1 = pages.get((h, 1))
        p2 = pages.get((h, 2))
        if p1 is None and p2 is None:
            window_counts[str(h)] = 0
            continue
        ok_windows += 1
        page_items = []
        if p1:
            page_items.extend(p1)
        if p2 and (not p1 or len(p1) >= 90):
            seen_p = {it["url"] for it in page_items}
            for it in p2:
                if it["url"] not in seen_p:
                    page_items.append(it)
                    seen_p.add(it["url"])
        window_counts[str(h)] = len(page_items)
        for it in page_items:
            key = it["url"]
            prev = merged.get(key)
            if prev is None:
                merged[key] = it
                continue
            if it.get("rank") and (not prev.get("rank") or it["rank"] < prev["rank"]):
                prev["rank"] = it["rank"]
            for field in ("title", "author", "site_name", "time_rel"):
                if not prev.get(field) and it.get(field):
                    prev[field] = it[field]
            for field in ("comments", "views", "ts"):
                if not prev.get(field) and it.get(field):
                    prev[field] = it[field]

    items = list(merged.values())
    meta = {
        "ok": ok_windows > 0 and bool(items),
        "ok_windows": ok_windows,
        "windows": window_counts,
        "unique_items": len(items),
        "errors": errors[:12],
    }
    return items, meta


def fetch_ext_site(code, fn, now):
    """직접 파서 한 곳. 실패해도 예외를 밖으로 던지지 않고 (items, error) 로 돌려준다."""
    last = None
    for attempt in range(RETRIES + 1):
        try:
            items = fn(now) or []
            if items:
                for idx, it in enumerate(items, 1):
                    it["rank"] = idx
                return items, ""
            last = ValueError("empty result")
        except Exception as exc:  # noqa: BLE001 - 사이트별 실패를 기록하고 계속
            last = exc
        if attempt < RETRIES:
            time.sleep(1.5 + attempt)
    return None, _err_text(last)


def load_prev_items():
    """직전 data/posts.json 의 url 집합을 읽는다. 없거나 깨져 있으면 빈 dict."""
    try:
        with open(OUT_PATH, encoding="utf-8") as f:
            data = json.load(f)
        prev = {}
        for it in data.get("items") or []:
            url = (it.get("url") or "").strip()
            if url:
                prev[url] = it
        return prev
    except Exception:
        return {}


def load_prev_links():
    """직전 data/posts.json 의 `il`(이슈링크 URL) → `url`(원문 직링크) 캐시를 복원한다.

    GitHub Actions 잡은 매번 새 체크아웃이지만 data/posts.json 이 커밋되어 있어
    이미 해석한 링크를 다시 요청하지 않고 재사용할 수 있다.
    """
    links = {}
    try:
        with open(OUT_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return links
    for it in data.get("items") or []:
        il = (it.get("il") or "").strip()
        url = (it.get("url") or "").strip()
        if il and url and il != url and is_issuelink_url(il) and not is_issuelink_url(url):
            links[il] = url
    return links


def _norm_item(it):
    url = (it.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return None
    out = {
        "rank": _num(it.get("rank")),
        "site": (it.get("site") or "").strip().lower(),
        "site_name": (it.get("site_name") or "").strip()[:12],
        "title": (it.get("title") or "").strip()[:MAX_TITLE_LEN],
        "comments": _num(it.get("comments")),
        "views": _num(it.get("views")),
        "author": (it.get("author") or "").strip()[:MAX_AUTHOR_LEN],
        "time_rel": (it.get("time_rel") or "").strip()[:20],
        "url": url,
        "ts": _num(it.get("ts")),
    }
    il = (it.get("il") or "").strip()
    if il and il != url and is_issuelink_url(il) and not is_issuelink_url(url):
        out["il"] = il  # 원문 직링크를 다음 회차 캐시로 재사용하기 위한 이슈링크 URL
    return out


# ── 실시간 주요·인기 뉴스 TOP 5 (Google 뉴스 주요 뉴스 → 실패 시 직전 정상 Google 뉴스 유지 → 최초 실행만 연합뉴스 폴백) ──
NEWS_OUT_PATH = os.path.join(ROOT, "data", "summary.json")
NEWS_PREV_POSTS_PATH = OUT_PATH   # 직전 data/posts.json 의 news 가 직전 정상 결과의 기준점
GNEWS_SOURCE = "Google 뉴스 주요 뉴스(KR)"
YNA_SOURCE = "연합뉴스 이 시각 많이 본 뉴스"
NEWS_MAX = 5
NEWS_TIMEOUT = 10
NEWS_VERIFY_TIMEOUT = 6

# 1순위: 연합뉴스 '이 시각 많이 본 뉴스' — 실제 조회수 기반 실시간 순위, 기사 원문 직링크.
#   페이지(https://www.yna.co.kr/theme/mostviewed/index)가 쓰는 공개 JSON API 를 그대로 읽는다.
#   (네이버 랭킹뉴스는 '언론사별' 랭킹만 남아 전국 TOP 5 가 없고, 다음 랭킹은 404, 네이트는 해외에서 타임아웃)
YNA_MOSTVIEW_API = (
    "https://cf-api.pfrt.yna.co.kr/awp/v1/recommend/news/mostview"
    "?offset=0&limit={limit}&section=%EB%A9%94%EC%9D%B8&schema=CDP"
)
YNA_VIEW_URL = "https://www.yna.co.kr/view/{cid}"

# 2순위(폴백): Google 뉴스 한국 '주요 뉴스' RSS — 조회수 랭킹이 아닌 편집 알고리즘 순.
#   링크가 news.google.com 경유라서 batchexecute 로 언론사 원문 직링크를 풀어 쓴다.
GNEWS_RSS_URL = "https://news.google.com/rss?hl=ko&gl=KR&ceid=KR:ko"
GNEWS_ARTICLE_URL = "https://news.google.com/rss/articles/{aid}?hl=ko&gl=KR&ceid=KR:ko"
GNEWS_DECODE_URL = "https://news.google.com/_/DotsSplashUi/data/batchexecute?rpcids=Fbv4je"
GNEWS_MAX_SCAN = 24      # 원문 직링크를 풀어 볼 최대 후보 수(후보 1건당 2~3요청)
GNEWS_BUDGET = 90        # 초: Google 뉴스 후보 해석 전체 시간 예산(10분 잡 타임아웃 안에 넉넉히)

# 머리기사에서 뺄 정형 코너(포토·그래픽·연재 인터뷰·시각 헤드라인·마켓시황 등)
NEWS_SKIP_RE = re.compile(
    r"^\s*\[(포토|그래픽|영상|사진|표|부고|인사|동향|게시판|일지|신년인터뷰|특징주|카툰|만평|모퉁이|글로벌 마켓시황)\]"
    r"|^\[[^\]]*시각 헤드라인\]"
)


def _write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp_path, path)


def _rss_ts(text):
    text = (text or "").strip()
    if not text:
        return 0
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except Exception:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(text, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=KST)
            return int(dt.timestamp())
        except Exception:
            continue
    return 0


def _iso_ts(text):
    """'2026-12-28T06:01:01+09:00' 같은 ISO 시각 → epoch 초."""
    text = (text or "").strip()
    if not text:
        return 0
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return int(dt.timestamp())
    except Exception:
        return 0


def _news_title_key(title):
    return re.sub(r"[^\w가-힣]+", "", title or "").lower()


def _news_link_ok(url):
    """원문 직링크가 실제로 HTTP 200 으로 열리는지 확인한다(Google 뉴스 경유 링크는 거부)."""
    if not url or not url.startswith(("http://", "https://")):
        return False
    host = (urlsplit(url).hostname or "").lower()
    if host.endswith("news.google.com"):
        return False
    try:
        resp = requests.get(
            url, timeout=NEWS_VERIFY_TIMEOUT, stream=True, allow_redirects=True,
            headers={
                "User-Agent": UPSTREAM_UA,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ko-KR,ko;q=0.9",
            },
        )
        ok = resp.status_code == 200
        resp.close()
        return ok
    except Exception:
        return False


def _news_time_label(ts, now):
    k = datetime.fromtimestamp(ts, KST)
    n = datetime.fromtimestamp(now, KST)
    return k.strftime("%H:%M") if k.date() == n.date() else k.strftime("%m-%d %H:%M")


def fetch_news_yna(now):
    """연합뉴스 '이 시각 많이 본 뉴스' (실시간 조회수 순위) → 상위 기사 목록. 실패하면 예외."""
    headers = {
        "User-Agent": UPSTREAM_UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "ko-KR,ko;q=0.9",
        "Referer": "https://www.yna.co.kr/theme/mostviewed/index",
        "Origin": "https://www.yna.co.kr",
    }
    resp = requests.get(YNA_MOSTVIEW_API.format(limit=NEWS_MAX * 3), timeout=NEWS_TIMEOUT, headers=headers)
    resp.raise_for_status()
    data = resp.json()
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("results 없음")

    seen_titles, out = set(), []
    for it in rows:
        if len(out) >= NEWS_MAX:
            break
        if not isinstance(it, dict):
            continue
        cid = str(it.get("cr_id") or "").strip()
        title = re.sub(r"\s+", " ", _clean(it.get("cr_title") or "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,40}", cid) or not title or NEWS_SKIP_RE.match(title):
            continue
        tk = _news_title_key(title)
        if not tk or tk in seen_titles:
            continue
        url = YNA_VIEW_URL.format(cid=cid)
        if not _news_link_ok(url):
            print("    건너뜀(직링크 확인 실패): %s" % url, flush=True)
            continue
        seen_titles.add(tk)
        out.append({
            "rank": len(out) + 1,
            "title": title[:MAX_TITLE_LEN],
            "url": url,
            "ts": _iso_ts(it.get("cr_ddt")),
        })
    return out


def _gnews_decode(aid):
    """Google 뉴스 article 링크(articles/CBMi...) → 언론사 원문 URL. 실패하면 빈 문자열."""
    headers = {"User-Agent": UPSTREAM_UA, "Accept-Language": "ko-KR,ko;q=0.9"}
    page = None
    for attempt in range(3):  # Google 뉴스는 짧은 간격의 요청에 429 를 잠깐 돌려준다
        page = requests.get(GNEWS_ARTICLE_URL.format(aid=aid), timeout=NEWS_TIMEOUT, headers=headers)
        if page.status_code != 429:
            break
        time.sleep(1.5 + attempt * 1.5)
    page.raise_for_status()
    sg = re.search(r'data-n-a-sg="([^"]+)"', page.text)
    ts = re.search(r'data-n-a-ts="([^"]+)"', page.text)
    if not sg or not ts:
        return ""
    inner = [
        "garturlreq",
        [["ko-KR", "KR", ["FINANCE_TOP_INDICES", "WEB_TEST_1_0_0"], None, None, 1, 1, "KR:ko", None, 180,
          None, None, None, None, None, 0, None, None, [1608992183, 723341000]],
         "ko-KR", "KR", 1, [2, 3, 4, 8], 1, 0, "655000234", 0, 0, None, 0],
        aid, int(ts.group(1)), sg.group(1),
    ]
    freq = json.dumps([[["Fbv4je", json.dumps(inner), None, "generic"]]], separators=(",", ":"))
    resp = None
    for attempt in range(3):
        resp = requests.post(
            GNEWS_DECODE_URL, data={"f.req": freq}, timeout=NEWS_TIMEOUT,
            headers={
                "User-Agent": UPSTREAM_UA,
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                "Accept-Language": "ko-KR,ko;q=0.9",
                "Origin": "https://news.google.com",
                "Referer": "https://news.google.com/",
            },
        )
        if resp.status_code != 429:
            break
        time.sleep(1.5 + attempt * 1.5)
    resp.raise_for_status()
    body = resp.text
    if body.startswith(")]}'"):
        body = body.split("\n", 1)[1] if "\n" in body else ""
    try:
        rows = json.loads(body)
    except Exception:
        rows = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 3 or row[0] != "wrb.fr" or not row[2]:
            continue
        try:
            inner_res = json.loads(row[2])
        except Exception:
            continue
        if isinstance(inner_res, list) and len(inner_res) >= 2 and inner_res[0] == "garturlres":
            return str(inner_res[1])
    return ""


def _pub_key(name):
    """언론사 이름 비교용 키 — 'MBC 뉴스'와 'MBC', '조선일보'와 '조선'을 같은 곳으로 묶는다."""
    key = re.sub(r"[^0-9a-z가-힣]+", "", (name or "").lower())
    stripped = re.sub(r"(뉴스|신문|일보|방송|미디어)$", "", key)
    return stripped or key


def fetch_news_gnews(now):
    """Google 뉴스 한국 '주요 뉴스' RSS → 서로 다른 언론사 최대 5곳의 기사(원문 직링크).

    - RSS 순서(편집 알고리즘 순)를 따르되 이미 뽑은 언론사는 건너뛰어 서로 다른 언론사 5곳을 채운다.
      후보가 모자라면(5곳을 못 채우면) 남은 기사로 중복을 허용해 채운다.
    - 기사 링크는 batchexecute 로 언론사 원문 직링크로 풀고 HTTP 200 인지 확인해 넣는다.
    """
    headers = {
        "User-Agent": UPSTREAM_UA,
        "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9",
    }
    resp = None
    for attempt in range(3):  # Google 뉴스 RSS 는 가끔 429 를 잠깐 돌려준다
        resp = requests.get(GNEWS_RSS_URL, timeout=NEWS_TIMEOUT, headers=headers)
        if resp.status_code != 429:
            break
        time.sleep(2.0 + attempt * 2.0)
    resp.raise_for_status()
    root = ET.fromstring(resp.content)
    channel = root.find("channel")
    if channel is None:
        channel = root

    seen_titles = set()
    used_pub = set()
    primary, extra = [], []
    scanned = 0
    started = time.time()
    for it in channel.findall("item"):
        if len(primary) >= NEWS_MAX:
            break
        if scanned >= GNEWS_MAX_SCAN or time.time() - started > GNEWS_BUDGET:
            break
        title = re.sub(r"\s+", " ", _clean(it.findtext("title") or "")).strip()
        publisher = re.sub(r"\s+", " ", _clean(it.findtext("source") or "")).strip()
        if publisher and title.endswith(" - " + publisher):
            title = title[: -(len(publisher) + 3)].strip()
        if not title or NEWS_SKIP_RE.match(title):
            continue
        tk = _news_title_key(title)
        if not tk or tk in seen_titles:
            continue
        link = (it.findtext("link") or "").strip()
        if "/articles/" not in link:
            continue
        aid = link.split("/articles/", 1)[1].split("?", 1)[0]
        scanned += 1
        if scanned > 1:
            time.sleep(0.5)  # Google 뉴스 429 를 피하려고 후보 사이에 잠깐 쉰다
        try:
            url = _gnews_decode(aid)
        except Exception as exc:  # noqa: BLE001 - 기사별 링크 해석 실패는 건너뛴다
            print("    Google 뉴스 링크 해석 실패: %s" % _err_text(exc), flush=True)
            url = ""
        if not url or not _news_link_ok(url):
            continue
        seen_titles.add(tk)
        ts = _rss_ts(it.findtext("pubDate"))
        entry = {
            "title": title[:MAX_TITLE_LEN],
            "url": url,
            "ts": ts if ts > 0 else int(now),
            "publisher": publisher or "언론사",
        }
        pkey = _pub_key(entry["publisher"])
        if pkey in used_pub:
            extra.append(entry)
        else:
            used_pub.add(pkey)
            primary.append(entry)

    picked = primary[:NEWS_MAX]
    if len(picked) < NEWS_MAX:  # 서로 다른 언론사가 모자라면 중복을 허용해 채운다
        for e in extra:
            if len(picked) >= NEWS_MAX:
                break
            picked.append(e)
    for i, e in enumerate(picked, 1):
        e["rank"] = i
    return picked


def _news_payload_line(it, now, code, publisher):
    return {
        "rank": it["rank"],
        "text": it["title"],
        "title": it["title"],
        "site": code,
        "site_name": publisher,
        "url": it["url"],
        "ts": it["ts"],
        "time": _news_time_label(it["ts"], now) if it["ts"] > 0 else "",
    }


def load_prev_gnews_news():
    """직전 data/posts.json(없으면 summary.json)에 저장된 '정상' Google 뉴스 news.

    Google 뉴스 실패 시 연합뉴스로 덮어쓰지 않고 이 결과를 그대로 유지하기 위한 기준점.
    연합뉴스 폴백으로 채워진 news 는 정상 결과가 아니므로 쓰지 않는다.
    """
    for path in (NEWS_PREV_POSTS_PATH, NEWS_OUT_PATH):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        # posts.json 은 news 필드 아래, summary.json 은 파일 자체가 뉴스 페이로드다.
        news = data.get("news") if isinstance(data.get("news"), dict) else data
        if not isinstance(news, dict):
            continue
        lines = news.get("lines")
        if (isinstance(lines, list) and lines and news.get("source") == GNEWS_SOURCE
                and all(isinstance(ln, dict) and ln.get("url") and ln.get("title") for ln in lines)):
            return news
    return None


def fetch_news(now, prev_news=None):
    """실시간 주요·인기 뉴스 TOP 5 페이로드를 만든다.

    1순위 Google 뉴스 한국 '주요 뉴스'(RSS, 편집 알고리즘 순) — 같은 언론사 중복을 피해 서로 다른 언론사 최대 5곳,
    news.google.com 경유 링크는 batchexecute 로 언론사 원문 직링크로 풀어 넣는다.
    Google 뉴스가 5건을 못 채우거나 실패(503·타임아웃·빈 결과 등)하면 연합뉴스로 덮어쓰지 않고,
    직전 정상 Google 뉴스 결과(prev_news)의 lines·source·updated_at 을 그대로 보존하고 kept_previous=true 로 표시한다.
    이전 정상 결과가 전혀 없을 때(최초 실행 등)에만 2순위 연합뉴스 '이 시각 많이 본 뉴스'(조회수 순)로 폴백한다.
    둘 다 실패하면 None (호출한 쪽에서 직전 data/summary.json 유지).
    """
    feeds_meta = []
    g_lines = []
    try:
        g_lines = fetch_news_gnews(now)
        feeds_meta.append({"name": GNEWS_SOURCE, "ok": bool(g_lines),
                           "items": len(g_lines), "error": "" if g_lines else "empty"})
        print("  Google 뉴스 주요 뉴스(서로 다른 언론사, 원문 직링크 해석): %d건" % len(g_lines), flush=True)
    except Exception as exc:  # noqa: BLE001 - 소스별 실패를 기록하고 유지/폴백
        err = _err_text(exc)
        feeds_meta.append({"name": GNEWS_SOURCE, "ok": False, "items": 0, "error": err})
        print("  Google 뉴스 주요 뉴스: 실패 - %s" % err, flush=True)

    if len(g_lines) >= NEWS_MAX:
        picked = g_lines[:NEWS_MAX]
        meta = {"source": GNEWS_SOURCE, "basis": "editorial", "basis_label": "Google 뉴스 주요 뉴스"}
        lines = [_news_payload_line(it, now, "gnews", it["publisher"]) for it in picked]
    elif prev_news and prev_news.get("lines"):
        # Google 뉴스가 실패했다 → 직전 정상 Google 뉴스 결과를 그대로 유지한다.
        kept = dict(prev_news)
        kept["feeds"] = feeds_meta          # 이번 실패 내역은 로그용으로만 남긴다(UI 미노출)
        kept["kept_previous"] = True
        kept.setdefault("keywords", [])
        print("  Google 뉴스 주요 뉴스 실패 → 직전 정상 Google 뉴스 %d건 유지 (기준 %s)" % (
            len(prev_news["lines"]), prev_news.get("updated_at", "")), flush=True)
        return kept
    else:
        # 이전 정상 Google 뉴스가 없을 때(최초 실행 등)만 연합뉴스 폴백
        yna_lines = []
        try:
            yna_lines = fetch_news_yna(now)
            feeds_meta.append({"name": YNA_SOURCE, "ok": bool(yna_lines),
                               "items": len(yna_lines), "error": "" if yna_lines else "empty"})
            print("  연합뉴스 이 시각 많이 본 뉴스(조회수 순): %d건" % len(yna_lines), flush=True)
        except Exception as exc:  # noqa: BLE001 - 폴백도 실패하면 직전 요약 유지
            err = _err_text(exc)
            feeds_meta.append({"name": YNA_SOURCE, "ok": False, "items": 0, "error": err})
            print("  연합뉴스 이 시각 많이 본 뉴스: 실패 - %s" % err, flush=True)
        if yna_lines:
            picked = yna_lines[:NEWS_MAX]
            meta = {"source": YNA_SOURCE, "basis": "view_rank", "basis_label": "연합뉴스 조회수 순"}
            lines = [_news_payload_line(it, now, "yna", "연합뉴스") for it in picked]
        elif g_lines:
            picked = g_lines[:NEWS_MAX]
            meta = {"source": GNEWS_SOURCE, "basis": "editorial", "basis_label": "Google 뉴스 주요 뉴스"}
            lines = [_news_payload_line(it, now, "gnews", it["publisher"]) for it in picked]
        else:
            return None

    return {
        "updated_at": datetime.fromtimestamp(now, KST).isoformat(timespec="seconds"),
        "updated_ts": int(now),
        "title": "실시간 뉴스",
        "source": meta["source"],
        "basis": meta["basis"],
        "basis_label": meta["basis_label"],
        "feeds": feeds_meta,
        "keywords": [],
        "lines": lines,
    }


def load_prev_summary():
    """직전 data/summary.json (RSS 수집이 모두 실패했을 때 마지막 뉴스 유지용)."""
    try:
        with open(NEWS_OUT_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("lines"), list) and data["lines"]:
            return data
    except Exception:
        pass
    return None


def main():
    started = time.time()
    now = started

    prev_items = load_prev_items()
    prev_links = load_prev_links()

    print("[1/3] 이슈링크 골라보기(15개 커뮤니티, 3/6/12/24시간) 수집 중…", flush=True)
    il_items, il_meta = fetch_issuelink_all()
    print("  이슈링크: windows=%s unique=%d errors=%d" % (
        il_meta["windows"], il_meta["unique_items"], len(il_meta["errors"])), flush=True)
    for e in il_meta["errors"]:
        print("   - " + e, flush=True)

    print("  이슈링크 링크 → 원문 직링크 해석 중… (직전 캐시 %d건)" % len(prev_links), flush=True)
    resolve_stats = resolve_issuelink_links(il_items, prev_links)
    print("  직링크 해석: 후보 %d · 캐시 %d · 신규 %d · 실패 %d · 이슈링크 유지 %d" % (
        resolve_stats["candidates"], resolve_stats["cache"], resolve_stats["resolved"],
        resolve_stats["failed"], resolve_stats["kept"]), flush=True)
    for e in resolve_stats["errors"]:
        print("   - " + e, flush=True)
    il_meta["link_resolve"] = {
        "candidates": resolve_stats["candidates"],
        "cache": resolve_stats["cache"],
        "resolved": resolve_stats["resolved"],
        "failed": resolve_stats["failed"],
        "kept": resolve_stats["kept"],
    }

    print("[2/3] 네이트판·개드립·디시인사이드·가생이·딜바다·디미토리·해연갤 직접 수집 중…", flush=True)
    ext_results = {}
    with ThreadPoolExecutor(max_workers=min(8, len(EXT_SITES))) as pool:
        futs = {pool.submit(fetch_ext_site, code, fn, now): (code, name, fn)
                for code, name, fn in EXT_SITES}
        for fut in as_completed(futs):
            code, name, _fn = futs[fut]
            try:
                items, err = fut.result()
            except Exception as exc:  # noqa: BLE001
                items, err = None, _err_text(exc)
            ext_results[code] = {"items": items or [], "ok": bool(items and not err), "error": err}
            if items:
                print("  %s(%s): %d건" % (name, code, len(items)), flush=True)
            else:
                print("  %s(%s): 실패 - %s" % (name, code, err or "empty"), flush=True)

    items = []
    sites_ok = []
    sites_failed = []
    sources = {}

    if il_meta["ok"]:
        sites_ok.extend(ISSUELINK_CODES)
        items.extend(il_items)
    else:
        reason = "; ".join(il_meta["errors"])[:200] or "이슈링크 응답 없음"
        for code in ISSUELINK_CODES:
            sites_failed.append({"site": code, "name": SITE_NAME[code], "reason": reason})
    sources["issuelink"] = il_meta

    for code, name, _fn in EXT_SITES:
        res = ext_results.get(code) or {"ok": False, "items": [], "error": "수집 안 됨"}
        sources[code] = {"ok": res["ok"], "items": len(res["items"]), "error": res["error"]}
        if res["ok"]:
            sites_ok.append(code)
            items.extend(res["items"])
        else:
            sites_failed.append({"site": code, "name": name, "reason": res["error"] or "empty"})

    normalized = []
    seen_urls = set()
    for it in items:
        nit = _norm_item(it)
        if not nit or nit["url"] in seen_urls:
            continue
        seen_urls.add(nit["url"])
        normalized.append(nit)

    order_idx = {code: i for i, code in enumerate(SITE_ORDER)}
    normalized.sort(key=lambda it: (order_idx.get(it["site"], 99), it["rank"] or 9999, -it["ts"]))

    # 직전 수집본에 없던 글이면 is_new=true (첫 수집이거나 직전 파일이 없으면 아무것도 표시하지 않는다)
    # 링크가 이슈링크 → 원문 직링크로 바뀌었어도 같은 글: 이전 url 은 물론 이슈링크 URL(il) 로도 판별한다.
    prev_known = set(prev_items.keys())
    for _prev in prev_items.values():
        _il = (_prev.get("il") or "").strip()
        if _il:
            prev_known.add(_il)
    new_count = 0
    if prev_items:
        for it in normalized:
            if it["url"] not in prev_known and (it.get("il") or "") not in prev_known:
                it["is_new"] = True
                new_count += 1

    site_counts = {}
    for it in normalized:
        site_counts[it["site"]] = site_counts.get(it["site"], 0) + 1

    sites_ok = [c for c in SITE_ORDER if c in set(sites_ok)]
    sites_failed.sort(key=lambda f: order_idx.get(f["site"], 99))

    print("[3/3] 실시간 주요·인기 뉴스 TOP 5(Google 뉴스 주요 뉴스) 수집 중…", flush=True)
    news = fetch_news(started, load_prev_gnews_news())
    if news and news.get("lines"):
        _write_json(NEWS_OUT_PATH, news)
        print("  실시간 주요·인기 뉴스 %d건 (기준: %s · %s%s):" % (
            len(news["lines"]), news.get("source", ""), news.get("basis_label", ""),
            " · 직전 정상 유지" if news.get("kept_previous") else ""), flush=True)
        for ln in news["lines"]:
            print("   - %s위 [%s %s] %s (%s)" % (
                ln.get("rank", "?"), ln["site_name"], ln["time"], ln["title"], ln["url"]), flush=True)
    else:
        news = load_prev_summary()
        print("  실시간 주요·인기 뉴스: 수집 실패 - %s" % (
            "기존 data/summary.json 유지" if news else "저장된 요약 없음"), flush=True)

    updated = datetime.fromtimestamp(started, KST)
    total_links = len(normalized)
    direct_links = sum(1 for it in normalized if not is_issuelink_url(it.get("url")))
    link_stats = {
        "total": total_links,
        "direct": direct_links,
        "issuelink": total_links - direct_links,
        "direct_pct": round(100.0 * direct_links / total_links, 1) if total_links else 0.0,
        "resolved_now": resolve_stats["resolved"],
        "cached": resolve_stats["cache"],
        "failed": resolve_stats["failed"],
    }
    payload = {
        "updated_at": updated.isoformat(timespec="seconds"),
        "updated_ts": int(started),
        "total": len(normalized),
        "sites_ok": sites_ok,
        "sites_failed": sites_failed,
        "new_count": new_count,
        "site_counts": site_counts,
        "links": link_stats,
        "sources": sources,
        "news": news,
        "items": normalized,
    }

    print("결과: 게시글 %d건 · 성공 %d곳 · 실패 %d곳 · 새 글 %d건" % (
        len(normalized), len(sites_ok), len(sites_failed), new_count), flush=True)
    print("직링크: %d/%d건 (%.1f%%) · 이슈링크 잔존 %d건 · 이번 해석 %d건" % (
        direct_links, total_links, link_stats["direct_pct"], total_links - direct_links,
        resolve_stats["resolved"]), flush=True)
    if sites_failed:
        print("실패: " + ", ".join("%s(%s)" % (f["name"], f["reason"][:60]) for f in sites_failed), flush=True)

    if not normalized:
        print("수집된 글이 0건이라 기존 data/posts.json 을 그대로 둡니다.", flush=True)
        return 1

    _write_json(OUT_PATH, payload)
    size_kb = os.path.getsize(OUT_PATH) / 1024.0
    print("저장: %s (%.1f KB, %.1f초)" % (os.path.relpath(OUT_PATH, ROOT), size_kb, time.time() - started), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
