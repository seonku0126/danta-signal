"""청산 방식 탐색 (2026-12-02). 진입은 현재 주 규칙(09:05 판단, 첫 봉 포함 거래대금 1위, 시총 30조↑ 제외) 그대로.

배경: 고른 종목은 대부분 진입 후 한 번은 오르지만(플러스 없음 3~9%), +1%를 못 넘는 경우가 약 1/4.
→ 작은 목표, 본전 손절, 추적 손절, 절반 익절, 시간 청산 조합을 비교.
평가: 5분봉 60일을 앞 40일(설계)·뒤 18일(검증)로 나누고, 2분봉 28일(09:04·09:06)로 한 번 더 확인.
같은 봉에서 손절·목표가 모두 닿으면 손절(보수적). 봉 안에서 본전·추적 손절로 올린 손절은 다음 봉부터 적용.
비용 0.35%. 절반 익절은 두 부분 각각 비용 절반씩.
"""
from __future__ import annotations
import itertools, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review as R  # noqa: E402

COST = 0.35


def picks(iv, k, cap=3e13):
    data = R.load(iv)
    days = sorted({d for v in data.values() for d in v})
    out = []
    for day in days:
        xs = []
        for c in R.universe(day):
            b = data.get(c, {}).get(day)
            if b:
                x = R.snap(c, day, b, k)
                if x:
                    xs.append(x)
        if len(xs) < 50:
            continue
        s, _ = R.choose(xs, key="total", extra=lambda s: s["mcap"] < cap)
        if s and len(data[s["code"]][day]) > k:
            out.append((day, s, data[s["code"]][day][k:]))
    return out


def sim(s, bars, stop="vwap", tgt=("rr", 2.0), be=None, trail=None, half=None, tx="1520"):
    """stop: 'vwap'(VWAP-0.5%, 2~4%) 또는 고정 %. tgt: ('rr', 배수) 또는 ('pct', %) 또는 None.
    be: +x% 닿으면 손절을 본전(+0.1%)으로. trail: (발동 %, 폭 %) 고점 대비 폭만큼 내려오면 청산.
    half: +x%에서 절반 익절(나머지는 같은 규칙으로). tx: 시간 청산 HHMM."""
    e = bars[0][1]
    sp = min(max((e - s["vwap"]) / e * 100 + 0.5, 2.0), 4.0) if stop == "vwap" else float(stop)
    st = e * (1 - sp / 100)
    tg = None if tgt is None else e * (1 + (sp * tgt[1] if tgt[0] == "rr" else tgt[1]) / 100)
    hp = e * (1 + half / 100) if half else None
    hi = e
    parts, w = [], 1.0
    for b in bars:
        t, o, h, l, c = b[0], b[1], b[2], b[3], b[4]
        if t >= tx or t >= "1520":
            parts.append((w, (o / e - 1) * 100)); w = 0; break
        if l <= st:
            parts.append((w, (min(o, st) / e - 1) * 100)); w = 0; break
        if hp and w == 1.0 and h >= hp:
            parts.append((0.5, (max(o, hp) / e - 1) * 100)); w = 0.5
        if tg and h >= tg:
            parts.append((w, (max(o, tg) / e - 1) * 100)); w = 0; break
        hi = max(hi, h)
        if be and hi >= e * (1 + be / 100):
            st = max(st, e * 1.001)
        if trail and hi >= e * (1 + trail[0] / 100):
            st = max(st, hi * (1 - trail[1] / 100))
    if w:
        parts.append((w, (bars[-1][4] / e - 1) * 100))
    return sum(wt * p for wt, p in parts) - COST


def stats(p):
    if not p:
        return dict(n=0, avg=0, sum=0, win=0, pf=0)
    w = [x for x in p if x > 0]; l = [x for x in p if x <= 0]
    return dict(n=len(p), avg=sum(p) / len(p), sum=sum(p), win=len(w) / len(p) * 100,
                pf=sum(w) / -sum(l) if l and sum(l) else 99, aw=sum(w) / len(w) if w else 0,
                al=sum(l) / len(l) if l else 0)


