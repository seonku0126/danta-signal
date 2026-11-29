"""전략 점검용 백테스트 (2026-11-29). 데이터: .cache/hist (fetch_hist.py 결과).

현재 규칙(v2)과 수정 후보를 같은 조건에서 비교한다.
- 후보군: 전일 거래대금 상위 400 (보통주, 시총 500억 이상, 주가 1,000원 이상, 스팩·리츠 제외)
- 판단: 개장 후 k개 봉이 끝난 시점. 진입: 다음 봉 시가. 비용 0.35%.
- 같은 봉에서 손절·목표가 모두 닿으면 손절. 15:20 이후 첫 봉 시가로 청산.
"""
from __future__ import annotations
import gzip, json, sys, statistics as st
from pathlib import Path

C = Path(__file__).resolve().parent.parent / ".cache" / "hist"
COST = 0.35
EXCL = ("스팩", "리츠")
stocks = {s["code"]: s for s in json.loads((C / "stocks.json").read_text())}
with gzip.open(C / "daily.json.gz", "rt") as f:
    daily = json.load(f)
didx = {c: {b["d"]: i for i, b in enumerate(bs)} for c, bs in daily.items()}


def prev_day(code, day):
    i = didx.get(code, {}).get(day)
    if i is None or i < 21:
        return None
    return daily[code][i - 1]


def universe(day, n=400):
    rows = []
    for c, bs in daily.items():
        s = stocks.get(c, {})
        if s.get("type", "stock") != "stock" or any(w in s.get("name", "") for w in EXCL):
            continue
        p = prev_day(c, day)
        if p:
            rows.append((p["v"] * (p["h"] + p["l"] + p["c"]) / 3, c))
    rows.sort(reverse=True)
    return [c for _, c in rows[:n]]


def load(iv):
    with gzip.open(C / f"y{iv}.json.gz", "rt") as f:
        return json.load(f)


def snap(code, day, bars, k):
    p = prev_day(code, day)
    s = stocks.get(code, {})
    if not p or len(bars) <= k or bars[0][0] != "0900":
        return None
    done = bars[:k]
    prev, o, price = p["c"], done[0][1], done[-1][4]
    if not prev or not o or price < 1000 or s.get("mcap", 0) < 5e10:
        return None
    pv = sum((b[2] + b[3] + b[4]) / 3 * b[5] for b in done)
    vol = sum(b[5] for b in done)
    early = sum((b[2] + b[3] + b[4]) / 3 * b[5] for b in done[1:])   # 첫 봉(동시호가 포함) 제외
    hi = max(b[2] for b in done)
    return dict(code=code, name=s.get("name", ""), prev=prev, o=o, price=price, hi=hi,
                vwap=pv / vol if vol else price, early=early, total=pv, mcap=s.get("mcap", 0),
                flu=(price / prev - 1) * 100, gap=(o / prev - 1) * 100, pull=(1 - price / hi) * 100,
                prev_value=p["v"] * (p["h"] + p["l"] + p["c"]) / 3)


TIERS = [
    ("정규", lambda s: 2 <= s["flu"] <= 15 and s["price"] >= s["vwap"] and s["price"] >= s["o"]),
    ("완화1", lambda s: 0 < s["flu"] <= 20 and s["price"] >= s["vwap"]),
    ("완화2", lambda s: s["flu"] > 0),
]


def choose(snaps, extra=None, relax=True, key="early"):
    for i, (name, ok) in enumerate(TIERS):
        pool = [s for s in snaps if ok(s) and (extra is None or extra(s))]
        if not pool and extra is not None and relax and i == 0:
            pool = [s for s in snaps if ok(s)]          # 추가 필터로 비면 필터 없이 정규
        if pool:
            return max(pool, key=lambda s: s[key]), name
        if not relax:
            return None, "쉼"
    return (max(snaps, key=lambda s: s["total"]), "완화3") if snaps else (None, "없음")


