"""종목 선정 개선용 후보 특징표 (2026-12-02).

09:05 판단 시점에 정규 조건(상승률 +2~15%, VWAP·시가 위)을 통과한 모든 후보(시총 500억 이상, 주가 1,000원 이상)에
특징값과 '현재 청산 규칙(VWAP 손절 2~4%, 목표 손절폭×2, 10:30 청산)'으로 샀다면의 결과를 붙인다.
출력: .cache/select_{iv}_{k}.json  (iv=5m k=1 → 09:05, iv=2m k=2 → 09:04, k=3 → 09:06)
"""
from __future__ import annotations
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review as R  # noqa: E402
from exit_search import sim  # noqa: E402

REG = R.TIERS[0][1]


def daily_feats(code, day):
    i = R.didx.get(code, {}).get(day)
    if i is None or i < 21:
        return None
    d = R.daily[code]
    p1, p2 = d[i - 1], d[i - 2]
    past = d[i - 21:i - 1]
    val = lambda b: b["v"] * (b["h"] + b["l"] + b["c"]) / 3
    avg20 = sum(val(b) for b in past) / len(past)
    hi20 = max(b["h"] for b in d[i - 20:i])
    return dict(
        prev_ret=(p1["c"] / p2["c"] - 1) * 100 if p2["c"] else 0,          # 전일 등락
        ret5=(p1["c"] / d[i - 6]["c"] - 1) * 100 if d[i - 6]["c"] else 0,   # 최근 5일 등락
        ret20=(p1["c"] / d[i - 21]["c"] - 1) * 100 if d[i - 21]["c"] else 0,
        prev_vol_ratio=val(p1) / avg20 if avg20 else 0,                      # 전일 거래대금 / 20일 평균
        prev_close_loc=(p1["c"] - p1["l"]) / (p1["h"] - p1["l"]) if p1["h"] > p1["l"] else 0.5,  # 전일 종가 위치
        avg20=avg20,
        hi20=hi20,
    )


def build(iv, k):
    data = R.load(iv)
    days = sorted({d for v in data.values() for d in v})
    rows = []
    for day in days:
        uni = R.universe(day)
        xs = []
        for rank, c in enumerate(uni):
            bars = data.get(c, {}).get(day)
            if not bars:
                continue
            x = R.snap(c, day, bars, k)
            if not x:
                continue
            x["uni_rank"] = rank
            x["bars"] = bars
            xs.append(x)
        if len(xs) < 50:
            continue
        cands = [x for x in xs if REG(x)]
        # 그날 정규 후보 안에서 거래대금 순위 (현재 규칙의 1순위 기준)
        for r, x in enumerate(sorted(cands, key=lambda s: -s["total"])):
            x["val_rank"] = r
        n_reg = len(cands)
        for x in cands:
            df = daily_feats(x["code"], day)
            if not df:
                continue
            done = x["bars"][:k]
            o, hi, lo, price = x["o"], x["hi"], min(b[3] for b in done), x["price"]
            after = x["bars"][k:]
            if not after:
                continue
            out = sim(x, after)                                  # 현재 청산 규칙 10:30은 아래에서 별도
            out1030 = sim(x, after, tx="1030")
            e = after[0][1]
            rows.append(dict(
                day=day, code=x["code"], name=x["name"], mcap=x["mcap"], n_reg=n_reg, val_rank=x["val_rank"],
                flu=x["flu"], gap=x["gap"], pull=x["pull"],
                vwap_dist=(price / x["vwap"] - 1) * 100,            # VWAP 대비 위치
                open_dist=(price / o - 1) * 100,                    # 시가 대비 상승
                range_pct=(hi - lo) / o * 100,                      # 장 초반 변동폭
                close_loc=(price - lo) / (hi - lo) if hi > lo else 0.5,  # 초반 고저 중 현재 위치
                value=x["total"], turn=x["total"] / x["mcap"] if x["mcap"] else 0,
                surge=x["total"] / df["avg20"] if df["avg20"] else 0,     # 초반 거래대금 / 20일 평균 '하루' 대금
                hi20_dist=(price / df["hi20"] - 1) * 100,           # 20일 고점 대비
                prev_ret=df["prev_ret"], ret5=df["ret5"], ret20=df["ret20"],
                prev_vol_ratio=df["prev_vol_ratio"], prev_close_loc=df["prev_close_loc"],
                uni_rank=x["uni_rank"], entry_gap=(e / price - 1) * 100,
                ret=out1030, ret_hold=out,
                mfe=(max(b[2] for b in after if b[0] < "1030") / e - 1) * 100 if any(b[0] < "1030" for b in after) else 0,
            ))
    return rows


if __name__ == "__main__":
    C = Path(__file__).resolve().parent.parent / ".cache"
    for iv, k in (("5m", 1), ("2m", 2), ("2m", 3)):
        rows = build(iv, k)
        (C / f"select_{iv}_{k}.json").write_text(json.dumps(rows, ensure_ascii=False))
        days = sorted({r["day"] for r in rows})
        print(iv, k, "후보", len(rows), "일수", len(days), "하루 평균", round(len(rows) / len(days), 1))
