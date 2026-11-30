"""조기 포착 + 대형주 쏠림 대안 백테스트 (2026-11-30). 데이터: .cache/hist (야후 2분봉 30거래일).

비교:
- 시점: 09:04 고정(현재와 가장 가까움) / 조기 포착(09:02에 조건 만족 종목 있으면 바로, 없으면 09:04) / 09:06 고정
- 순위: 거래대금 1위(현재, total) / 시총 10조·30조 이상 제외 / 회전율(거래대금÷시총) 1위 / 전일 대비 급증(거래대금÷전일 거래대금) 1위
- 청산: 현재(손절폭×2, 15:20) / 10:30 시간 청산
review.py의 snap·universe·simulate를 그대로 씀. 비용 0.35%.
"""
from __future__ import annotations
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review as R  # noqa: E402

data = R.load("2m")
days = sorted({d for v in data.values() for d in v})

# 날짜별·k별 스냅샷 미리 계산
snaps = {}
for day in days:
    uni = R.universe(day)
    for k in (1, 2, 3):
        xs = []
        for c in uni:
            bars = data.get(c, {}).get(day)
            if bars:
                x = R.snap(c, day, bars, k)
                if x:
                    x["turn"] = x["total"] / x["mcap"] if x["mcap"] else 0
                    x["surge"] = x["total"] / x["prev_value"] if x["prev_value"] else 0
                    xs.append(x)
        snaps[(day, k)] = xs if len(xs) >= 50 else []

REG = R.TIERS[0][1]
RANKS = {
    "거래대금 1위(현재)": dict(key="total"),
    "시총 30조↑ 제외": dict(key="total", extra=lambda s: s["mcap"] < 3e13),
    "시총 10조↑ 제외": dict(key="total", extra=lambda s: s["mcap"] < 1e13),
    "회전율 1위": dict(key="turn"),
    "전일 대비 급증 1위": dict(key="surge"),
}
TIMES = {"09:04 고정": "fix2", "조기 포착(09:02→09:04)": "early", "09:06 고정": "fix3"}
EXITS = {"현재 청산": {}, "10:30 청산": dict(time_exit="1030")}


def pick(day, mode, sel):
    if mode == "early":
        xs = snaps[(day, 1)]
        pool = [s for s in xs if REG(s) and (sel.get("extra") is None or sel["extra"](s))]
        if pool:
            return max(pool, key=lambda s: s[sel["key"]]), 1
        k = 2
    else:
        k = int(mode[-1])
    xs = snaps[(day, k)]
    if not xs:
        return None, k
    s, _ = R.choose(xs, **sel)
    return s, k


def run(mode, sel, ex):
    rows = []
    for day in days:
        s, k = pick(day, mode, sel)
        if not s:
            continue
        r = R.simulate(s, data[s["code"]][day], k, **ex)
        if r:
            rows.append((day, s["name"], k, r[0], s["mcap"]))
    return rows


def summ(rows):
    p = [r[3] for r in rows]
    n = len(p); h = n // 2
    w = sum(1 for x in p if x > 0)
    big = sum(1 for r in rows if r[4] >= 3e13)
    return dict(n=n, win=w / n * 100 if n else 0, avg=sum(p) / n if n else 0, sum=sum(p),
                first=sum(p[:h]), second=sum(p[h:]), big=big,
                early=sum(1 for r in rows if r[2] == 1))


out = {}
for tn, tm in TIMES.items():
    for rn, sel in RANKS.items():
        for en, ex in EXITS.items():
            rows = run(tm, sel, ex)
            s = summ(rows)
            out[f"{tn}|{rn}|{en}"] = dict(stats=s, curve=[[r[0], r[3], r[1]] for r in rows])
            print(f"{tn:<20} {rn:<14} {en:<8} {s['n']:>2}회 승률{s['win']:4.0f}% 평균{s['avg']:+5.2f}% "
                  f"합계{s['sum']:+6.1f}% 전반{s['first']:+6.1f} 후반{s['second']:+6.1f} "
                  f"30조↑{s['big']:>2} 09:02진입{s['early']:>2}")
Path(__file__).resolve().parent.parent.joinpath(".cache", "early_bigcap.json").write_text(
    json.dumps(out, ensure_ascii=False))
