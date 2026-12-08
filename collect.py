#!/usr/bin/env python3
"""FC서울 언급 수집기. 표준 라이브러리만 사용합니다. 결과는 docs/data.json에 누적됩니다."""
import json, os, re, html, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "data.json")
MAX_ITEMS = 5000
KST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (compatible; fcseoul-radar/1.0)"
MATCH = re.compile(r"fc[\s_\-]*seoul|seoul\s+fc\b|fc\s*서울|FC\s*ソウル|FC\s*首[尔爾]|首[尔爾]\s*FC", re.I)

# (언어코드, hl, gl, ceid, 검색어)
GOOGLE = [
    ("ko", "ko", "KR", "KR:ko", '"FC서울" OR "FCSEOUL"'),
    ("en", "en-US", "US", "US:en", '"FC Seoul" OR "FCSEOUL"'),
    ("en", "en-GB", "GB", "GB:en", '"FC Seoul"'),
    ("ja", "ja", "JP", "JP:ja", '"FCソウル"'),
    ("zh", "zh-CN", "CN", "CN:zh-Hans", '"FC首尔"'),
    ("zh", "zh-TW", "TW", "TW:zh-Hant", '"FC首爾"'),
    ("es", "es-419", "MX", "MX:es-419", '"FC Seoul"'),
    ("pt", "pt-BR", "BR", "BR:pt-419", '"FC Seoul"'),
    ("de", "de", "DE", "DE:de", '"FC Seoul"'),
    ("fr", "fr", "FR", "FR:fr", '"FC Séoul" OR "FC Seoul"'),
    ("it", "it", "IT", "IT:it", '"FC Seoul"'),
    ("id", "id", "ID", "ID:id", '"FC Seoul"'),
    ("th", "th", "TH", "TH:th", '"FC Seoul"'),
    ("vi", "vi", "VN", "VN:vi", '"FC Seoul"'),
    ("ar", "ar", "EG", "EG:ar", '"FC Seoul"'),
    ("tr", "tr", "TR", "TR:tr", '"FC Seoul"'),
    ("ru", "ru", "RU", "RU:ru", '"ФК Сеул" OR "FC Seoul"'),
]

