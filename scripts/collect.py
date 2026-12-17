"""정책브리핑(korea.kr) 보도자료를 수집해 전북·도내 14개 시군 언급 자료를 data/items.json에 쌓는다.

매일 아침 GitHub Actions에서 실행된다. 최근 LOOKBACK_DAYS일 목록을 훑어 처음 보는 자료만 연다.
ANTHROPIC_API_KEY가 있으면 Claude로 요약·분류하고, 없거나 실패하면 본문 발췌로 대신한다.
"""
import html
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
BASE = "https://www.korea.kr"
KST = timezone(timedelta(hours=9))
LOOKBACK_DAYS = 3
UA = {"User-Agent": "Mozilla/5.0 (compatible; jeonbuk-briefing/1.0)"}

REGIONS = ["전북", "전주", "군산", "익산", "정읍", "남원", "김제", "완주", "진안", "무주", "장수", "임실", "순창", "고창", "부안"]
# 뜻이 다른 단어(무주택, 나무주사, 장수왕, 인명 등)를 거르는 패턴
KW = {
    "전북": r"전북|전라북도",
    "전주": r"전주(?!기|간|민|대비|보다)",
    "군산": r"군산",
    "익산": r"익산",
    "정읍": r"정읍",
    "남원": r"남원",
    "김제": r"김제(?!현|박)",
    "완주": r"완주(?!했|하|한|를|해)",
    "진안": r"진안",
    "무주": r"(?<!나)무주(?!택|부)",
    "장수": r"장수(?!명|풍|하|생|기|원|촌|로|를|와|소포|용강|왕|\s*사진|의\s*비결)",
    "임실": r"임실",
    "순창": r"순창",
    "고창": r"고창(?!현)",
    "부안": r"(?<!정)부안(?!정|전|보다)",
}
ANY = "|".join(f"(?:{p})" for p in KW.values())


def get(url, tries=3):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # 네트워크 오류는 잠시 쉬고 다시 시도
            err = e
            time.sleep(2 * (i + 1))
    print("fetch failed:", url, err, file=sys.stderr)
    return ""


def text_of(s):
    s = re.sub(r"<script.*?</script>|<style.*?</style>", "", s, flags=re.S)
    s = re.sub(r"<br\s*/?>|</p>|</div>|</tr>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = re.sub(r"[ \t ]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def load(name, default):
    p = os.path.join(DATA, name)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return default


def save(name, obj):
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=0)


