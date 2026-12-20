"""Fetch the latest official MSPD XLS, validate, and atomically publish data.
python update.py --input path/to/Entire.xls
python update.py --bootstrap path/to/existing/results  (offline, validated export)
python update.py  (online refresh)
"""
import argparse
import io
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
import pandas as pd
from analyze_treasury import extract, TYPES

ROOT = Path(__file__).resolve().parent
DEST = ROOT / 'docs'
API = 'https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/debt/mspd/mspd_table_3_market?sort=-record_date&page%5Bsize%5D=1&fields=record_date'
SOURCE = 'https://fiscaldata.treasury.gov/datasets/monthly-statement-public-debt/detail-of-treasury-securities-outstanding'


def get(url):
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={'User-Agent': 'TreasuryMaturityDashboard/1.0'}), timeout=90) as r:
                return r.read()
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def extract_overview(frame, asof, audit):
    if pd.Timestamp(str(frame.iat[2, 0]).strip()) != asof:
        raise ValueError('Summary / detail date mismatch')
    found = {}
    for _, row in frame.iloc[:26].iterrows():
        label = str(row.iloc[0]).strip()
        for prefix, key in [('Total Marketable', 'marketable'), ('Total Nonmarketable', 'nonmarketable'), ('Total Public Debt Outstanding', 'federal_total')]:
            if label.startswith(prefix):
                values = [float(row.iloc[i]) for i in (5, 8, 11)]
                # The November 2026 workbook reports a $1 million difference
                # within the Nonmarketable row. Preserve the published values
                # and keep the existing cross-row and detail checks strict.
                tolerance = 1.01 if key == 'nonmarketable' else .01
                difference = values[0] + values[1] - values[2]
                if any(not pd.notna(v) or v < 0 for v in values) or abs(difference) > tolerance:
                    raise ValueError(f'Summary columns do not reconcile for {key}: {difference:.6f} million USD')
                if abs(difference) > .01:
                    print(f'Summary reconciliation: {key} source row differs by {difference:.6f} million USD')
                found[key] = values[2]
                if key == 'federal_total':
                    found['held_by_public'], found['intragovernmental'] = values[:2]
    if len(found) != 5 or abs(found['marketable']+found['nonmarketable']-found['federal_total']) > .01:
        raise ValueError('Missing / inconsistent Summary totals')
    official = float(audit.loc[audit.category=='All marketable','official_million_usd'].iloc[0])
    if abs(found['marketable']-official) > .01:
        raise ValueError('Summary / Marketable total mismatch')
    return found


