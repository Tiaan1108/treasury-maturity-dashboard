// Run the actual UI handlers with a lightweight DOM fixture when browser preview is unavailable.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const data=JSON.parse(fs.readFileSync(__dirname+'/docs/data.json','utf8'));
const nodes=new Map(),selected=['Bills','Notes','Bonds','TIPS','FRNs'];
function node(id){if(!nodes.has(id))nodes.set(id,{value:({frequency:'month',unit:'1000'})[id]||'',style:{},innerHTML:'',textContent:'',selectedOptions:[{text:'十亿美元'}],events:{},addEventListener(e,fn){this.events[e]=fn},querySelectorAll(){return selected.map(value=>({value}))},showModal(){this.open=true},close(){this.open=false},replaceChildren(){this.innerHTML=''}});return nodes.get(id)}
const context={window:{TREASURY_DATA:data},document:{getElementById:node},console,Date,Map,Set,Object,Number,setTimeout};
vm.createContext(context);vm.runInContext(fs.readFileSync(__dirname+'/docs/app.js','utf8'),context);
assert(node('cards').innerHTML.includes((data.overview.federal_total/1e6).toLocaleString('zh-CN',{minimumFractionDigits:4,maximumFractionDigits:4})));
const month=data.series.month[0].period;
node('start').value=month+'-01';node('end').value=month+'-31';node('start').events.change();
const target={dataset:{period:month},tagName:'DIV'};
node('chart').events.dblclick({target:{tagName:'DIV',closest:()=>target}});
assert(node('securityDialog').open);
let expected=data.securities.filter(r=>r.maturity_date.startsWith(month));
assert(node('detailSummary').textContent.startsWith(expected.length+' 只债券'));
for(const r of expected)assert(node('securityRows').innerHTML.includes(r.cusip));
node('closeDetail').onclick();assert(!node('securityDialog').open);
const emptyDay=Array.from({length:28},(_,i)=>month+'-'+String(i+1).padStart(2,'0')).find(day=>!data.securities.some(r=>r.maturity_date===day));
assert(emptyDay,'Need an empty day for the partial-period test');
node('start').value=emptyDay;node('end').value=emptyDay;node('start').events.change();
node('tbody').events.click({target:{closest:()=>target}});
expected=[];
assert(node('detailSummary').textContent.startsWith(expected.length+' 只债券'));
assert(node('securityRows').innerHTML.includes('无到期债券'));
console.log('PASS: totals displayed, month double click, detail list, close, button interaction, partial-month empty state');
