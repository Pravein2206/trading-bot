"""Day-trading versions on hourly Bitcoin candles. Same fake RM100, half-balance limit and 0.2% cost as the trend bot.
Usage: python day_backtest.py PRICES_DIR
Always out of the market by the end of the day (day starts 8am Malaysian time = 00:00 UTC).
Decisions use finished hourly closes; fills are at the next hourly open."""
import sys, numpy as np, pandas as pd
CAP, COST = .5, .002
def load(d):
    a=pd.read_csv(f"{d}/btc/data/historical/btcusd_bitstamp_1min_2012-2025.csv.gz",usecols=["timestamp","open","close"])
    b=pd.read_csv(f"{d}/btc/data/updates/btcusd_bitstamp_1min_latest.csv",usecols=["timestamp","open","close"])
    m=pd.concat([a,b]).drop_duplicates("timestamp"); m=m[m.timestamp>=1512086400]
    m.index=pd.to_datetime(m.timestamp,unit="s",utc=True); return m.resample("1h").agg({"open":"first","close":"last"}).dropna()
def run(h,rule,p,stop,begin,end,cost=COST):
    O=h.open.values;C=h.close.values;H=h.index.hour.values
    i0,i1=h.index.searchsorted(pd.Timestamp(begin,tz="UTC")),h.index.searchsorted(pd.Timestamp(end,tz="UTC"))
    s=pd.Series(C); f=sl=None
    if rule=="cross": f,sl=s.rolling(p[0]).mean().values,s.rolling(p[1]).mean().values
    if rule=="dip": sl=s.rolling(24).mean().values
    cash=100.;q=0.;buy=0.;spent=0.;pend=None;T=[];eq=np.empty(i1-i0);fees=0.;done=False;hi=lo=0.
    for i in range(i0,i1):
        o=O[i];c=C[i];hr=H[i]
        if pend=="b": spent=min(cash,CAP*cash);q=spent*(1-cost)/o;fees+=spent*cost;cash-=spent;buy=o;done=True
        elif pend: g=q*o;fees+=g*cost;cash+=g*(1-cost);T.append((g*(1-cost)-spent,h.index[i]));q=0.
        pend=None; eq[i-i0]=cash+q*c
        if hr==0: done=False;hi=max(o,c);lo=min(o,c)
        if rule=="range" and 0<hr<p[0]: hi=max(hi,c);lo=min(lo,c)
        last=hr==23
        if q:
            x=last or c<=buy*(1-stop)
            if rule=="range": x=x or c<lo
            if rule=="cross": x=x or f[i]<=sl[i]
            if rule=="dip": x=x or c>=sl[i]
            if x: pend="s"
        elif not last:
            if rule=="range" and hr>=p[0] and hr<20 and not done and c>hi: pend="b"
            if rule=="momentum" and hr==p[0] and c>C[i-p[1]]: pend="b"
            if rule=="cross" and hr<20 and f[i]>sl[i] and f[i-1]<=sl[i-1]: pend="b"
            if rule=="dip" and hr<20 and c<=sl[i]*(1-p[0]): pend="b"
    if q: eq[-1]-=q*C[i1-1]*cost
    pk=np.maximum.accumulate(np.maximum(eq,100)); n=len(T)
    return dict(ret=round(100*(eq[-1]/100-1),2),dd=round(100*(eq/pk-1).min(),2),trades=n,win=round(100*sum(t[0]>0 for t in T)/max(n,1),1),fees=round(fees,2)),T,eq
RULES=[("range",(n,)) for n in(2,3,4,6,8)]+[("momentum",(a,b)) for a in(0,4,8,12) for b in(6,24)]+[("cross",p) for p in((3,12),(5,20),(8,24),(10,50))]+[("dip",(x,)) for x in(.005,.01,.02)]
A,S,Z="2018-01-01","2025-12-26","2026-12-25"
if __name__=="__main__":
    h=load(sys.argv[1]);R=[]
    for r,p in RULES:
        for st in(.01,.02,.03):
            a=run(h,r,p,st,A,S)[0];b=run(h,r,p,st,S,Z)[0];n=run(h,r,p,st,A,S,0)[0]["ret"];nz=run(h,r,p,st,S,Z,0)[0]["ret"]
            R.append(dict(rule=r,p=p,stop=st,peryear=round(a["trades"]/8),train=a["ret"],train_dd=a["dd"],train_nocost=n,test=b["ret"],test_dd=b["dd"],test_trades=b["trades"],test_win=b["win"],test_fees=b["fees"],test_nocost=nz))
    d=pd.DataFrame(R).sort_values("train",ascending=False);d.to_csv("day_all_settings.csv",index=False);print(d.to_string(index=False))
    print("profitable after cost: train",(d.train>0).sum(),"test",(d.test>0).sum(),"of",len(d),"| no cost: train",(d.train_nocost>0).sum(),"test",(d.test_nocost>0).sum())