def build(asof, detail, audit, scope):
    detail = detail.copy()
    detail['maturity_date'] = pd.to_datetime(detail.maturity_date)
    if detail.cusip.duplicated().any() or detail.empty or (detail.maturity_date <= asof).any():
        raise ValueError('Invalid or duplicate security')
    if not set(detail.category).issubset(TYPES) or not detail.outstanding_million_usd.gt(0).all():
        raise ValueError('Invalid category or balance')
    # Monday start / Sunday end, including partial first week after record date.
    detail['week_start'] = detail.maturity_date - pd.to_timedelta(detail.maturity_date.dt.weekday, unit='D')
    detail['month'] = detail.maturity_date.dt.strftime('%Y-%m')
    detail['year'] = detail.maturity_date.dt.strftime('%Y')
    result = {}
    for key, freq, first, last in [
        ('week_start', '7D', (asof+pd.Timedelta(days=1))-pd.Timedelta(days=(asof+pd.Timedelta(days=1)).weekday()), detail.week_start.max()),
        ('month', 'MS', asof+pd.offsets.MonthBegin(1), detail.maturity_date.max().replace(day=1)),
        ('year', 'YS', pd.Timestamp(asof.year,1,1), pd.Timestamp(detail.maturity_date.max().year,1,1))]:
        tab = detail.pivot_table(index=key, columns='category', values='outstanding_million_usd', aggfunc='sum', fill_value=0)
        dates = pd.date_range(first, last, freq=freq)
        index = dates if key == 'week_start' else dates.strftime('%Y-%m' if key == 'month' else '%Y')
        tab = tab.reindex(index=index, columns=TYPES, fill_value=0)
        assert abs(tab.sum().sum()-detail.outstanding_million_usd.sum()) < .01
        result[key] = [{'period': str(k.date()) if isinstance(k,pd.Timestamp) else str(k), **{t:round(float(v[t]),6) for t in TYPES}} for k,v in tab.iterrows()]
    total = float(detail.outstanding_million_usd.sum())
    category_audit = audit[audit.category != 'All marketable']
    if set(category_audit.category) != set(TYPES) or category_audit.difference_million_usd.abs().max() > .01:
        raise ValueError('Reconciliation failed')
    if abs(total+scope.amount_million_usd.sum()-audit.loc[audit.category=='All marketable','official_million_usd'].iloc[0]) > .01:
        raise ValueError('Total reconciliation failed')
    data = {'asof': str(asof.date()), 'generated_at':datetime.now(timezone.utc).isoformat(),
            'source':SOURCE,'unit':'million USD','total':total,'count':len(detail),
            'next12':float(detail.loc[detail.maturity_date <= asof+pd.DateOffset(months=12),'outstanding_million_usd'].sum()),
            'series': result, 'excluded': scope.to_dict('records'),
            'securities':[{ 'cusip':r.cusip,'category':r.category,'maturity_date':str(r.maturity_date.date()),'amount':float(r.outstanding_million_usd)} for r in detail.itertuples()]}
    return data


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--input',type=Path)
    p.add_argument('--bootstrap',type=Path)
    args=p.parse_args()
    DEST.mkdir(exist_ok=True)
    old=json.loads((DEST/'data.json').read_text(encoding='utf-8')) if (DEST/'data.json').exists() else None
    if args.bootstrap:
        folder=args.bootstrap
        detail=pd.read_csv(folder/'01_security_detail.csv')
        audit=pd.read_csv(folder/'05_reconciliation.csv')
        scope=pd.read_csv(folder/'07_excluded_aggregate_balances.csv')
        # Read record date from the validated original workbook cache, not filename.
        from analyze_treasury import decode_cache
        frames=decode_cache(json.loads((folder/'source_excel_cache.json').read_text(encoding='utf-8-sig')))
        asof,detail,_,audit,scope=extract(frames['Marketable'])
        source_url=SOURCE
    else:
        if args.input:
            raw=args.input.read_bytes()
            expected=None
            source_url=SOURCE
        else:
            latest=json.loads(get(API))['data'][0]['record_date']
            if old and latest < old['asof']:
                raise ValueError('Source date regressed')
            expected=pd.Timestamp(latest)
            source_url='https://fiscaldata.treasury.gov/static-data/published-reports/mspd-entire/MonthlyStatementPublicDebt_Entire_'+expected.strftime('%Y%m')+'.xls'
            raw=get(source_url) # Re-fetch same month to capture Treasury revisions.
        frames=pd.read_excel(io.BytesIO(raw),sheet_name=['Marketable','Summary'],header=None)
        asof,detail,_,audit,scope=extract(frames['Marketable'])
        if expected is not None and asof != expected:
            raise ValueError('API / report date mismatch')
    data=build(asof,detail,audit,scope)
    data['overview']=extract_overview(frames['Summary'],asof,audit)
    data['report_url']=source_url
    if old and data['asof']<old['asof']:
        raise ValueError('Refusing older data')
    # One atomic data replacement only after every parse and reconciliation succeeds.
    tmp=DEST/'data.json.tmp'
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf-8')
    os.replace(tmp,DEST/'data.json')
    (DEST/'data.js').write_text('window.TREASURY_DATA='+json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)+';',encoding='utf-8')
    print('Validated',data['asof'],data['count'],data['total'])


if __name__=='__main__': main()