GRID = dict(
    stop=["vwap", 1.0, 1.5, 2.0, 3.0],
    tgt=[None, ("pct", 1.0), ("pct", 1.5), ("pct", 2.0), ("pct", 3.0), ("rr", 1.0), ("rr", 1.5), ("rr", 2.0)],
    be=[None, 1.0, 1.5],
    trail=[None, (1.5, 1.0), (2.0, 1.0), (3.0, 1.5)],
    half=[None, 1.0, 1.5],
    tx=["1000", "1030", "1100", "1520"],
)


def label(kw):
    st = "VWAP손절(2~4%)" if kw["stop"] == "vwap" else f"손절 -{kw['stop']:g}%"
    tg = "목표 없음" if kw["tgt"] is None else (f"목표 +{kw['tgt'][1]:g}%" if kw["tgt"][0] == "pct"
                                             else f"목표 손절폭×{kw['tgt'][1]:g}")
    xs = [st, tg]
    if kw["be"]: xs.append(f"+{kw['be']:g}%에 본전손절")
    if kw["trail"]: xs.append(f"+{kw['trail'][0]:g}%부터 고점-{kw['trail'][1]:g}% 추적")
    if kw["half"]: xs.append(f"+{kw['half']:g}% 절반익절")
    xs.append(f"{kw['tx'][:2]}:{kw['tx'][2:]} 청산" if kw["tx"] != "1520" else "15:20 청산")
    return " · ".join(xs)


if __name__ == "__main__":
    p5 = picks("5m", 1)
    p2a = picks("2m", 2)
    p2b = picks("2m", 3)
    cut = p5[39][0]   # 앞 40일 = 설계
    keys = list(GRID)
    rows = []
    for vals in itertools.product(*GRID.values()):
        kw = dict(zip(keys, vals))
        if kw["tgt"] and kw["half"] and kw["tgt"][0] == "pct" and kw["tgt"][1] <= kw["half"]:
            continue
        r5 = [(d, sim(s, b, **kw)) for d, s, b in p5]
        des = stats([x for d, x in r5 if d <= cut]); val = stats([x for d, x in r5 if d > cut])
        a = stats([sim(s, b, **kw) for d, s, b in p2a]); c = stats([sim(s, b, **kw) for d, s, b in p2b])
        rows.append(dict(kw=kw, label=label(kw), des=des, val=val, all5=stats([x for _, x in r5]), m04=a, m06=c))
    cur = next(r for r in rows if r["kw"] == dict(stop="vwap", tgt=("rr", 2.0), be=None, trail=None, half=None, tx="1030"))
    rows.sort(key=lambda r: -r["des"]["avg"])
    top = rows[:20]
    def f(s): return f"{s['n']:>2}회 평균{s['avg']:+5.2f} 승률{s['win']:3.0f}% PF{s['pf']:4.2f}"
    print("현재 주 규칙:", cur["label"]); print("  설계", f(cur["des"]), "| 검증", f(cur["val"]), "| 2m09:04", f(cur["m04"]), "| 2m09:06", f(cur["m06"]))
    print("\n설계 구간 평균 상위 20 → 검증")
    for r in top:
        print(f"{r['label']}\n  설계 {f(r['des'])} | 검증 {f(r['val'])} | 2m09:04 {f(r['m04'])} | 2m09:06 {f(r['m06'])}")
    # 모든 구간 플러스인 규칙 중 최저 평균이 가장 높은 것 (견고성 기준)
    robust = sorted(rows, key=lambda r: -min(r["des"]["avg"], r["val"]["avg"], r["m04"]["avg"], r["m06"]["avg"]))[:10]
    print("\n네 구간 중 가장 나쁜 구간 평균이 가장 높은 10개")
    for r in robust:
        print(f"{r['label']}\n  설계 {f(r['des'])} | 검증 {f(r['val'])} | 2m09:04 {f(r['m04'])} | 2m09:06 {f(r['m06'])}")
    print(f"\n총 {len(rows)}개 규칙, 설계 {cut} 이전 / 검증 이후")
    Path(__file__).resolve().parent.parent.joinpath(".cache", "exit_search.json").write_text(
        json.dumps([dict(label=r["label"], kw=r["kw"], des=r["des"], val=r["val"], m04=r["m04"], m06=r["m06"],
                         all5=r["all5"]) for r in rows], ensure_ascii=False, default=str))
