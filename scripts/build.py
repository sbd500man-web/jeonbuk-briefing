"""data/*.json으로 docs/index.html(GitHub Pages)을 만든다. 최근 WINDOW일치 자료만 싣는다."""
import json
import os
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINDOW = 7
WD = "월화수목금토일"


def load(name, default):
    p = os.path.join(ROOT, "data", name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def short(a, b):
    """'12월 14일~17일', 달이 바뀌면 '12월 28일~1월 3일', 하루면 '12월 18일'."""
    ma, da, mb, db = int(a[5:7]), int(a[8:10]), int(b[5:7]), int(b[8:10])
    if a == b:
        return f"{ma}월 {da}일"
    return f"{ma}월 {da}일~{db}일" if ma == mb else f"{ma}월 {da}일~{mb}월 {db}일"


def main():
    items = load("items.json", [])
    seen = load("seen.json", {})
    meta = load("meta.json", {})
    upd = datetime.fromisoformat(meta.get("updated", "2026-12-17T00:00:00+09:00"))
    # 기준일: 마지막 갱신일. 그 전 WINDOW일 가운데 보도자료가 있었던 날만 보여 준다.
    end = upd.date()
    start = end - timedelta(days=WINDOW - 1)
    per_day = {}
    for v in seen.values():
        d = v.get("d", "")
        if d and start.isoformat() <= d <= end.isoformat():
            per_day[d] = per_day.get(d, 0) + 1
    days = sorted(per_day, reverse=True)
    lab = lambda d: f"{d[5:7]}/{d[8:10]}"
    sel = []
    for it in items:
        if it["date"] in per_day:
            x = dict(it)
            x["date"] = lab(it["date"])
            sel.append(x)
    wd = lambda d: WD[date.fromisoformat(d).weekday()]
    m = {
        "total": sum(per_day.values()),
        "days": [[lab(d), wd(d), per_day[d]] for d in days],
        "range": (f"{int(days[-1][5:7])}월 {int(days[-1][8:10])}일({wd(days[-1])})~{int(days[0][5:7])}월 {int(days[0][8:10])}일({wd(days[0])})" if days else ""),
        "short": short(days[-1], days[0]) if days else "",
        "updatedLabel": f"{upd.month}월 {upd.day}일({WD[upd.weekday()]}) {upd:%H:%M}",
    }
    dump = lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
    tpl = open(os.path.join(ROOT, "scripts", "template.html"), encoding="utf-8").read()
    out = tpl.replace("__DATA__", dump(sel)).replace("__META__", dump(m))
    os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
    open(os.path.join(ROOT, "docs", "index.html"), "w", encoding="utf-8").write(out)
    open(os.path.join(ROOT, "docs", ".nojekyll"), "w").close()
    print(f"docs/index.html: {len(sel)}건, {m['range']}, 검토 {m['total']}건")


if __name__ == "__main__":
    main()
