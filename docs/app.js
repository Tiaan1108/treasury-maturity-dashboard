'use strict';
const D=window.TREASURY_DATA, types=['Bills','Notes','Bonds','TIPS','FRNs'],colors=['#8f2942','#c65036','#e9ad69','#ad698f','#695447'];
const $=id=>document.getElementById(id),fmt=(v,d=2)=>Number(v).toLocaleString('zh-CN',{maximumFractionDigits:d,minimumFractionDigits:d});
const iso=d=>d.toISOString().slice(0,10),utc=s=>new Date(s+'T00:00:00Z'),add=(s,n)=>{let d=utc(s);d.setUTCDate(d.getUTCDate()+n);return iso(d)};
let visible=[];
if(!D){$('status').textContent='数据加载失败，请刷新页面。';throw new Error('Missing data');}
$('status').textContent=`数据截至 ${D.asof} ｜ 最近成功核对 ${new Date(D.generated_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}（北京时间） ｜ 五类余额与官方小计核对通过`;
if((Date.now()-utc(D.asof))/86400000>70)$('status').textContent+=' ｜ 数据较旧，请检查 GitHub 更新任务';
if (window.location?.protocol === 'file:') {
  const notice = document.createElement('p');
  notice.textContent = '当前打开的是本地副本。';
  const link = document.createElement('a');
  link.href = 'https://tiaan1108.github.io/treasury-maturity-dashboard/';
  link.textContent = '打开在线版';
  notice.append(' ', link);
  $('status').after(notice);
}
const O=D.overview;
$('cards').innerHTML=[['全部美国国债 · 万亿美元',fmt(O.federal_total/1e6,4),'Total Public Debt Outstanding'],['可流通国债总量 · 万亿美元',fmt(O.marketable/1e6,4),'Marketable · 含单列排除项'],['非流通国债总量 · 万亿美元',fmt(O.nonmarketable/1e6,4),'Nonmarketable · 未纳入到期图'],['未来12个月到期 · 万亿美元',fmt(D.next12/1e6,4),`五类未到期可流通余额的 ${fmt(D.next12/D.total*100)}%`]].map(x=>`<article class="card"><small>${x[0]}</small><strong>${x[1]}</strong><small>${x[2]}</small></article>`).join('');
$('scopeExplanation').textContent=`截至 ${D.asof}，全部国债 ${fmt(O.federal_total/1e6,4)} 万亿美元 = Marketable ${fmt(O.marketable/1e6,4)} + Nonmarketable ${fmt(O.nonmarketable/1e6,4)}。按持有人划分：公众持有 ${fmt(O.held_by_public/1e6,4)}，政府内部持有 ${fmt(O.intragovernmental/1e6,4)} 万亿美元。到期图实际覆盖 ${D.count} 只债券、${fmt(D.total/1e6,4)} 万亿美元，较 Marketable 总量少 ${fmt((O.marketable-D.total)/1000,4)} 十亿美元（FFB 及已到期余额，见下方核对说明）。`;
$('filters').innerHTML=types.map((t,i)=>`<label><input type="checkbox" value="${t}" checked><span class="dot" style="background:${colors[i]}"></span>${t}</label>`).join('');
function bounds(row,f){if(f==='week_start')return [row.period,add(row.period,6)];if(f==='year')return [row.period+'-01-01',row.period+'-12-31'];let d=new Date(Date.UTC(+row.period.slice(0,4),+row.period.slice(5),0));return [row.period+'-01',iso(d)];}
function reset(){const f=$('frequency').value;const first=add(D.asof,1);$('start').value=first;let end=utc(first);if(f==='week_start')end.setUTCDate(end.getUTCDate()+182);else if(f==='month')end.setUTCMonth(end.getUTCMonth()+24);else end=utc(D.securities.at(-1).maturity_date);$('end').value=iso(end);render();}
function render(){let f=$('frequency').value,a=$('start').value,b=$('end').value,u=+$('unit').value;let selected=[...$('filters').querySelectorAll('input:checked')].map(x=>x.value);if(!a||!b||a>b){$('rangeSummary').textContent='请选择有效的日期范围。';$('chart').replaceChildren();$('tbody').replaceChildren();visible=[];return;}
// Rebuild from individual securities so date filters include partial weeks/months accurately.
let sums=new Map();D.securities.filter(r=>r.maturity_date>=a&&r.maturity_date<=b).forEach(r=>{let key=f==='month'?r.maturity_date.slice(0,7):f==='year'?r.maturity_date.slice(0,4):add(r.maturity_date,-((utc(r.maturity_date).getUTCDay()+6)%7));if(!sums.has(key))sums.set(key,Object.fromEntries(types.map(t=>[t,0])));sums.get(key)[r.category]+=r.amount;});
visible=D.series[f].filter(r=>{let [lo,hi]=bounds(r,f);return hi>=a&&lo<=b}).map(r=>({period:r.period,...(sums.get(r.period)||Object.fromEntries(types.map(t=>[t,0])))}));let total=r=>selected.reduce((s,t)=>s+r[t],0),all=visible.reduce((s,r)=>s+total(r),0),max=Math.max(1,...visible.map(total));
$('rangeSummary').textContent=`${a} 至 ${b} ｜ ${visible.length} 个期间 ｜ 所选类别到期合计 ${fmt(all/u)} ${$('unit').selectedOptions[0].text} ｜ 柱高按当前最大值缩放；具体金额见提示与表格。`;
$('chart').style.minWidth=Math.max(600,visible.length*28)+'px';$('chart').innerHTML=visible.map((r,i)=>{let label=f==='week_start'?r.period+' ～ '+add(r.period,6):r.period;let title=label+'\n'+selected.map(t=>t+': '+fmt(r[t]/u)).join('\n')+'\n合计: '+fmt(total(r)/u)+' '+$('unit').selectedOptions[0].text;return `<div class="column" data-period="${r.period}" tabindex="0" title="${title}" aria-label="${title.replaceAll('\n','；')}"><div class="stack" style="height:${total(r)/max*255}px">${selected.map(t=>`<span class="segment" style="height:${total(r)?r[t]/total(r)*100:0}%;background:${colors[types.indexOf(t)]}"></span>`).join('')}</div>${(i%Math.max(1,Math.ceil(visible.length/18))===0)?`<span class="axis-label">${r.period}</span>`:''}</div>`}).join('');
$('thead').innerHTML='<tr><th>期间（周度以周一标记）</th>'+selected.map(t=>`<th>${t}</th>`).join('')+`<th>合计 · ${$('unit').selectedOptions[0].text}</th><th>逐只明细</th></tr>`;
$('tbody').innerHTML=visible.map(r=>'<tr data-period="'+r.period+'"><td>'+r.period+'</td>'+selected.map(t=>'<td>'+fmt(r[t]/u)+'</td>').join('')+'<td><b>'+fmt(total(r)/u)+'</b></td><td><button data-period="'+r.period+'">查看债券</button></td></tr>').join('');}
$('download').onclick=()=>{let selected=[...$('filters').querySelectorAll('input:checked')].map(x=>x.value),u=+$('unit').value;let text='\uFEFF'+[['period',...selected,'total','unit'],...visible.map(r=>[r.period,...selected.map(t=>r[t]/u),selected.reduce((s,t)=>s+r[t],0)/u,$('unit').selectedOptions[0].text])].map(r=>r.join(',')).join('\r\n');let link=document.createElement('a'),url=URL.createObjectURL(new Blob([text],{type:'text/csv;charset=utf-8'}));link.href=url;link.download='treasury-'+$('frequency').value+'-'+D.asof+'.csv';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
$('reset').onclick=reset;$('frequency').onchange=reset;['start','end','unit','filters'].forEach(id=>$(id).addEventListener('change',render));
const peak=D.series.month.reduce((best,r)=>types.reduce((s,t)=>s+r[t],0)>types.reduce((s,t)=>s+best[t],0)?r:best);
$('summary').textContent=`截至 ${D.asof}，五类未到期可流通国债余额为 ${fmt(D.total/1e6,4)} 万亿美元。之后12个月内到期 ${fmt(D.next12/1e6,4)} 万亿美元，占 ${fmt(D.next12/D.total*100)}%。当前存量的最大到期月份为 ${peak.period}，规模 ${fmt(types.reduce((s,t)=>s+peak[t],0)/1000)} 十亿美元。以上均以报告日为基准。`;
$('audit').textContent='核对说明：五类余额分别与官方小计核对；另排除 '+D.excluded.map(r=>r.excluded_category+' '+fmt(r.amount_million_usd/1000,4)+' 十亿美元').join('；')+'，加回后与官方 Total Marketable 核对一致。';reset();

let detailRows=[],detailPeriod='';
function openPeriod(period){
 const f=$('frequency').value,u=+$('unit').value,[lo,hi]=bounds({period},f),a=$('start').value,b=$('end').value;
 const selected=[...$('filters').querySelectorAll('input:checked')].map(x=>x.value);
 detailRows=D.securities.filter(r=>r.maturity_date>=lo&&r.maturity_date<=hi&&r.maturity_date>=a&&r.maturity_date<=b&&selected.includes(r.category)).sort((x,y)=>x.maturity_date.localeCompare(y.maturity_date)||x.cusip.localeCompare(y.cusip));
 detailPeriod=period;const total=detailRows.reduce((s,r)=>s+r.amount,0),unit=$('unit').selectedOptions[0].text;
 $('detailTitle').textContent=(f==='week_start'?lo+' ～ '+hi:period)+' 到期债券';
 $('detailSummary').textContent=`${detailRows.length} 只债券 ｜ 合计 ${fmt(total/u,4)} ${unit}`;
 $('detailScope').textContent=`报告日 ${D.asof} ｜ 当前筛选 ${a} 至 ${b} ｜ 类别 ${selected.join('、')||'未选择'}。若日期范围仅涵盖该期间的一部分，以下只列范围内到期债券。`;
 $('detailCategories').innerHTML=selected.map(t=>`<span><span class="dot" style="background:${colors[types.indexOf(t)]}"></span> ${t}：${fmt(detailRows.filter(r=>r.category===t).reduce((s,r)=>s+r.amount,0)/u)} ${unit}</span>`).join('');
 $('detailUnit').textContent='存续余额 · '+unit;
 $('securityRows').innerHTML=detailRows.length?detailRows.map(r=>`<tr><td>${r.cusip}</td><td>${r.category}</td><td>${r.maturity_date}</td><td>${fmt(r.amount/u,4)}</td><td>${fmt(total?r.amount/total*100:0)}%</td></tr>`).join(''):'<tr><td colspan="5">当前筛选下无到期债券。</td></tr>';
 $('detailFoot').innerHTML=`<tr><td colspan="3">合计 · ${detailRows.length} 只</td><td>${fmt(total/u,4)}</td><td>${total?'100.00%':'—'}</td></tr>`;
 $('securityDialog').showModal();
}
['chart','tbody'].forEach(id=>{
 $(id).addEventListener('dblclick',e=>{const target=e.target.closest('[data-period]');if(target&&e.target.tagName!=='BUTTON')openPeriod(target.dataset.period);});
 $(id).addEventListener('keydown',e=>{const target=e.target.closest('.column[data-period]');if(target&&(e.key==='Enter'||e.key===' ')){e.preventDefault();openPeriod(target.dataset.period);}});
});
$('tbody').addEventListener('click',e=>{const button=e.target.closest('button[data-period]');if(button)openPeriod(button.dataset.period);});
$('closeDetail').onclick=()=>$('securityDialog').close();
$('downloadDetail').onclick=()=>{const u=+$('unit').value,unit=$('unit').selectedOptions[0].text;const csv='\uFEFF'+[['CUSIP','category','maturity_date','balance','unit','asof'],...detailRows.map(r=>[r.cusip,r.category,r.maturity_date,r.amount/u,unit,D.asof])].map(r=>r.join(',')).join('\r\n');const a=document.createElement('a'),url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));a.href=url;a.download='treasury-securities-'+detailPeriod+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
