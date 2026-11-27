"""MSPD Entire.xls: monthly maturity ladder in millions of USD.

Usage: python analyze_treasury.py --input "path/to/Entire.xls"
Outputs CSV (Excel-readable UTF-8 BOM), PNG and Chinese Markdown summary.
Requires pandas, matplotlib, xlrd; Windows Excel is an automatic fallback reader.
"""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
# 修改这一行即可指定自己的默认输入表；也可使用 --input 参数。
INPUT_PATH = HERE.parent / 'MonthlyStatementPublicDebt_Entire_202609.xls'
TYPES = ['Bills', 'Notes', 'Bonds', 'TIPS', 'FRNs']


def load_sheets(source, out):
    cache = out / 'source_excel_cache.json'
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if cache.exists():
        data = json.loads(cache.read_text(encoding='utf-8-sig'))
        if data.get('sha256') == digest:
            return decode_cache(data)
    try:
        return pd.read_excel(source, sheet_name=None, header=None)
    except ImportError:
        # Legacy XLS needs xlrd. A local Excel installation can read it without xlrd.
        subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                        '-File', str(HERE / 'read_excel.ps1'), '-InputFile', str(source),
                        '-OutputFile', str(cache)], check=True)
        data = json.loads(cache.read_text(encoding='utf-8-sig'))
        if data['sha256'] != digest:
            raise ValueError('读取期间源文件变化，请重试。')
        return decode_cache(data)


def decode_cache(data):
    result = {}
    for name, sheet in data['sheets'].items():
        flat, width = sheet['values'], sheet['cols']
        if len(flat) != width * sheet['rows']:
            raise ValueError('Excel 缓存行列数不符')
        result[name] = pd.DataFrame([flat[i:i+width] for i in range(0, len(flat), width)])
    return result


def number(x):
    try:
        return float(str(x).replace(',', ''))
    except (ValueError, TypeError):
        return float('nan')


def date_value(x):
    if pd.isna(x):
        return pd.NaT
    if isinstance(x, (int, float)):
        return pd.Timestamp('1899-12-30') + pd.to_timedelta(x, unit='D')
    return pd.to_datetime(x, errors='coerce')


