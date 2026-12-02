"""GitHub Actions 실행기(gh.Live) 하루 모의 실행: 12-01~ 주 규칙(시총 30조↑ 제외 + 10:30 시간 청산) 확인."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import danta.gh as G
from danta.config import Config

DAY = "20261130"


class Clock:
    t = datetime(2026, 11, 30, 8, 40)


def fake_now():
    return Clock.t


def fake_sleep(sec):
    Clock.t += timedelta(seconds=max(sec, 0.5))


def fake_wait_until(t):
    Clock.t = max(Clock.t, t)


def mk_bars(base, path):
    """path: [(HHMM, o, h, l, c, v)]"""
    return [dict(t=t, o=o, h=h, l=l, c=c, v=v) for t, o, h, l, c, v in path]


def minute_series(p0, upto_hhmm_end="1530", drift=0.0, bump=None):
    out, t, p = [], datetime(2026, 11, 30, 9, 0), p0
    while t.strftime("%H%M") <= upto_hhmm_end:
        hm = t.strftime("%H%M")
        o = p
        p = p * (1 + drift)
        if bump and hm in bump:
            p = bump[hm]
        out.append((hm, o, max(o, p) * 1.001, min(o, p) * 0.999, p, 50000))
        t += timedelta(minutes=1)
    return out


# BIG: 시총 100조, 거래대금 압도적 1위. SMALL: 시총 1조, 조건 통과, 10:30까지 천천히 상승 후 10:30 봉 시가 10,250.
BIG = mk_bars(0, minute_series(200000, drift=0.0002))
SMALL = mk_bars(0, minute_series(10000, drift=0.00006, bump={"1029": 10250}))
for b in SMALL:          # 손절·목표에 안 닿게 범위 좁힘
    b["h"], b["l"] = max(b["o"], b["c"]), min(b["o"], b["c"])
for b in BIG:
    b["h"], b["l"] = max(b["o"], b["c"]), min(b["o"], b["c"])
BARS = {"000660": BIG, "111110": SMALL}
ROWS = [
    dict(code="000660", name="대형반도체", type="stock", price=200000 * 1.04, flu=4.0, value=9e11, mcap=1e14, trading=True),
    dict(code="111110", name="중형전자", type="stock", price=10000 * 1.05, flu=5.0, value=5e10, mcap=1e12, trading=True),
]


class FakeNaver:
    def ranking(self, kind, pages=1):
        hm = Clock.t.strftime("%H%M")
        out = []
        for r in ROWS:
            bars = [b for b in BARS[r["code"]] if b["t"] <= hm]
            r = dict(r)
            if bars:
                prev = r["price"] / (1 + r["flu"] / 100)
                r["price"] = bars[-1]["c"] * 1.0
                # 시가 기준 상승률 유지: 전일 종가 = 첫 봉 시가 / 1.03
                prev = BARS[r["code"]][0]["o"] / 1.03
                r["flu"] = (r["price"] / prev - 1) * 100
            out.append(r)
        return out

    def minutes(self, code, day, a, b):
        hm = Clock.t.strftime("%H%M")
        return [x for x in BARS.get(code, []) if a <= x["t"] <= min(b, hm)]

    def basic(self, code):
        return {"closePrice": str(BARS[code][-1]["c"])}

    def pmap(self, fn, items):
        return [fn(x) for x in items]


class FakeTg:
    def __init__(self):
        self.sent = []

    def send(self, html):
        self.sent.append(html)


def setup(tmp_path, monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(G, "DATA", tmp_path)
    monkeypatch.setattr(G, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(G, "now", fake_now)
    monkeypatch.setattr(G, "wait_until", fake_wait_until)
    monkeypatch.setattr(G._time, "sleep", fake_sleep)
    Clock.t = datetime(2026, 11, 30, 8, 40)
    live = G.Live(Config())
    live.nv, live.tg = FakeNaver(), FakeTg()
    live.premarket = lambda: []
    live.market_open = lambda: Clock.t.hour >= 9
    live.archive_minutes = lambda: None
    live.wait_bar = lambda *a, **k: True
    return live


def test_new_rule_excludes_bigcap_and_exits_1030(tmp_path, monkeypatch):
    live = setup(tmp_path, monkeypatch)
    live.morning()
    pick = [m for m in live.tg.sent if "오늘의 종목" in m][0]
    assert "중형전자" in pick and "30조 이상 제외" in pick and "10:30 남아" in pick
    t = live.store.trades()[0]
    assert t["name"] == "중형전자" and "10:30 시간 청산" in t["exit_reason"]
    assert Clock.t.strftime("%H%M") < "1035"                     # 10:30 직후 종료
    sh = live.state["shadow"]
    assert sh["v2"]["name"] == "대형반도체" and sh["v2"]["end"] == "1520"
    assert sh["hold1520"]["name"] == "중형전자"
    # 오후 작업: 추적 없이 리포트 + 비교 기록
    live2 = G.Live(Config())
    live2.nv, live2.tg = FakeNaver(), FakeTg()
    live2.archive_full = lambda: None
    Clock.t = datetime(2026, 11, 30, 14, 30)
    live2.afternoon()
    rep = live2.tg.sent[-1]
    assert "비교 기록" in rep and "11-30 규칙" in rep and "15:20까지 보유했다면" in rep
    assert {r["variant"] for r in live2.store.shadows()} == {"v2", "early", "hold1520", "top3open"}


def test_old_rule_still_available(tmp_path, monkeypatch):
    live = setup(tmp_path, monkeypatch, MAX_MCAP_JO="0", TIME_EXIT="")
    G.Config  # noqa
    live.cfg = Config()
    live.morning()
    pick = [m for m in live.tg.sent if "오늘의 종목" in m][0]
    assert "대형반도체" in pick and "15:20 남아" in pick
    assert "exit1030" in live.state["shadow"] and "v2" not in live.state["shadow"]
