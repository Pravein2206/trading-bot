"""Extra checks on the strategy. Usage: python studies.py PRICES_DIR"""
import sys, itertools, numpy as np, pandas as pd, backtest as b
px,_=b.load(sys.argv[1]); T=lambda s:pd.Timestamp(s,tz="UTC")
S=lambda r:b.stats(*r)
A,Z=b.BEGIN,b.END
print("== year by year, fresh RM100 each year, 20/200")
for y in range(2018,2027):
    e=min(T(f"{y+1}-01-01"),Z); r=S(b.run(px,20,200,T(f"{y}-01-01"),e)); h=b.stats(b.hold(px,T(f"{y}-01-01"),e)); print(y,"bot",r["ret"],"dd",r["maxdd"],"trades",r["trades"],"| hold",h["ret"],"dd",h["maxdd"])
print("== assumed cost per side (whole period / last year)")
for c in(0,.001,.002,.004,.006,.01): print(c,S(b.run(px,20,200,A,Z,cost=c))["ret"],S(b.run(px,20,200,b.SPLIT,Z,cost=c))["ret"])
print("== stop level")
for s in(0,.02,.03,.05,.08,.12):
    x=S(b.run(px,20,200,A,b.SPLIT,stop=s));y=S(b.run(px,20,200,b.SPLIT,Z,stop=s));print(s,x["ret"],x["maxdd"],"|",y["ret"],y["maxdd"])
print("== fills one full candle later than planned")
q=px["BTC"].copy(); q["open"]=q["open"].shift(-1); q=q.dropna()
for n,x,y in(("2018-25",A,b.SPLIT),("last yr",b.SPLIT,Z)): print(n,S(b.run({"BTC":q},20,200,x,y))["ret"])
print("== walk-forward: each year use the best setting of the previous 2 years, vs fixed")
grid=[(f,s) for f,s in itertools.product((6,12,20,30,50),(50,100,150,200,300)) if f*2<=s]
wf=fx=ho=100
for y in range(2020,2027):
    a,e=T(f"{y}-01-01"),min(T(f"{y+1}-01-01"),Z); p=T(f"{y-2}-01-01")
    best=max(grid,key=lambda g:(lambda r:r["ret"]/max(abs(r["maxdd"]),1))(S(b.run(px,*g,p,a))))
    r=S(b.run(px,*best,a,e))["ret"];f=S(b.run(px,20,200,a,e))["ret"];h=b.stats(b.hold(px,a,e))["ret"]
    wf*=1+r/100;fx*=1+f/100;ho*=1+h/100;print(y,best,"retuned",r,"fixed",f,"hold",h)
print("RM100 becomes: retuned %.0f fixed %.0f hold %.0f"%(wf,fx,ho))
print("== shuffled price history (keeps volatility, destroys trends): is there an edge in the trend?")
rng=np.random.default_rng(1);d=px["BTC"].loc[A:Z];lr=np.log(d.close/d.close.shift()).dropna().values
real=S(b.run(px,20,200,A,Z))["ret"]; o=[]
for _ in range(300):
    c=float(d.close.iloc[0])*np.exp(np.cumsum(rng.permutation(lr)));f=pd.DataFrame({"close":c},index=d.index[1:]);f["open"]=f.close.shift(1).fillna(c[0]);o.append(b.run({"BTC":f},20,200,A,Z)[0].iloc[-1]-100)
o=np.array(o);print("real",real,"shuffled median",round(np.median(o),1),"share of shuffles beating real",(o>=real).mean())
print("== random entries: same number and length of trades, no stop, last 9 years")
eq,t,_=b.run(px,20,200,A,Z);L=((t.sell_time-t.buy_time)/pd.Timedelta("4h")).astype(int).values;op=d.open.values;R=[]
free=len(op)-L.sum()-1
for _ in range(20000):
    g=np.sort(rng.integers(0,free,len(L)));l=rng.permutation(L);st=g+np.concatenate([[0],np.cumsum(l)[:-1]]);R.append(np.prod(1+.5*(op[st+l]/op[st]*(1-b.COST)**2-1))*100-100)
R=np.array(R);print("real",real,"random median",round(np.median(R),1),"share of random beating real",(R>=real).mean())
print("== any 6-month window since 2018 (start every 2 weeks)")
w=[(S(b.run(px,20,200,s,s+pd.Timedelta(days=182)))["ret"],b.stats(b.hold(px,s,s+pd.Timedelta(days=182)))["ret"]) for s in pd.date_range(A,Z-pd.Timedelta(days=182),freq="14D")]
w=np.array(w);print("windows",len(w),"bot lost money in %.0f%%, beat holding in %.0f%%; when hold rose: beat %.0f%%; when hold fell: beat %.0f%%; bot median %.1f worst %.1f best %.1f"%(100*(w[:,0]<0).mean(),100*(w[:,0]>w[:,1]).mean(),100*(w[w[:,1]>0][:,0]>w[w[:,1]>0][:,1]).mean(),100*(w[w[:,1]<0][:,0]>w[w[:,1]<0][:,1]).mean(),np.median(w[:,0]),w[:,0].min(),w[:,0].max()))