def extract(frame):
    # The published report uses merged cells. Only the row with a balance is a
    # position; rows of reopening issuance must NEVER be forward-filled/summed.
    title = ' '.join(str(x) for x in frame.iloc[:3].values.flatten() if pd.notna(x))
    match = re.search(r'OUTSTANDING,\s*([A-Z]+\s+\d{1,2},\s*\d{4})', title, re.I)
    if not match:
        raise ValueError('无法识别报告日期，请检查是否为财政部 Entire 月报。')
    asof = pd.Timestamp(match.group(1)).normalize()
    if 'Millions of Dollars' not in frame.fillna('').astype(str).to_string(index=False, header=False):
        raise ValueError('未确认金额单位为百万美元，停止以防单位错误。')
    # Validate the actual report headers before using the published column layout.
    if str(frame.iat[1, 7]).strip() != 'Maturity Date' or str(frame.iat[2, 15]).strip() != 'Outstanding':
        raise ValueError('财政部表头布局发生变化，请更新列映射。')
    positions, exceptions, checks = [], [], []
    full_totals = {}
    unmatured_categories = set()
    ffb = None
    category = None
    for i, row in frame.iterrows():
        text = ' '.join(str(x) for x in row.iloc[:6] if pd.notna(x))
        if 'Treasury Bills' in text and 'Total' not in text:
            category = 'Bills'
        elif 'Floating Rate Notes' in text and 'Total' not in text:
            category = 'FRNs'
        elif ('Inflation-Protected' in text or 'Treasury TIPS:' in text) and 'Total' not in text:
            category = 'TIPS'
        elif 'Treasury Notes:' in text:
            category = 'Notes'
        elif 'Treasury Bonds:' in text:
            category = 'Bonds'
        balance = number(row.iloc[15])
        if text.startswith('Federal Financing Bank'):
            ffb = balance
        label = text.lstrip()
        is_unmatured = label.startswith('Total Unmatured Treasury')
        is_category_total = label.startswith(('Total Treasury Bills', 'Total Treasury Notes',
                                             'Total Treasury Bonds', 'Total Treasury TIPS',
                                             'Total Treasury Inflation-Protected Securities',
                                             'Total Treasury Floating Rate Notes'))
        is_market_total = label.startswith('Total Marketable')
        if is_category_total:
            full_totals[category] = balance
        if is_unmatured:
            unmatured_categories.add(category)
        if is_unmatured or is_category_total or is_market_total:
            checks.append({'category': 'All marketable' if is_market_total else category,
                           'official_million_usd': balance, 'label': text, 'excel_row': i+1,
                           'category_total': is_category_total})
        cusip = str(row.iloc[2]).strip()
        if not re.fullmatch(r'[A-Z0-9]{9}', cusip) or not re.search(r'\d', cusip):
            continue
        if pd.isna(balance):
            continue  # Reopening/continuation row, not another outstanding position.
        item = {'category': category, 'cusip': cusip,
                'maturity_date': date_value(row.iloc[7]),
                'outstanding_million_usd': balance, 'excel_row': i+1}
        if category is None or pd.isna(item['maturity_date']) or item['maturity_date'] <= asof or balance < 0:
            exceptions.append(item)
        else:
            positions.append(item)
    detail = pd.DataFrame(positions)
    if detail.empty:
        raise ValueError('未找到未到期债券明细。')
    if detail['cusip'].duplicated().any():
        raise ValueError('检测到多个余额行使用同一 CUSIP，需人工核实，未自动去重。')
    detail['maturity_month'] = detail['maturity_date'].dt.strftime('%Y-%m')
    detail['maturity_year'] = detail['maturity_date'].dt.year
    detail['outstanding_billion_usd'] = detail.outstanding_million_usd / 1000
    detail['outstanding_100million_usd'] = detail.outstanding_million_usd / 100
    detail['outstanding_trillion_usd'] = detail.outstanding_million_usd / 1e6
    audit = pd.DataFrame(checks)
    # Some reports list a separate unmatured subtotal for FRNs or TIPS.
    # Retain the inclusive total for reconciling already-matured balances.
    audit = audit.loc[~(audit.category_total & audit.category.isin(unmatured_categories))].drop(columns='category_total').reset_index(drop=True)
    sums = detail.groupby('category').outstanding_million_usd.sum()
    audit['calculated_million_usd'] = audit.category.map(sums)
    audit.loc[audit.category == 'All marketable', 'calculated_million_usd'] = sums.sum()
    audit['difference_million_usd'] = audit.calculated_million_usd - audit.official_million_usd
    # Total Marketable also includes FFB (Various maturity) and matured balances.
    category_checks = audit[audit.category != 'All marketable']
    if set(category_checks.category) != set(TYPES) or category_checks.category.duplicated().any():
        raise ValueError('未找到五类债券的官方核对小计。')
    if category_checks.difference_million_usd.isna().any() or (category_checks.difference_million_usd.abs() > 0.01).any():
        raise ValueError('逐只明细与官方未到期小计差异超过 0.01 百万美元，停止生成总结。\n' + audit.to_string())
    if not set(TYPES).issubset(full_totals) or pd.isna(ffb):
        raise ValueError('缺少已到期余额或 FFB 的范围核对数据。')
    scope = pd.DataFrame([
        {'excluded_category': k + ' matured', 'amount_million_usd': v - sums[k]}
        for k, v in full_totals.items() if k in unmatured_categories
    ] + [{'excluded_category': 'Federal Financing Bank (Various maturity)', 'amount_million_usd': ffb}])
    overall_gap = float(audit.loc[audit.category == 'All marketable', 'difference_million_usd'].iloc[0])
    if pd.isna(overall_gap) or scope.amount_million_usd.isna().any() or abs(overall_gap + scope.amount_million_usd.sum()) > 0.01:
        raise ValueError('未到期明细加已识别排除项与官方总额不符。')
    return asof, detail.sort_values(['maturity_date', 'cusip']), pd.DataFrame(exceptions), audit, scope


def table_by(detail, key, index):
    table = detail.pivot_table(index=key, columns='category', values='outstanding_million_usd', aggfunc='sum', fill_value=0)
    table = table.reindex(index=index, columns=TYPES, fill_value=0)
    table['total_million_usd'] = table.sum(axis=1)
    table['total_billion_usd'] = table.total_million_usd / 1000
    table['total_100million_usd'] = table.total_million_usd / 100
    table['total_trillion_usd'] = table.total_million_usd / 1e6
    table['share_pct'] = table.total_million_usd / detail.outstanding_million_usd.sum() * 100
    return table