# ---------- 목록 ----------
def list_ids(start, end):
    """start~end(YYYY-MM-DD) 사이 목록의 (id, 제목, 날짜, 부처)."""
    url = (f"{BASE}/briefing/pressReleaseList.do?pageIndex={{}}&startDate={start}&endDate={end}"
           "&period=direct&repCodeType=&repCode=&srchWord=")
    out = {}
    for p in range(1, 120):
        h = get(url.format(p))
        lis = re.findall(r'<li>\s*<a href="/briefing/pressReleaseView\.do\?newsId=(\d+)[^"]*">(.*?)</a>\s*</li>', h, re.S)
        new = 0
        page_dates = []
        for nid, body in lis:
            if nid in out:
                continue
            new += 1
            t = re.search(r"<strong>(.*?)</strong>", body, re.S)
            spans = re.findall(r"<span>([^<]*)</span>", body)
            d = re.search(r"(\d{4})\.(\d{2})\.(\d{2})", body)
            if d:
                page_dates.append("-".join(d.groups()))
            out[nid] = {
                "title": html.unescape(t.group(1).strip()) if t else "",
                "date": "-".join(d.groups()) if d else "",
                "dept": spans[-1].strip() if spans else "",
            }
        if not new:
            break
        # 목록은 최신순: 한 페이지가 통째로 시작일보다 이르면 멈춘다(날짜가 튀는 자료가 섞여 있음)
        if page_dates and sorted(page_dates)[len(page_dates) // 2] < start:
            break
        time.sleep(0.3)
    return out


# ---------- 본문 ----------
TOK = re.compile(
    r"(?P<date>(?:\d{4}\.)?\d{1,2}\.\d{1,2}\.?(?:\((?P<w>[월화수목금토일])\))?)"
    r"|(?P<time>\d{1,2}:\d{2})"
    r"|(?P<word>조간|석간|이후|배포즉시|즉시|배포후즉시사용|배포시|행사시작|행사종료|별도문자공지시|별도공지시|엠바고)"
    r"|(?P<label>온라인|인터넷|지면|방송)"
    r"|(?P<skip>[()\[\]<>{}:,/‧·~\-]|이후보도|보도)"
)


def read_tokens(s, limit=8):
    """공백을 없앤 문자열 앞에서부터 날짜·시각·조간 같은 말만 읽고, 다른 말이 나오면 멈춘다."""
    out, pos = [], 0
    while pos < len(s) and len(out) < limit:
        m = TOK.match(s, pos)
        if not m:
            break
        pos = m.end()
        if m.group("date"):
            d = re.match(r"(?:\d{4}\.)?(\d{1,2})\.(\d{1,2})", m.group("date"))
            out.append(f"{int(d.group(1))}.{int(d.group(2))}" + (f"({m.group('w')})" if m.group("w") else ""))
        elif m.group("time"):
            out.append(m.group("time"))
        elif m.group("word"):
            w = m.group("word")
            out.append({"배포즉시": "배포 즉시", "배포후즉시사용": "배포 즉시", "즉시": "배포 즉시",
                        "별도문자공지시": "별도 공지 시", "별도공지시": "별도 공지 시", "행사시작": "행사 시작",
                        "행사종료": "행사 종료"}.get(w, w))
        elif m.group("label"):
            out.append(f"[{m.group('label')}]")
    return " ".join(out).replace("즉시 배포", "배포 즉시")


def times_of(body):
    """본문 머리에서 보도시점(엠바고)과 배포 시각을 뽑는다."""
    head = re.sub(r"\s+", "", body[:700])
    emb = dist = ""
    m = re.search(r"보도(?:시점|일시):?", head)
    if m:
        emb = read_tokens(head[m.end():m.end() + 120])
        if emb.startswith("배포"):  # '보도시점 배포 즉시 배포 …' 형식
            emb = "배포 즉시"
    m = re.search(r"배포:?(?=\d{4}\.|\d{1,2}\.\d{1,2}\.)", head)
    if m:
        dist = read_tokens(head[m.end():m.end() + 40], limit=2)
    return emb[:60], dist


def fetch_view(nid):
    h = get(f"{BASE}/briefing/pressReleaseView.do?newsId={nid}")
    if not h:
        return None
    pub = re.search(r'"datePublished"\s*:\s*"([^"]+)"', h)
    title = re.search(r"<h1>(.*?)</h1>", h, re.S)
    dept = re.search(r'class="gotosite"[^>]*>\s*([^<]+?)\s*<', h)
    files = []
    fd = re.search(r'<div class="filedown">(.*?)</dl>', h, re.S)
    if fd:
        for fid, name in re.findall(r'<span><a href="/common/download\.do\?fileId=(\d+)[^"]*">\s*<img[^>]*>([^<]+)</a>', fd.group(1)):
            files.append({"n": html.unescape(name.strip()),
                          "v": f"{BASE}/common/docViewer.do?fileId={fid}&tblKey=GMN",
                          "d": f"{BASE}/common/download.do?fileId={fid}&tblKey=GMN"})
    body = ""
    m = re.search(r'docViewer/iframe_skin/doc\.html\?fn=([0-9a-f]+)&amp;rs=([^"]+)"', h)
    if m:
        fn, rs = m.group(1), m.group(2)
        x = get(f"{BASE}{rs}/{fn}.xml")
        n = re.search(r"<filespage_cnt>(\d+)", x)
        n = int(n.group(1)) if n else 1
        body = "\n".join(text_of(get(f"{BASE}{rs}/{fn}.files/{k}.html")) for k in range(1, min(n, 40) + 1))
    else:
        v = re.search(r'<div class="view_cont">(.*?)<p class="remark">', h, re.S)
        body = text_of(v.group(1)) if v else ""
    emb, dist = times_of(body)
    return {
        "pub": pub.group(1) if pub else "",
        "title": html.unescape(title.group(1).strip()) if title else "",
        "dept": dept.group(1).strip() if dept else "",
        "files": files, "body": body, "emb": emb, "dist": dist,
    }


# ---------- 키워드 ----------
def analyze(title, body):
    t = title + "\n" + re.sub(r"\s+", " ", body)
    reg = [r for r in REGIONS if re.search(KW[r], t)]
    hits = len(re.findall(ANY, t))
    sn, last = [], -999
    b = re.sub(r"\s+", " ", body)
    for m in re.finditer(ANY, b):
        if m.start() - last < 200 or len(sn) >= 4:
            continue
        last = m.start()
        sn.append(("…" if m.start() > 80 else "") + b[max(0, m.start() - 80):m.end() + 90].strip() + "…")
    return reg, hits, sn


# ---------- 요약 ----------
SCHEMA = {
    "type": "object",
    "properties": {
        "relevant": {"type": "boolean"},
        "tier": {"type": "integer", "enum": [1, 2, 3]},
        "one": {"type": "string"},
        "sum": {"type": "array", "items": {"type": "string"}},
        "reg": {"type": "array", "items": {"type": "string", "enum": REGIONS}},
    },
    "required": ["relevant", "tier", "one", "sum", "reg"],
    "additionalProperties": False,
}

PROMPT = """너는 전북 지역 방송사 보도국의 자료 정리 담당이다. 아래 정부 보도자료에서 '전북'과 도내 14개 시군(전주 군산 익산 정읍 남원 김제 완주 진안 무주 장수 임실 순창 고창 부안)이 어떻게 언급됐는지 정리해 JSON으로 답하라.

- relevant: 키워드가 실제로 전북 지역을 가리키면 true. '무주택', '장수(長壽)', 사람 이름, 외국 지명(중국 장수성 등)처럼 다른 뜻이면 false.
- tier: 1 = 전북이나 도내 시군이 보도자료의 주제(현장 방문, 지역 사업, 지역 행사 등). 2 = 선정·수상·예산 배정·통계 순위 등으로 전북이 의미 있게 포함. 3 = 명단·표·연락처·장소 수준으로 이름만 등장.
- one: 기자가 한눈에 볼 '전북 포인트' 한 문장, 60자 안팎. 숫자·순위·금액은 원문 그대로.
- sum: 전북 관련 핵심을 3~5개 짧은 항목으로(tier 3이면 1개). 원문에 있는 사실만 쓰고, 시군별 수치·금액·일정을 빠뜨리지 마라. 원문에 없으면 추측하지 말고 '첨부 확인 필요'라고 써라.
- reg: 실제로 언급된 지역만. 도 단위 언급은 '전북'.

본문이 길면 아래에는 앞부분과 키워드 주변 문장만 담았다.
"""


def summarize_ai(item, body):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    try:
        import anthropic
    except ImportError:
        return None
    b = re.sub(r"\s+", " ", body)
    ctx = [b[:3000]]
    for m in re.finditer(ANY, b[3000:]):
        s = 3000 + m.start()
        ctx.append(b[max(3000, s - 300):s + 300])
        if sum(len(c) for c in ctx) > 12000:
            break
    doc = f"제목: {item['title']}\n부처: {item['dept']}\n\n" + "\n…\n".join(ctx)
    try:
        client = anthropic.Anthropic()
        resp = client.beta.messages.create(
            model="claude-opus-5-5",
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": PROMPT + "\n\n<보도자료>\n" + doc + "\n</보도자료>"}],
        )
        if resp.stop_reason == "refusal":
            return None
        text = next(b.text for b in resp.content if b.type == "text")
        out = json.loads(text)
        if not isinstance(out.get("sum"), list) or out.get("tier") not in (1, 2, 3):
            return None
        return out
    except anthropic.APIStatusError as e:
        print("claude api error", e.status_code, item["id"], file=sys.stderr)
    except anthropic.APIConnectionError as e:
        print("claude connection error", item["id"], e, file=sys.stderr)
    except (StopIteration, json.JSONDecodeError) as e:
        print("claude parse error", item["id"], e, file=sys.stderr)
    except Exception as e:  # SDK 버전 차이 등 예상 못 한 오류: 발췌로 대신하고 수집은 계속한다
        print("claude unexpected error", item["id"], repr(e), file=sys.stderr)
    return None


def summarize_plain(item, reg, hits, sn, body=""):
    """요약 키가 없을 때: 키워드가 든 본문 문장을 그대로 뽑는다."""
    title_hit = bool(re.search(ANY, item["title"]))
    tier = 1 if title_hit else (2 if hits >= 3 else 3)
    b = re.sub(r"\s+", " ", body)
    sents = [s.strip() + "다." for s in re.split(r"다\.\s", b) if re.search(ANY, s) and 20 < len(s) < 400]
    sents = [s for s in sents if "보도시점" not in s and "배포" not in s[:40]] or [x.strip("…").strip() for x in sn]
    one = item["title"] if title_hit else (sents[0] if sents else item["title"])
    return {"relevant": True, "tier": tier, "one": one[:100], "sum": [s[:220] for s in sents[:3]], "reg": reg}


def process(nid, meta):
    v = fetch_view(nid)
    if not v:
        return nid, None, False
    title = v["title"] or meta["title"]
    reg, hits, sn = analyze(title, v["body"])
    pub = v["pub"] or (meta["date"] + "T00:00:00+09:00")
    base = {"id": nid, "date": pub[:10], "pub": pub, "emb": v["emb"], "dist": v["dist"],
            "dept": v["dept"] or meta["dept"], "title": title}
    if not reg:
        return nid, base, False
    s = summarize_ai(base, v["body"])
    src = "ai"
    if s is None:
        s, src = summarize_plain(base, reg, hits, sn, v["body"]), "auto"
    if not s.get("relevant", True):
        return nid, base, False
    base.update({"tier": s["tier"], "one": s["one"], "sum": s["sum"],
                 "reg": [r for r in REGIONS if r in (s["reg"] or reg)], "sn": sn, "hits": hits,
                 "files": v["files"], "src": src,
                 "url": f"{BASE}/briefing/pressReleaseView.do?newsId={nid}"})
    return nid, base, True


def test(ids):
    """저장하지 않고, 지정한 자료를 Claude로 요약해 결과만 로그에 찍는다."""
    print("ANTHROPIC_API_KEY:", "있음" if os.environ.get("ANTHROPIC_API_KEY") else "없음")
    ok = 0
    for nid in ids:
        v = fetch_view(nid)
        if not v:
            print(nid, "본문을 가져오지 못함")
            continue
        s = summarize_ai({"id": nid, "title": v["title"], "dept": v["dept"]}, v["body"])
        print(f"\n=== {nid} {v['title']}")
        print(f"게시 {v['pub']} / 보도 {v['emb'] or '-'} / 배포 {v['dist'] or '-'}")
        print(json.dumps(s, ensure_ascii=False, indent=1) if s else "요약 실패(위 오류 참고)")
        ok += bool(s)
    print(f"\n요약 성공 {ok}/{len(ids)}")
    sys.exit(0 if ok == len(ids) else 1)


def main():
    if os.environ.get("TEST_IDS", "").strip():
        test([x.strip() for x in os.environ["TEST_IDS"].split(",") if x.strip()])
    now = datetime.now(KST)
    start = (now - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    end = now.strftime("%Y-%m-%d")
    seen = load("seen.json", {})
    items = {i["id"]: i for i in load("items.json", [])}
    listing = list_ids(start, end)
    if not listing:
        print("목록을 가져오지 못했습니다. korea.kr 접속을 확인하세요.", file=sys.stderr)
        sys.exit(1)
    todo = {k: v for k, v in listing.items() if k not in seen}
    print(f"목록 {len(listing)}건, 새 자료 {len(todo)}건 ({start}~{end})")
    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(lambda kv: process(*kv), todo.items()))
    added = 0
    for nid, base, matched in results:
        if base is None:
            continue  # 실패한 자료는 다음 실행 때 다시 시도
        seen[nid] = {"d": base["date"], "m": matched}
        if matched:
            items[nid] = base
            added += 1
    save("seen.json", seen)
    save("items.json", sorted(items.values(), key=lambda x: x["pub"], reverse=True))
    save("meta.json", {"updated": now.strftime("%Y-%m-%dT%H:%M:%S+09:00"), "added": added,
                       "checked": len(todo)})
    print(f"전북 관련 {added}건 추가, 누적 {len(items)}건")


if __name__ == "__main__":
    main()
