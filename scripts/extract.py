"""API 키 없이 보도자료에서 '전북 포인트'를 뽑는 발췌기.

새 문장을 쓰지 않고, 보도자료에 있는 문장만 골라 다듬는다.
- 부제: 제목 아래 부처가 직접 단 요약 줄("- … -")
- 전북 문장: 지명이 든 문장 가운데 숫자·선정·수상 같은 정보가 많은 순으로, 지명 주변 구절만 잘라 낸다
- 표·명단 언급: 문장이 아닌 표 행·명단에 지명이 나오면 따로 '표·명단'으로 표시한다
"""
import re

UNIT = r"(억|천만|만|원|곳|명|개소|개|건|%|위|km|㎞|㎡|ha|톤|kW|MW|년|월|일|시|호|필지|대|점|배)"
INFO = r"최우수|우수|장려|대상|선정|수상|표창|지원|배정|확정|반영|개최|방문|개점|개관|인증|지정|착수|추진|1위|최고|최저|가장|증가|감소|상승|하락|검거|송치|적발"
END = r"(다|음|함|됨|임|요|것)\.?$"


def clean(s):
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"(\d)\s+" + UNIT, r"\1\2", s)
    s = re.sub(r"(\d)\s*\.\s*(\d)", r"\1.\2", s)
    s = re.sub(r"\s+([,.)\]%’”」』〉>·])", r"\1", s)
    s = re.sub(r"(?<=[가-힣])\s+\((?=\d)", "(", s)
    s = re.sub(r"([(\[‘“「『〈<])\s+", r"\1", s)
    s = re.sub(r"\s*([~‧])\s*", r"\1", s)
    s = re.sub(r"^[\s\-–>※*□○ㅇ◦▲▸‣❍◆■●•]+", "", s)
    # 문서 변환 때 생긴 띄어쓰기: '비율 이', '진행 했으며' 같은 것을 붙인다
    s = re.sub(r"(?<=[가-힣)%])\s+(이|가|은|는|을|를|에서|에게|의|로|으로|와|과|까지|부터)(?=[\s,.])", r"\1", s)
    s = re.sub(r"(?<=[가-힣])\s+(?=(?:하며|하고|하여|하였|했|한다|되었|되며|됐|된다|하는|할)(?![가-힣]{3}))", "", s)
    return re.sub(r"\s+", " ", s).strip()


def subtitles(body, title):
    head = re.sub(r"\s+", " ", body[:1200])
    t0 = re.sub(r"\s+", "", title)[:12]
    # 제목 뒤부터 본문 첫 문단(□ 또는 '(장관'/'(청장') 전까지가 부제 영역
    flat = head.replace(" ", "")
    start = 0
    if t0 and t0 in flat:
        # 공백 제거 위치를 원문 위치로 근사
        k = flat.index(t0)
        cnt, start = 0, 0
        for i, ch in enumerate(head):
            if ch != " ":
                cnt += 1
            if cnt > k:
                start = i
                break
    m = re.search(r"□|\S*\s?\((?:장관|청장|처장|위원장|원장|차관|총장|본부장|처장|대표)\s", head[start:])
    zone = head[start:start + m.start()] if m else head[start:start + 500]
    subs = re.findall(r"(?:^|\s)[-–]\s*([^–]{8,140}?)\s*(?=[-–](?:\s|$))", zone)
    if not subs:
        subs = re.findall(r"(?:^|\s)[-–]\s([^-–]{8,140}?)(?=\s[-–]\s|$)", zone)
    out = []
    for s in subs:
        s = clean(s)
        if s and s not in out and "보도시점" not in s:
            out.append(s)
    return out[:3]


def units(body):
    """본문을 문장·항목 단위로 쪼갠다."""
    b = re.sub(r"\s+", " ", body)
    b = re.sub(r"([다음함됨임])\s+\.", r"\1.", b)
    b = re.sub(r"\s(?=[□○ㅇ◦▲▸‣❍◆■●•※*]\s)", "\n", b)
    b = re.sub(r"\s(?=>>\s)", "\n", b)
    b = re.sub(r"(?<=[다음함됨임])\.\s", ".\n", b)
    return [u.strip() for u in b.split("\n") if u.strip()]