def simulate(s, bars, k, stop_rule="vwap", rr=2.0, time_exit=None, be_at=None):
    if len(bars) <= k:
        return None
    entry = bars[k][1]
    if stop_rule == "vwap":
        sp = min(max((entry - s["vwap"]) / entry * 100 + 0.5, 2.0), 4.0)
    elif stop_rule.startswith("fix"):
        sp = float(stop_rule[3:])
    stop, target = entry * (1 - sp / 100), entry * (1 + sp * rr / 100)
    for b in bars[k:]:
        t, o, h, l, c = b[0], b[1], b[2], b[3], b[4]
        if t >= "1520" or (time_exit and t >= time_exit):
            return (o / entry - 1) * 100 - COST, "시간"
        if l <= stop:
            return (min(o, stop) / entry - 1) * 100 - COST, "손절"   # 갭 하락이면 시가로
        if h >= target:
            return (max(o, target) / entry - 1) * 100 - COST if o > target else sp * rr - COST, "목표"
        if be_at and h >= entry * (1 + be_at / 100):
            stop = max(stop, entry * 1.0)
    return (bars[-1][4] / entry - 1) * 100 - COST, "마감"


def run(data, k, **kw):
    sel_kw = {x: kw.pop(x) for x in ("extra", "relax", "key") if x in kw}
    out = []
    days = sorted({d for v in data.values() for d in v})
    for day in days:
        snaps = []
        for c in universe(day):
            bars = data.get(c, {}).get(day)
            if bars:
                x = snap(c, day, bars, k)
                if x:
                    snaps.append(x)
        if len(snaps) < 50:
            continue
        s, tier = choose(snaps, **sel_kw)
        if not s:
            out.append((day, None, tier, 0.0, "쉼"))
            continue
        r = simulate(s, data[s["code"]][day], k, **kw)
        if r:
            out.append((day, s["name"], tier, r[0], r[1]))
    return out


def stats(rows):
    tr = [r for r in rows if r[1]]
    p = [r[3] for r in tr]
    if not p:
        return "거래 없음"
    w = [x for x in p if x > 0]; l = [x for x in p if x <= 0]
    eq = mx = dd = 0.0
    for x in p:
        eq += x; mx = max(mx, eq); dd = max(dd, mx - eq)
    h = len(p) // 2
    pf = sum(w) / -sum(l) if l and sum(l) else float("inf")
    return (f"{len(p):>2}회 승률{len(w)/len(p)*100:4.0f}% 평균{st.mean(p):+5.2f}% 합계{sum(p):+6.1f}% "
            f"PF{pf:4.2f} MDD{dd:5.1f}% 전반{sum(p[:h]):+6.1f} 후반{sum(p[h:]):+6.1f}")


if __name__ == "__main__":
    for iv, ks in (("2m", (2, 3)), ("5m", (1,))):
        data = load(iv)
        for k in ks:
            print(f"\n=== {iv} k={k} (판단 {['','09:0%d' % (int(iv[0])*k)][1] if int(iv[0])*k < 10 else '09:%d' % (int(iv[0])*k)}) ===")
            variants = {
                "현재 v2": {},
                "갭 10% 초과 제외": dict(extra=lambda s: s["gap"] <= 10),
                "시초 고점서 2%↑ 밀림 제외": dict(extra=lambda s: s["pull"] <= 2),
                "갭10%·밀림2% 둘 다": dict(extra=lambda s: s["gap"] <= 10 and s["pull"] <= 2),
                "시총 30조 이상 제외": dict(extra=lambda s: s["mcap"] < 3e13),
                "정규 없으면 쉼": dict(relax=False),
                "손절 고정 3%": dict(stop_rule="fix3"),
                "손익비 1.5": dict(rr=1.5),
                "손익비 3": dict(rr=3.0),
                "+2%에 본전 손절": dict(be_at=2.0),
                "11:00 시간청산": dict(time_exit="1100"),
                "13:00 시간청산": dict(time_exit="1300"),
            }
            for name, kw in variants.items():
                print(f"{name:<18} {stats(run(data, k, **kw))}")
