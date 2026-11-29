"""전략 후보 탐색 (2026-11-30). 과최적화를 막기 위해 기간을 둘로 나눠서 본다.

- 설계 구간: 5분봉 60거래일 중 앞 40일. 검증 구간: 뒤 20일.
- 종목 하나만 고르지 않고, 조건을 만족하는 후보 전체의 1회 평균으로 평가한다(표본이 커서 덜 흔들림).
- 비용 0.35% 차감. 같은 봉에서 손절·목표 모두 닿으면 손절.
"""
from __future__ import annotations
import sys, itertools, statistics as st
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import review as R

COST = 0.35


def tstat(x):
    return st.mean(x) / (st.stdev(x) / len(x) ** 0.5) if len(x) > 2 and st.stdev(x) else 0.0


def exit_from(bars, j, entry, tgt, stop, t_end):
    """j번째 봉부터 보유. tgt/stop은 % (None이면 없음)."""
    up = entry * (1 + tgt / 100) if tgt else None
    dn = entry * (1 - stop / 100) if stop else None
    for b in bars[j:]:
        t, o, h, l = b[0], b[1], b[2], b[3]
        if t >= t_end:
            return (o / entry - 1) * 100
        if dn and l <= dn:
            return (min(o, dn) / entry - 1) * 100
        if up and h >= up:
            return (max(o, up) / entry - 1) * 100
    return (bars[-1][4] / entry - 1) * 100


def vwap_upto(bars, j):
    pv = sum((b[2] + b[3] + b[4]) / 3 * b[5] for b in bars[:j]); v = sum(b[5] for b in bars[:j])
    return pv / v if v else bars[j - 1][4]


def build(data):
    days = sorted({d for v in data.values() for d in v})
    out = {}
    for day in days:
        rows = []
        for c in R.universe(day):
            b = data.get(c, {}).get(day)
            if not b or b[0][0] != "0900" or len(b) < 60:
                continue
            p = R.prev_day(c, day)
            s = R.stocks.get(c, {})
            if not p or s.get("mcap", 0) < 5e10 or b[0][1] < 1000:
                continue
            rows.append((c, p["c"], b))
        if len(rows) >= 50:
            out[day] = rows
    return out


# ── 전략 계열 ────────────────────────────────────────────
def fam_momentum(rows, k, flu_lo, flu_hi, tgt, stop, t_end):
    """k봉 뒤 상승률 구간 + VWAP·시가 위 → 다음 봉 시가 매수."""
    res = []
    for c, prev, b in rows:
        price = b[k - 1][4]; flu = (price / prev - 1) * 100
        if flu_lo <= flu <= flu_hi and price >= vwap_upto(b, k) and price >= b[0][1]:
            res.append(exit_from(b, k, b[k][1], tgt, stop, t_end) - COST)
    return res


def fam_pullback(rows, k, flu_lo, dip, tgt, stop, t_end, last="1100"):
    """k봉 뒤 +flu_lo% 이상 강한 종목에, VWAP 대비 dip% 아래 지정가 매수(last 전까지)."""
    res = []
    for c, prev, b in rows:
        price = b[k - 1][4]
        if (price / prev - 1) * 100 < flu_lo or price < vwap_upto(b, k):
            continue
        for j in range(k, len(b)):
            if b[j][0] > last:
                break
            lim = vwap_upto(b, j) * (1 - dip / 100)
            if b[j][3] <= lim:
                entry = min(b[j][1], lim)
                # 같은 봉에서 손절 닿았는지(보수적): 진입 봉 저가가 손절 아래면 손절
                if stop and b[j][3] <= entry * (1 - stop / 100):
                    res.append(-stop - COST)
                else:
                    res.append(exit_from(b, j + 1, entry, tgt, stop, t_end) - COST)
                break
    return res


def fam_gapdown(rows, gap_max, tgt, stop, t_end):
    """갭 하락(gap ≤ gap_max%) 후 첫 5분봉이 양봉이면 다음 봉 매수."""
    res = []
    for c, prev, b in rows:
        g = (b[0][1] / prev - 1) * 100
        if g <= gap_max and b[0][4] > b[0][1]:
            res.append(exit_from(b, 1, b[1][1], tgt, stop, t_end) - COST)
    return res


def grid():
    for k, lo, hi, tg, sp, te in itertools.product((1, 2, 3, 6), (2, 4), (8, 15), (1, 2, 3, None), (1.5, 2, 3), ("1000", "1100", "1520")):
        yield f"모멘텀 k{k} {lo}~{hi}% 목표{tg} 손절{sp} {te}", lambda r, a=(k, lo, hi, tg, sp, te): fam_momentum(r, *a)
    for k, lo, dp, tg, sp, te in itertools.product((3, 6), (3, 5), (0, 1, 2), (1, 2, 3), (1.5, 2, 3), ("1100", "1300", "1520")):
        yield f"눌림목 k{k} +{lo}% VWAP-{dp}% 목표{tg} 손절{sp} {te}", lambda r, a=(k, lo, dp, tg, sp, te): fam_pullback(r, *a)
    for g, tg, sp, te in itertools.product((-3, -5), (1, 2, 3, None), (1.5, 2, 3), ("1000", "1100", "1520")):
        yield f"갭하락반등 {g}% 목표{tg} 손절{sp} {te}", lambda r, a=(g, tg, sp, te): fam_gapdown(r, *a)


if __name__ == "__main__":
    data = R.load("5m")
    P = build(data)
    days = sorted(P)
    train, test = days[:40], days[40:]
    print(f"설계 {train[0]}~{train[-1]} ({len(train)}일) / 검증 {test[0]}~{test[-1]} ({len(test)}일)")
    results = []
    for name, f in grid():
        tr = [x for d in train for x in f(P[d])]
        if len(tr) < 100:
            continue
        results.append((st.mean(tr), tstat(tr), len(tr), name, f))
    results.sort(key=lambda r: -r[0])
    print(f"후보 {len(results)}개 중 설계 구간 상위 15개와 검증 결과")
    for m, t, n, name, f in results[:15]:
        te = [x for d in test for x in f(P[d])]
        print(f"{name:<44} 설계 평균{m:+.2f}% t{t:+.1f} n{n:4d} | 검증 평균{st.mean(te):+.2f}% t{tstat(te):+.1f} n{len(te)}")
