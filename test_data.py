"""Checks conservation across weekly/monthly/yearly ladders and week boundaries."""
import json
from pathlib import Path
from datetime import date, timedelta
d=json.loads((Path(__file__).parent/'docs/data.json').read_text(encoding='utf-8'))
types=['Bills','Notes','Bonds','TIPS','FRNs']
for key,series in d['series'].items():
    assert len({r['period'] for r in series})==len(series)
    assert abs(sum(sum(r[t] for t in types) for r in series)-d['total'])<.01,key
weekly={r['period']:r for r in d['series']['week_start']}
expected={k:{t:0 for t in types} for k in weekly}
for r in d['securities']:
    day=date.fromisoformat(r['maturity_date'])
    monday=day-timedelta(days=day.weekday())
    expected[monday.isoformat()][r['category']]+=r['amount']
for k,row in weekly.items():
    assert date.fromisoformat(k).weekday()==0
    for t in types: assert abs(row[t]-expected[k][t])<.0001
assert len({r['cusip'] for r in d['securities']})==d['count']
print('PASS: period totals, individual-to-week allocation, Monday boundaries, unique CUSIPs')
o=d['overview']
assert abs(o['federal_total']-o['marketable']-o['nonmarketable'])<.01
assert abs(o['held_by_public']+o['intragovernmental']-o['federal_total'])<.01
assert abs(d['total']+sum(r['amount_million_usd'] for r in d['excluded'])-o['marketable'])<.01
print('PASS: total federal debt composition and maturity scope reconciliation')