def is_contact(u):
    return bool(re.search(r"\d{2,4}-\d{3,4}-\d{4}|주무관|사무관", u))


def is_sentence(u):
    c = clean(u)
    digits = sum(ch.isdigit() for ch in c) / max(len(c), 1)
    return 15 <= len(c) <= 400 and digits < 0.15 and bool(re.search(END, c)) and not is_contact(u)


def trim(s, any_re, limit=150):
    if len(s) <= limit:
        return s
    parts = re.split(r"(?<=[,，])\s|\s(?=및\s)|(?<=하고)\s|(?<=하며)\s|(?<=했고)\s|(?<=되며)\s|(?<=으며)\s", s)
    idx = next((i for i, p in enumerate(parts) if re.search(any_re, p)), None)
    if idx is None:
        return s[:limit] + "…"
    lo = hi = idx
    text = parts[idx]
    while True:
        grown = False
        if hi + 1 < len(parts) and len(text) + len(parts[hi + 1]) + 1 <= limit:
            hi += 1
            text = text + " " + parts[hi]
            grown = True
        if lo - 1 >= 0 and len(text) + len(parts[lo - 1]) + 1 <= limit:
            lo -= 1
            text = parts[lo] + " " + text
            grown = True
        if not grown:
            break
    if len(text) > limit:
        m = re.search(any_re, text)
        a = max(0, m.start() - limit // 2)
        text = text[a:a + limit]
        lo, hi = 1, len(parts) - 2
    return ("…" if lo > 0 else "") + text.strip() + ("…" if hi < len(parts) - 1 else "")


def score(s, any_re):
    sc = 3 * len(re.findall(r"\d" + UNIT, s)) + 2 * len(re.findall(INFO, s)) + 2 * len(re.findall(any_re, s))
    return sc - len(s) / 120


def extract(title, body, any_re, reg):
    subs = subtitles(body, title)
    us = units(body)
    sent_hits, table_hits, lead = [], [], []
    seen_sent = 0
    for pos, u in enumerate(us):
        if "보도시점" in u or "보도일시" in u:
            continue
        sent = is_sentence(u)
        if sent:
            seen_sent += 1
            if seen_sent <= 2:
                lead.append(u)
        if not re.search(any_re, u):
            continue
        c = clean(u)
        if sent:
            sent_hits.append((score(c, any_re), pos, c))
        else:
            for m in re.finditer(any_re, c):
                frag = c[max(0, m.start() - 35):m.end() + 45].strip()
                if is_contact(frag):
                    continue
                table_hits.append(("…" if m.start() > 35 else "") + frag + ("…" if m.end() + 45 < len(c) else ""))
                break
    sent_hits.sort(key=lambda x: (-x[0], x[1]))
    picked = []
    for _, _, s in sent_hits:
        t = trim(s, any_re)
        if all(t[:40] != p[:40] for p in picked):
            picked.append(t)
        if len(picked) >= 3:
            break
    tables = []
    for t in table_hits:
        if all(t[:30] != x[:30] for x in tables):
            tables.append(t)
        if len(tables) >= 2:
            break

    in_title = bool(re.search(any_re, title))
    in_sub = any(re.search(any_re, s) for s in subs)
    in_lead = any(re.search(any_re, s) for s in lead)
    if in_title or in_sub or in_lead:
        tier = 1
    elif sent_hits and any(re.search(INFO + r"|\d" + UNIT, s) for _, _, s in sent_hits):
        tier = 2
    else:
        tier = 3

    places = ", ".join(r for r in reg) or "전북"
    if picked:
        one = trim(picked[0].strip("…"), any_re, 90)
    elif in_sub:
        one = next(s for s in subs if re.search(any_re, s))
    elif in_title:
        one = title
    elif tables:
        one = f"표·명단에 {places} 등장"
    else:
        one = title
    summary = list(picked)
    summary += [f"표·명단: {t}" for t in tables]
    return {"tier": tier, "one": one, "sum": summary, "sub": subs}
