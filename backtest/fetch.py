import sys, pickle
sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
import screener as sc
from concurrent.futures import ThreadPoolExecutor
start="20250101"
idx={k: sc.daily_ohlcv(k,start) for k in ("KOSPI","KOSDAQ")}
tl=sc.ticker_list()
base=tl[tl.apply(sc.is_common,axis=1)]
print(len(tl),len(base),flush=True)
def w(r): return r.code, sc.daily_ohlcv(r.code,start)
with ThreadPoolExecutor(8) as ex: data=dict(ex.map(w, base.itertuples()))
pickle.dump({"idx":idx,"base":base,"data":data},open('backtest/data/all.pkl','wb'))
print(sum(v is not None for v in data.values()), idx["KOSPI"].index[-1])