def save_csv(data, path, index=False):
    data.to_csv(path, index=index, encoding='utf-8-sig', float_format='%.6f')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=INPUT_PATH)
    parser.add_argument('--output', type=Path, default=None)
    args = parser.parse_args()
    source = args.input.resolve()
    if not source.is_file():
        parser.error('输入文件不存在：' + str(source))
    out = (args.output or HERE / 'results' / source.stem).resolve()
    out.mkdir(parents=True, exist_ok=True)
    sheets = load_sheets(source, out)
    if 'Marketable' not in sheets:
        raise ValueError('缺少 Marketable 工作表，请下载 Entire.xls。')
    asof, detail, exceptions, audit, scope = extract(sheets['Marketable'])
    months = pd.period_range(asof.to_period('M') + 1, detail.maturity_date.max().to_period('M'), freq='M').astype(str)
    monthly = table_by(detail, 'maturity_month', months)
    monthly.index.name = 'maturity_month'
    yearly = table_by(detail, 'maturity_year', range(asof.year, int(detail.maturity_year.max())+1))
    yearly.index.name = 'maturity_year'
    cutoffs = [asof] + [asof + pd.DateOffset(months=m) for m in [3, 6, 12, 24, 60, 120]] + [pd.Timestamp.max.normalize()]
    labels = ['0-3 months', '3-6 months', '6-12 months', '1-2 years', '2-5 years', '5-10 years', '10+ years']
    detail['remaining_term_bucket'] = pd.cut(detail.maturity_date, bins=cutoffs, labels=labels, right=True)
    buckets = detail.groupby('remaining_term_bucket', observed=False).outstanding_million_usd.sum().to_frame()
    buckets['outstanding_billion_usd'] = buckets.outstanding_million_usd / 1000
    buckets['share_pct'] = buckets.outstanding_million_usd / detail.outstanding_million_usd.sum() * 100
    save_csv(detail, out / '01_security_detail.csv')
    save_csv(monthly, out / '02_monthly_maturity.csv', True)
    save_csv(yearly, out / '03_yearly_maturity.csv', True)
    save_csv(buckets, out / '04_remaining_term.csv', True)
    save_csv(audit, out / '05_reconciliation.csv')
    save_csv(exceptions, out / '06_excluded_positions.csv')
    save_csv(scope, out / '07_excluded_aggregate_balances.csv')
    for name, frame in sheets.items():
        save_csv(frame, out / ('raw_' + name + '.csv'))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False
    fig, axes = plt.subplots(2, 1, figsize=(14, 10), constrained_layout=True)
    (monthly[TYPES].iloc[:24] / 1000).plot.bar(stacked=True, ax=axes[0], width=.8)
    axes[0].set(title='未来24个月到期规模（当前存量）', xlabel='', ylabel='十亿美元')
    (yearly[TYPES] / 1000).plot.bar(stacked=True, ax=axes[1], width=.8)
    axes[1].set(title='按自然年到期规模', xlabel='', ylabel='十亿美元')
    fig.suptitle('美国可流通国债到期分布｜截至 ' + str(asof.date()), fontsize=16)
    fig.savefig(out / 'maturity_distribution.png', dpi=160)
    plt.close(fig)
    total = detail.outstanding_million_usd.sum()
    peak = monthly.total_million_usd.idxmax()
    diff = float(audit.loc[audit.category == 'All marketable', 'difference_million_usd'].iloc[0])
    lines = ['# 美国国债存量到期分布', '',
             '- 数据时点：' + str(asof.date()) + '；来源文件：' + source.name,
             '- 原始金额单位：百万美元；÷1,000 为十亿美元；÷100 为亿美元；÷1,000,000 为万亿美元。',
             '- 范围：Marketable 中尚未到期、余额有效的 Bills / Notes / Bonds / TIPS / FRNs。',
             '- 同一 CUSIP 的增发行不另加余额；不叠加小计、STRIPS 或发行额。', '',
             '## 自动总结', '',
             f'- 共 {len(detail):,} 只债券，未到期可流通余额 {total/1e6:.4f} 万亿美元。',
             f'- 最大到期月份：{peak}，规模 {monthly.loc[peak, "total_billion_usd"]:,.2f} 十亿美元，占存量 {monthly.loc[peak, "share_pct"]:.2f}%。']
    for m in [3, 6, 12, 24]:
        amount = detail.loc[detail.maturity_date <= asof + pd.DateOffset(months=m), 'outstanding_million_usd'].sum()
        lines.append(f'- 未来 {m} 个月到期：{amount/1000:,.2f} 十亿美元，占存量 {amount/total*100:.2f}%。')
    lines += ['', '## 未来12个月逐月规模', '', '| 月份 | 十亿美元 | 占存量 |', '|---|---:|---:|']
    for month, row in monthly.iloc[:12].iterrows():
        lines.append(f'| {month} | {row.total_billion_usd:,.2f} | {row.share_pct:.2f}% |')
    lines += ['', '## 口径与核对', '',
              '- 五类逐只余额均与报告对应未到期小计核对，容差为 0.01 百万美元。',
              f'- 未到期明细减官方 Total Marketable：{diff:.6f} 百万美元；差额由 Federal Financing Bank（Various 到期日）和已到期余额组成，已核对闭合。',
              '- TIPS 使用本期含通胀调整的存续余额；未来通胀及到期本金保护可能改变实际兑付金额。',
              '- 结果为报告期存量的到期本金分布，不包含未来新增发行、再融资、未来付息或净融资需求。',
              '- 非流通债务、GAS 等保留在 raw_ 开头文件中，不计入主分析；不能把本报告到期总额理解为全部联邦债务到期额。',
              '- Marketable 中 Federal Financing Bank 没有逐笔到期日，连同已到期余额单列在 07_excluded_aggregate_balances.csv。',
              '- 年度按自然年汇总；没有到期债券的月份补零。期限分组左开右闭，以报告日为基准。',
              '- 各 CSV 的 Bills/Notes/Bonds/TIPS/FRNs 列均为百万美元；换算后的总额列名另标单位。',
              '', '数据来源：https://fiscaldata.treasury.gov/datasets/monthly-statement-public-debt/detail-of-treasury-securities-outstanding']
    (out / '分析总结.md').write_text('\n'.join(lines), encoding='utf-8-sig')
    print('\n'.join(lines[:18]))
    print('\n输出目录：' + str(out))


if __name__ == '__main__':
    main()