def get(url, headers=None, body=None):
    req = urllib.request.Request(url, data=body, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

def clean(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()

def iso(s):
    """RFC822 / ISO8601 / YYYYMMDD 를 한국시간 ISO 문자열로."""
    if not s:
        return None
    try:
        if re.fullmatch(r"\d{8}", s):
            return f"{s[:4]}-{s[4:6]}-{s[6:]}"
        d = parsedate_to_datetime(s) if "," in s else datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d.astimezone(KST).isoformat(timespec="seconds")
    except (ValueError, TypeError):
        return None

def item(title, url, source, type_, lang, date):
    return dict(title=clean(title), url=url, source=clean(source), type=type_, lang=lang, date=date)

def google_news():
    out, errors = [], []
    for lang, hl, gl, ceid, q in GOOGLE:
        try:
            p = urllib.parse.urlencode({"q": q + " when:7d", "hl": hl, "gl": gl, "ceid": ceid})
            for e in ET.fromstring(get(f"https://news.google.com/rss/search?{p}")).iter("item"):
                src = e.findtext("source") or "Google 뉴스"
                title = (e.findtext("title") or "").removesuffix(f" - {src}")
                out.append(item(title, e.findtext("link"), src, "news", lang, iso(e.findtext("pubDate"))))
        except Exception as ex:
            errors.append(ex)
    if errors and not out:
        raise errors[0]
    return out

def bing_news():
    out = []
    for lang, q in [("ko", '"FC서울"'), ("en", '"FC Seoul"')]:
        p = urllib.parse.urlencode({"q": q, "format": "rss"})
        for e in ET.fromstring(get(f"https://www.bing.com/news/search?{p}")).iter("item"):
            src = next((c.text for c in e if c.tag.endswith("Source")), None) or "Bing 뉴스"
            out.append(item(e.findtext("title"), e.findtext("link"), src, "news", lang, iso(e.findtext("pubDate"))))
    return out

def naver():
    """NAVER API HUB (네이버 클라우드) 키 필요."""
    h = {"X-NCP-APIGW-API-KEY-ID": os.environ["NAVER_ID"], "X-NCP-APIGW-API-KEY": os.environ["NAVER_SECRET"]}
    out = []
    for kind, type_, name in [("news", "news", "네이버 뉴스"), ("blog", "community", "네이버 블로그"), ("cafearticle", "community", "네이버 카페")]:
        for q in ["FC서울", "FCSEOUL"]:
            p = {"query": q, "display": 100, "format": "json"}
            if kind != "cafearticle":
                p["sort"] = "date"
            res = json.loads(get(f"https://naverapihub.apigw.ntruss.com/search/v1/{kind}?{urllib.parse.urlencode(p)}", h))
            for e in res.get("items", []):
                if not MATCH.search(clean(e.get("title", "") + " " + e.get("description", ""))):
                    continue
                src = e.get("bloggername") or e.get("cafename") or name
                url = e.get("originallink") or e.get("link")
                out.append(item(e["title"], url, src, type_, "ko", iso(e.get("pubDate") or e.get("postdate"))))
    return out

def youtube():
    out = []
    for lang, q in [("ko", "FC서울"), ("en", "FC Seoul")]:
        p = urllib.parse.urlencode({"part": "snippet", "q": q, "type": "video", "order": "date", "maxResults": 50, "key": os.environ["YOUTUBE_KEY"]})
        for e in json.loads(get(f"https://www.googleapis.com/youtube/v3/search?{p}")).get("items", []):
            s = e["snippet"]
            if MATCH.search(s["title"] + " " + s.get("description", "")):
                out.append(item(s["title"], "https://www.youtube.com/watch?v=" + e["id"]["videoId"], s["channelTitle"], "video", lang, iso(s["publishedAt"])))
    return out

def reddit():
    ns = {"a": "http://www.w3.org/2005/Atom"}
    p = urllib.parse.urlencode({"q": '"FC Seoul" OR FCSEOUL', "sort": "new", "limit": 100})
    out = []
    for e in ET.fromstring(get(f"https://www.reddit.com/search.rss?{p}")).findall("a:entry", ns):
        title = e.findtext("a:title", "", ns)
        if MATCH.search(title + " " + clean(e.findtext("a:content", "", ns))):
            cat = e.find("a:category", ns)
            src = "Reddit " + (cat.get("label", "") if cat is not None else "")
            out.append(item(title, e.find("a:link", ns).get("href"), src, "community", "en", iso(e.findtext("a:updated", None, ns))))
    return out

def bluesky():
    login = json.dumps({"identifier": os.environ["BSKY_HANDLE"], "password": os.environ["BSKY_APP_PASSWORD"]}).encode()
    token = json.loads(get("https://bsky.social/xrpc/com.atproto.server.createSession", {"Content-Type": "application/json"}, login))["accessJwt"]
    out = []
    for q in ["FC서울", "FCSEOUL", '"FC Seoul"']:
        p = urllib.parse.urlencode({"q": q, "sort": "latest", "limit": 100})
        for e in json.loads(get(f"https://bsky.social/xrpc/app.bsky.feed.searchPosts?{p}", {"Authorization": f"Bearer {token}"})).get("posts", []):
            text = e["record"].get("text", "")
            if not MATCH.search(text):
                continue
            handle, rkey = e["author"]["handle"], e["uri"].rsplit("/", 1)[-1]
            lang = (e["record"].get("langs") or ["other"])[0][:2]
            out.append(item(text[:140], f"https://bsky.app/profile/{handle}/post/{rkey}", "Bluesky @" + handle, "sns", lang, iso(e["record"].get("createdAt"))))
    return out

SOURCES = [
    ("Google 뉴스", google_news, []),
    ("Bing 뉴스", bing_news, []),
    ("네이버", naver, ["NAVER_ID", "NAVER_SECRET"]),
    ("YouTube", youtube, ["YOUTUBE_KEY"]),
    ("Reddit", reddit, []),
    ("Bluesky", bluesky, ["BSKY_HANDLE", "BSKY_APP_PASSWORD"]),
]

def merge(old, new, now):
    seen_url = {i["url"] for i in old}
    seen_title = {(i["title"], i["source"]) for i in old}
    added = []
    for i in new:
        if not i["title"] or not str(i["url"]).startswith(("http://", "https://")):
            continue
        if i["url"] in seen_url or (i["title"], i["source"]) in seen_title:
            continue
        seen_url.add(i["url"]); seen_title.add((i["title"], i["source"]))
        added.append({**i, "found": now})
    items = sorted(added + old, key=lambda i: i.get("date") or i.get("found") or "", reverse=True)
    return items[:MAX_ITEMS], len(added)

def main():
    try:
        with open(DATA, encoding="utf-8") as f:
            old = json.load(f)["items"]
    except FileNotFoundError:
        old = []
    found, status = [], []
    for name, fn, keys in SOURCES:
        if not all(os.environ.get(k) for k in keys):
            status.append(dict(name=name, ok=False, note="키 미설정"))
            continue
        try:
            found += fn()
            status.append(dict(name=name, ok=True, note=""))
        except Exception as ex:
            code = getattr(ex, "code", None)
            status.append(dict(name=name, ok=False, note=f"실패({code or type(ex).__name__})"))
    for s in status:
        print(s["name"], "OK" if s["ok"] else s["note"])
    if not any(s["ok"] for s in status):
        raise SystemExit("모든 수집원이 실패했습니다. 기존 목록을 그대로 둡니다.")
    now = datetime.now(KST).isoformat(timespec="seconds")
    items, n = merge(old, found, now)
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(dict(mode="auto", updated=now, status=status, items=items), f, ensure_ascii=False, indent=0)
    print(f"새 글 {n}건, 전체 {len(items)}건")

if __name__ == "__main__":
    main()
