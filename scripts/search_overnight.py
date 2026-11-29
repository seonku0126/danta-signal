"""오버나이트(종가 매수 → 다음 날 시가/종가 매도) 후보 탐색. 네이버 일봉, 앞 2/3 설계 · 뒤 1/3 검증."""
import sys, itertools, statistics as st
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import review as R
COST=0.35
def t(x): return st.mean(x)/(st.stdev(x)/len(x)**.5) if len(x)>2 and st.stdev(x) else 0
cal=[b["d"] for b in R.daily["005930"]]
days=cal[25:-1]
# 날짜별 후보: 그날 거래대금 상위 400 (그날 장 마감 시점에 알 수 있는 정보)
feat={}
for i,d in enumerate(days):
    nd=cal[cal.index(d)+1]; rows=[]
    for c,bs in R.daily.items():
        s=R.stocks.get(c,{})
        if s.get("type","stock")!="stock" or s.get("mcap",0)<5e10 or any(w in s.get("name","") for w in R.EXCL): continue
        j=R.didx[c].get(d); 
        if j is None or j<21 or j+1>=len(bs) or bs[j+1]["d"]!=nd: continue
        b,p,n=bs[j],bs[j-1],bs[j+1]
        if b["c"]<1000 or not p["c"] or b["h"]==b["l"]: continue
        val=b["v"]*(b["h"]+b["l"]+b["c"])/3; avg=sum(x["v"]*(x["h"]+x["l"]+x["c"])/3 for x in bs[j-20:j])/20
        rows.append(dict(val=val,rv=val/avg if avg else 0,ret=(b["c"]/p["c"]-1)*100,pos=(b["c"]-b["l"])/(b["h"]-b["l"]),
            on=(n["o"]/b["c"]-1)*100, d1=(n["c"]/b["c"]-1)*100, uplim=b["c"]>=p["c"]*1.295))
    rows.sort(key=lambda r:-r["val"]); feat[d]=rows[:400]
D=sorted(feat); cut=int(len(D)*2/3); tr,te=D[:cut],D[cut:]
print(f"설계 {tr[0]}~{tr[-1]} {len(tr)}일 / 검증 {te[0]}~{te[-1]} {len(te)}일")
res=[]
for lo,hi,pmin,rvmin,exitk,topn in itertools.product((-30,-10,-5,0,3,5,10,20),(0,3,5,10,20,30),(0,0.5,0.8,0.95),(0,1.5,3),("on","d1"),(400,50,10)):
    if lo>=hi: continue
    f=lambda r,lo=lo,hi=hi,pmin=pmin,rvmin=rvmin: lo<r["ret"]<=hi and r["pos"]>=pmin and r["rv"]>=rvmin and not r["uplim"]
    def get(ds,f=f,topn=topn,exitk=exitk):
        out=[]
        for d in ds:
            pool=[r for r in feat[d][:topn] if f(r)]
            out+= [r[exitk]-COST for r in pool]
        return out
    a=get(tr)
    if len(a)<150: continue
    res.append((st.mean(a),t(a),len(a),(lo,hi,pmin,rvmin,exitk,topn),get))
res.sort(key=lambda r:-r[0])
print(f"후보 {len(res)}개, 설계 상위 15개 → 검증")
for m,tt,n,p,g in res[:15]:
    b=g(te); print(f"상승률 {p[0]}~{p[1]}% 종가위치≥{p[2]} 거래대금배수≥{p[3]} 매도:{'다음날 시가' if p[4]=='on' else '다음날 종가'} 상위{p[5]} | 설계 {m:+.2f}% t{tt:+.1f} n{n} | 검증 {st.mean(b) if b else 0:+.2f}% t{t(b):+.1f} n{len(b)}")
# 참고: 아무 조건 없이 상위 400 전체
for k in ("on","d1"):
    a=[r[k] for d in D for r in feat[d]]; print(f"[기준] 상위400 전체 {k}: 비용 전 평균 {st.mean(a):+.3f}%")
