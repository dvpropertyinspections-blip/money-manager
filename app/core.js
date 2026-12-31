/* Records and money maths for the money manager app. No page drawing here, so it can be tested on its own. */
const r2=n=>Math.round(((+n||0)+Number.EPSILON*Math.sign(+n||0))*100)/100;
const money=n=>(n<-.004?'−':'')+'$'+Math.abs(+n||0).toLocaleString('en-CA',{minimumFractionDigits:2,maximumFractionDigits:2});
const money0=n=>(n<-.5?'−':'')+'$'+Math.round(Math.abs(+n||0)).toLocaleString('en-CA');
const pad=n=>String(n).padStart(2,'0');
const dstr=d=>d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate());
const today=()=>dstr(new Date());
const ymd=s=>s.split('-').map(Number);
const addDay=(s,n)=>{const [y,m,d]=ymd(s);return dstr(new Date(y,m-1,d+n))};
const addMonths=(s,n)=>{const [y,m,d]=ymd(s);const last=new Date(y,m+n,0).getDate();return dstr(new Date(y,m-1+n,Math.min(d,last)))};
const days=(a,b)=>{const p=s=>{const [y,m,d]=ymd(s);return Date.UTC(y,m-1,d)};return (p(a)-p(b))/864e5};
const uid=()=>Date.now().toString(36)+Math.random().toString(36).slice(2,8);
const MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const fd=d=>{if(!d)return'';const [y,m,x]=ymd(d);return MON[m-1]+' '+x+', '+y};
const fm=p=>p?MON[+p.slice(5,7)-1]+' '+p.slice(0,4):'';
const newest=(a,b)=>a.date<b.date?1:a.date>b.date?-1:0;
const num=s=>{s=String(s??'').replace(/[$,\s]/g,'').replace(/−/g,'-');if(/^\(.*\)$/.test(s))s='-'+s.slice(1,-1);if(/-$/.test(s))s='-'+s.slice(0,-1);return /^[-+]?(\d+\.?\d*|\.\d+)$/.test(s)?parseFloat(s):null};

/* Names of the T2125 lines used by business books, and personal return lines used by other books */
const LINES={8299:'Gross business income',8230:'Other income',8521:'Advertising',8523:'Meals and entertainment',8590:'Bad debts',8690:'Insurance',8710:'Interest and bank charges',8760:'Business taxes, licences and memberships',8810:'Office expenses',8811:'Office stationery and supplies',8860:'Professional fees',8871:'Management and administration fees',8910:'Rent',8960:'Repairs and maintenance',9060:'Salaries, wages and benefits',9180:'Property taxes',9200:'Travel expenses',9220:'Utilities',9224:'Fuel costs (not motor vehicles)',9270:'Other expenses',9275:'Delivery, freight and express',9281:'Motor vehicle expenses'};
const TLINES={33099:'Medical expenses',34900:'Donations and gifts',21400:'Child care expenses',20800:'RRSP deduction',21200:'Union or professional dues',21900:'Moving expenses',22100:'Carrying charges and interest'};
/* Starter categories for each kind of book: id, name, type, line, rule. Every book keeps its own copy, which the owner can change. */
const cl=(type,s)=>s.trim().split('\n').map(x=>{const [id,name,line='',rule='']=x.trim().split('|');return{id,name,type,line,rule}});
const KINDS={
home:{label:'Household',about:'House expenses, income, bills and savings',taxRate:0,on:{inv:true,time:true,km:true,space:false},cats:[...cl('income',`pay|Pay and wages
benefit|Government benefits
rentin|Rent received
invest|Interest and investments
side|Side income
invpay|Payment for something I billed
otherinc|Other income`),...cl('expense',`house|Rent or mortgage
ptax|Property tax and condo fees
utility|Electricity, heat and water
phone|Phone and internet
grocery|Groceries
eatout|Restaurants and take-out
vehicle|Gas, car and transport
insur|Insurance
supplies|Household supplies
repair|Home repairs and furniture
health|Medical, dental and pharmacy|33099
care|Child care|21400
school|Children and school
clothes|Clothing
fun|Entertainment and subscriptions
travel|Travel and holidays
gifts|Gifts
donate|Donations to charity|34900
pets|Pets
bank|Bank fees and interest
tax|Income tax
other|Other spending`),...cl('none',`rrsp|RRSP contribution|20800
transfer|Transfer between my accounts`)],
rules:'costco gas:vehicle,canadian tire gas:vehicle,costco:grocery,superstore:grocery,save-on:grocery,save on foods:grocery,sobeys:grocery,safeway:grocery,no frills:grocery,walmart:grocery,freshco:grocery,co-op:grocery,loblaws:grocery,metro:grocery,shell:vehicle,esso:vehicle,petro:vehicle,husky:vehicle,uber eats:eatout,uber:vehicle,doordash:eatout,skip the:eatout,skipthe:eatout,tim hortons:eatout,mcdonald:eatout,starbucks:eatout,telus:phone,shaw:phone,rogers:phone,koodo:phone,fido:phone,bell canada:phone,netflix:fun,spotify:fun,disney:fun,crave:fun,cineplex:fun,shoppers drug:health,pharmacy:health,dental:health,dollarama:supplies,home depot:repair,ikea:repair,rona:repair,insurance:insur,payroll:pay,service charge:bank,monthly fee:bank'},
biz:{label:'Business or side work',about:'Self-employed work, with invoices and a T2125 tax summary',taxRate:25,on:{inv:true,time:true,km:true,space:true},cats:[...cl('income',`sales|Sales and services|8299
invpay|Invoice payment|8299
grant|Grant or subsidy|8230
otherinc|Other business income|8230`),...cl('expense',`supplies|Materials and supplies|8811
adv|Advertising|8521
insur|Business insurance|8690
train|Licences, memberships and training|8760
office|Office costs and software|8810
phone|Phone and internet (business share)|9220
prof|Accounting and legal|8860
bank|Bank charges and interest|8710
wages|Employee wages|9060
contract|Contractors and helpers|9270
rent|Rent for business space|8910
repair|Repairs and maintenance|8960
delivery|Delivery and shipping|9275
travel|Travel and hotels|9200
meals|Meals out for business (half counts)|8523|half
vehicle|Vehicle (gas, repairs, insurance)|9281|vehicle
equip|Equipment over $500 (accountant)||cap
other|Other business costs|9270`),...cl('none',`personal|Personal (not business)
transfer|Transfer between my accounts
tax|Income tax payment`)],
rules:'costco gas:vehicle,canadian tire gas:vehicle,shell:vehicle,esso:vehicle,petro:vehicle,husky:vehicle,staples:office,microsoft:office,adobe:office,google:office,telus:phone,shaw:phone,rogers:phone,koodo:phone,fido:phone,bell canada:phone,home depot:supplies,rona:supplies,canada post:delivery,fedex:delivery,purolator:delivery,facebook:adv,kijiji:adv,service charge:bank,monthly fee:bank,netflix:personal,spotify:personal,liquor:personal'},
other:{label:'Something else',about:'A club, an event, a rental, a trip or a project',taxRate:0,on:{inv:true,time:true,km:true,space:false},cats:[...cl('income',`income|Main income
dues|Fees and dues
donations|Donations received
rentin|Rent received
invpay|Payment for something I billed
otherinc|Other income`),...cl('expense',`supplies|Supplies
food|Food and drinks
rent|Rent and venue
utility|Utilities, phone and internet
help|Helpers and services
repair|Repairs and maintenance
vehicle|Vehicle and transport
travel|Travel
insur|Insurance
adv|Advertising and printing
bank|Bank fees and interest
other|Other costs`),...cl('none','transfer|Transfer between accounts')],
rules:'shell:vehicle,esso:vehicle,petro:vehicle,husky:vehicle,staples:supplies,dollarama:supplies,home depot:repair,rona:repair,service charge:bank,monthly fee:bank'}};
let C={};const touch=()=>{C={}};
const FIXED=['invpay','transfer'];/* the app itself relies on these two */
let CATS=[],CAT={};
const DEF={kind:'home',name:'',owner:'',phone:'',email:'',addr:'',payNote:'',taxRate:0,instal:false,lock:'',openDate:'',lastBackup:'',ai:true,vehicle:'',on:{},cats:null,arch:false,accts:[{id:'chq',name:'Chequing',type:'bank',open:0},{id:'card',name:'Credit card',type:'card',open:0},{id:'cash',name:'Cash',type:'cash',open:0}],rules:[],home:{},odo:{},places:[]};
const freshBook=(kind,name)=>{const k=KINDS[kind];return JSON.parse(JSON.stringify({...DEF,kind,name,taxRate:k.taxRate,on:k.on,cats:k.cats,rules:k.rules.split(',').map(x=>{const i=x.lastIndexOf(':');return{k:x.slice(0,i),c:x.slice(i+1)}}),made:new Date().toISOString()}))};
const HOME=[['rent','Rent'],['mort','Mortgage interest (not principal)'],['ptax','Property tax'],['heat','Heating'],['power','Electricity'],['water','Water and sewer'],['hins','Home insurance'],['maint','Home repairs and maintenance']];

const COL={txns:'tx',receipts:'rc',people:'per',invoices:'inv',attendance:'att',trips:'trip',recon:'recon',plans:'plan',filings:'filing',dismissed:'dism'};
const S={set:{...DEF},loaded:{}};
function applySet(d){S.set={...DEF,...JSON.parse(JSON.stringify(d||{}))};if(!KINDS[S.set.kind])S.set.kind='other';if(!Array.isArray(S.set.cats)||!S.set.cats.length)S.set.cats=KINDS[S.set.kind].cats;CATS=S.set.cats;CAT=Object.assign(Object.create(null),Object.fromEntries(CATS.map(c=>[c.id,c])));touch()}
const biz=()=>S.set.kind==='biz',on=k=>(S.set.on||{})[k]!==false;
for(const k of Object.values(COL))S[k]=new Map();

const memo=(k,f)=>k in C?C[k]:(C[k]=f());
const all=k=>[...S[k].values()];
const acct=id=>S.set.accts.find(a=>a.id===id);
const acctName=id=>(acct(id)||{}).name||'Unknown account';
const perName=id=>(S.per.get(id)||{}).name||'Someone';
const activePeople=(d=today())=>all('per').filter(k=>(!k.end||k.end>=d)&&(!k.start||k.start<=d)).sort((a,b)=>a.name.localeCompare(b.name));

/* ---- invoices ---- Payments live only on the transaction (alloc: which invoice gets how much). */
const invTotal=i=>r2((i.items||[]).reduce((s,x)=>s+(+x.amt||0),0));
const paidMap=()=>memo('paid',()=>{const M=new Map();for(const t of S.tx.values())if(t.cat==='invpay')for(const a of t.alloc||[])M.set(a.inv,r2((M.get(a.inv)||0)+(+a.amt||0)));return M});
const invPaid=i=>paidMap().get(i.id)||0;
const invBal=i=>i.void?0:r2(invTotal(i)-invPaid(i));
const openInv=()=>all('inv').filter(i=>!i.void&&invBal(i)>.004).sort((a,b)=>a.date<b.date?-1:1);
const overdue=()=>openInv().filter(i=>i.due&&i.due<today());
const allocated=t=>t.cat==='invpay'?r2((t.alloc||[]).reduce((s,a)=>s+(S.inv.has(a.inv)&&!S.inv.get(a.inv).void?+a.amt||0:0),0)):0;
const nextNum=()=>String(Math.max(1000,...all('inv').map(i=>parseInt(i.num)||0))+1);
/* what a person actually paid in a calendar year, for their yearly receipt */
function perPaid(per,y){let total=0;const items=[];for(const t of S.tx.values()){if(t.cat!=='invpay'||!t.date.startsWith(y+'-'))continue;let v=0;for(const a of t.alloc||[]){const i=S.inv.get(a.inv);if(i&&i.per===per)v+=+a.amt||0}if(t.per===per)v+=t.amt-allocated(t);v=r2(v);if(v){total+=v;items.push({date:t.date,amt:v})}}return{total:r2(total),items:items.sort((a,b)=>a.date<b.date?-1:1)}}
function needInvoice(p){const last=dstr(new Date(+p.slice(0,4),+p.slice(5,7),0));return all('per').filter(k=>+k.fee>0&&(!k.start||k.start<=last)&&(!k.end||k.end>=p+'-01')&&!all('inv').some(i=>!i.void&&i.per===k.id&&i.period===p))}

/* ---- totals ---- Invoices count when billed, everything else when it moved. */
function summary(a,b){const R={inc:{},exp:{},fees:0,unc:0,uncAmt:0,norc:[]};const add=(o,k,v)=>{if(v)o[k]=r2((o[k]||0)+v)};
 for(const i of S.inv.values())if(!i.void&&i.date>=a&&i.date<=b)add(R.inc,'invpay',invTotal(i));
 for(const t of S.tx.values()){if(t.date<a||t.date>b)continue;const c=CAT[t.cat];if(!c){R.unc++;R.uncAmt+=t.amt;continue}
  if(c.type==='income'){const f=t.cat==='invpay'?0:+t.fee||0;add(R.inc,t.cat,r2(t.amt+f-allocated(t)));R.fees=r2(R.fees+f)}
  else if(c.type==='expense'){add(R.exp,t.cat,-t.amt);if(isNoRc(t))R.norc.push(t)}}
 const sum=o=>r2(Object.values(o).reduce((x,y)=>x+y,0));R.gross=sum(R.inc);R.spent=r2(sum(R.exp)+R.fees);R.net=r2(R.gross-R.spent);return R}
const isNoRc=t=>t.amt<0&&!t.rc&&CAT[t.cat]&&CAT[t.cat].type==='expense'&&(biz()?!['bank','wages'].includes(t.cat):!!CAT[t.cat].line);
const yearTrips=y=>all('trip').filter(t=>t.date.startsWith(y+'-'));
const bizKm=y=>r2(yearTrips(y).reduce((s,t)=>s+(+t.km||0),0));
const yearKm=y=>{const o=S.set.odo[y]||{};return Math.max(0,(+o.end||0)-(+o.start||0))};
const vehPct=y=>yearKm(y)&&S.set.odo[y].end?Math.min(1,bizKm(y)/yearKm(y)):0;
const homePct=y=>{const h=S.set.home[y]||{};if(!+h.total)return 0;return Math.min(1,((+h.shared||0)*Math.min(168,+h.hours||0)/168+(+h.excl||0))/+h.total)};
const homeCost=y=>r2(HOME.reduce((s,[k])=>s+(+(S.set.home[y]||{})[k]||0),0));
const vehCost=R=>r2(Object.entries(R.exp).reduce((s,[k,v])=>s+(CAT[k].rule==='vehicle'?v:0),0));
/* A business book adds up by T2125 line. Any other book simply adds up by category. */
function taxYear(y){return memo('ty'+y,()=>{const R=summary(y+'-01-01',y+'-12-31'),B=biz(),L={};const add=(line,name,v)=>{if(!v)return;L[line]=L[line]||{line,name,amt:0};L[line].amt=r2(L[line].amt+v)};let equip=0;
 for(const [k,v] of Object.entries(R.exp)){const c=CAT[k];if(!B){add(k,c.name,v);continue}if(c.rule==='cap'){equip=r2(equip+v);continue}const l=LINES[c.line]?c.line:'9270';add(l,LINES[l],r2(c.rule==='half'?v/2:c.rule==='vehicle'&&on('km')?v*vehPct(y):v))}
 if(B)add('8871',LINES[8871],R.fees);else add('_fees','Fees kept before you were paid',R.fees);
 const lines=Object.values(L).sort((a,b)=>B?(a.line<b.line?-1:1):b.amt-a.amt),exp=r2(lines.reduce((s,l)=>s+l.amt,0)),other=B?r2(Object.entries(R.inc).reduce((s,[k,v])=>s+(CAT[k]&&CAT[k].line==='8230'?v:0),0)):0;
 const before=r2(R.gross-exp),homeRaw=B&&on('space')?r2(homeCost(y)*homePct(y)):0,home=Math.min(homeRaw,Math.max(0,before));
 return{gross:R.gross,other,lines,exp,before,homeRaw,home,unused:r2(homeRaw-home),net:r2(before-home),equip,unc:R.unc,norc:R.norc,R}})}
/* costs a household can often use on a personal return */
const claimable=y=>CATS.filter(c=>TLINES[c.line]&&!biz()).map(c=>({c,amt:r2(-all('tx').filter(t=>t.cat===c.id&&t.date.startsWith(y+'-')).reduce((s,t)=>s+t.amt,0))})).filter(x=>x.amt);

/* ---- budget ---- */
const monthEnd=ym=>dstr(new Date(+ym.slice(0,4),+ym.slice(5,7),0));
const monthSum=ym=>memo('ms'+ym,()=>summary(ym+'-01',monthEnd(ym)));
const budgetRows=ym=>{const R=monthSum(ym);return CATS.filter(c=>c.type==='expense'&&(!c.off||R.exp[c.id])).map(c=>({c,limit:+c.budget||0,spent:R.exp[c.id]||0}))};
const budgetSum=ym=>{const L=budgetRows(ym).filter(x=>x.limit);return{n:L.length,limit:r2(L.reduce((s,x)=>s+x.limit,0)),spent:r2(L.reduce((s,x)=>s+x.spent,0)),over:L.filter(x=>x.spent>x.limit+.004)}};

/* ---- accounts and planning ---- */
const opening=a=>a.type==='card'?-(+a.open||0):+a.open||0;
function balance(id,d=today()){const a=acct(id);if(!a)return 0;const from=S.set.openDate||'0000';let v=opening(a);for(const t of S.tx.values())if(t.acct===id&&t.date<=d&&t.date>=from)v+=t.amt;return r2(v)}
const cashNow=()=>r2(S.set.accts.reduce((s,a)=>s+balance(a.id),0));
const taxPaid=y=>r2(-all('tx').filter(t=>t.cat==='tax'&&t.date.startsWith(y+'-')).reduce((s,t)=>s+t.amt,0));
const setAside=y=>r2(Math.max(0,Math.max(0,taxYear(y).net)*(+S.set.taxRate||0)/100-taxPaid(y)));
const hasYear=y=>all('tx').some(t=>t.date.startsWith(y+'-'))||all('inv').some(i=>i.date.startsWith(y+'-'));
function deadlines(){const y=+today().slice(0,4),t=today(),D=[];const add=(key,due,what,note)=>{const f=S.filing.has(key);if(f&&due<addDay(t,-45))return;D.push({key,due,what,note,done:f})};
 for(const p of [y-1,y]){if(!hasYear(p))continue;if(biz()){add('pay-'+p,(p+1)+'-04-30',`Pay any ${p} income tax and CPP you owe`,'Interest starts after this date');add('ret-'+p,(p+1)+'-06-15',`File your ${p} tax return with the T2125`,'Self-employed filing date')}else if(S.set.kind==='home')add('ret-'+p,(p+1)+'-04-30',`File your ${p} tax return and pay any tax you owe`,'June 15 to file if you or your spouse are self-employed')}
 if(S.set.instal)for(const m of ['03','06','09','12']){const d=y+'-'+m+'-15';if(d>=addDay(t,-45))add('ins-'+d,d,'CRA tax instalment','Amount is on your CRA reminder')}
 for(const p of S.plan.values())if(p.kind==='renew')D.push({key:'plan-'+p.id,plan:p.id,due:p.date,what:'Renew '+p.name,note:'',done:false});
 return D.sort((a,b)=>a.due<b.due?-1:1)}
const norm=s=>String(s||'').toLowerCase().replace(/[0-9#*]+/g,' ').replace(/[^a-z&' ]+/g,' ').replace(/\s+/g,' ').trim().split(' ').slice(0,4).join(' ');
const step=(d,ev)=>ev==='week'?addDay(d,7):ev==='2week'?addDay(d,14):addMonths(d,ev==='year'?12:1);
function repeats(){const t=today(),G=new Map();for(const x of S.tx.values()){if(x.date<addDay(t,-150)||!CAT[x.cat]||['transfer','tax','invpay','personal'].includes(x.cat))continue;const k=norm(x.desc)+(x.amt<0?'o':'i');G.set(k,(G.get(k)||[]).concat(x))}
 const out=[];for(const L of G.values()){if(L.length<3)continue;L.sort((a,b)=>a.date<b.date?-1:1);const gaps=L.slice(1).map((x,i)=>days(x.date,L[i].date)).sort((a,b)=>a-b),m=gaps[gaps.length>>1];const ev=m>=26&&m<=35?'month':m>=13&&m<=16?'2week':m>=6&&m<=8?'week':'';const last=L[L.length-1];if(!ev||days(t,last.date)>45)continue;out.push({name:last.desc,amt:r2(L.slice(-3).reduce((s,x)=>s+x.amt,0)/3),ev,last:last.date})}return out}
function forecast(){const t=today(),end=addDay(t,90),I=[];const add=(date,name,amt)=>I.push({date:date<t?t:date,name,amt:r2(amt),late:date<t});
 for(const i of openInv())add(i.due||i.date,'Invoice '+i.num+' · '+perName(i.per),invBal(i));
 for(let k=0;k<4;k++){const p=addMonths(t.slice(0,8)+'01',k).slice(0,7);if(p+'-01'>end)break;for(const c of needInvoice(p))add(p+'-01','Expected '+fm(p)+' · '+c.name,+c.fee)}
 for(const r of repeats()){let d=step(r.last,r.ev),n=0;while(d<=end&&n++<60){if(d>=t)add(d,r.name,r.amt);d=step(d,r.ev)}}
 for(const p of S.plan.values()){if(p.kind==='renew'){if(+p.amt&&p.date<=end&&p.date>=t)add(p.date,'Renew '+p.name,+p.amt);continue}let d=p.date,n=0;while(d&&d<=end&&n++<400){if(d>=t)add(d,p.name,+p.amt);if(p.every==='once')break;d=step(d,p.every)}}
 I.sort((a,b)=>a.date<b.date?-1:a.date>b.date?1:0);let run=cashNow(),low={bal:run,date:t};for(const x of I){run=r2(run+x.amt);x.bal=run;if(run<low.bal)low={bal:run,date:x.date}}
 const W=[];let bal=cashNow();for(let w=0;w<13;w++){const a=addDay(t,w*7),b=addDay(a,6);for(const x of I)if(x.date>=a&&x.date<=b)bal=x.bal;W.push({a,bal})}return{I,W,low}}

/* ---- time sheet ---- */
const mins=t=>{const [h,m]=t.split(':');return +h*60+ +m};
const rowHours=r=>r&&r.in&&r.out&&!r.abs?Math.max(0,mins(r.out)-mins(r.in))/60:0;
function monthHours(per,ym){let h=0,d=0;for(const a of S.att.values())if(a.date.startsWith(ym)){const v=rowHours((a.rows||{})[per]);if(v){h+=v;d++}}return{h:Math.round(h*100)/100,d}}

/* ---- sorting and matching ---- */
function guess(desc,amt){const d=String(desc).toLowerCase();let best=null;for(const r of S.set.rules||[])if(r.k&&d.includes(r.k)&&(!best||r.k.length>best.k.length))best=r;if(best&&CAT[best.c]&&!(amt>0&&CAT[best.c].type==='none')&&!(amt<0&&CAT[best.c].type==='income'))return best.c;
 const h=memo('hist',()=>{const M=new Map();for(const t of all('tx').filter(t=>t.cat&&t.ok!==false&&t.cat!=='invpay').sort((a,b)=>a.date<b.date?-1:1))M.set(norm(t.desc)+(t.amt<0?'o':'i'),t.cat);return M}).get(norm(desc)+(amt<0?'o':'i'));if(h&&CAT[h])return h;
 if(/payment.*thank|thank you.*payment|payment received|credit card pay|visa pay|mastercard pay/.test(d))return'transfer';if(/receiver general|cra |canada revenue/.test(d)&&amt<0&&CAT.tax)return'tax';return''}
/* a deposit that carries a person's name and equals exactly one unpaid invoice */
function matchFee(desc,amt){if(amt<=0)return null;const w=norm(desc.replace(/[^A-Za-z ]/g,' ')).split(' ');const words=new Set(String(desc).toLowerCase().split(/[^a-z]+/).concat(w));
 const hit=openInv().filter(i=>{const k=S.per.get(i.per)||{};return Math.abs(invBal(i)-amt)<.005&&String((k.alias||'')+' '+(k.name||'')).toLowerCase().split(/[^a-z]+/).some(x=>x.length>2&&words.has(x))});return hit.length===1?hit[0]:null}
const words=s=>new Set(String(s||'').toLowerCase().split(/[^a-z]+/).filter(w=>w.length>2));
function receiptMatches(r){if(r.total==null)return[];const V=words(r.vendor);return all('tx').filter(t=>!t.rc&&t.amt<0&&Math.abs(-t.amt-r.total)<.015).map(t=>{const d=r.date?Math.abs(days(t.date,r.date)):3;return{t,score:(d<=1?3:d<=4?2:d<=10?1:-5)+[...words(t.desc)].filter(w=>V.has(w)).length*2}}).filter(x=>x.score>0).sort((a,b)=>b.score-a.score)}
const bestMatch=r=>{const L=receiptMatches(r);return L.length&&(L.length<2||L[0].score>L[1].score)?L[0].t:null};
function hash(s){let a=5381,b=52711;for(let i=0;i<s.length;i++){const c=s.charCodeAt(i);a=(a*33^c)|0;b=(b*31^c)|0}return'i'+(a>>>0).toString(36)+(b>>>0).toString(36)}
function parseCSV(t){const R=[];let row=[],f='',q=false;t=t.replace(/^\uFEFF/,'');const end=()=>{row.push(f);f='';if(row.some(x=>x.trim()))R.push(row);row=[]};for(let i=0;i<t.length;i++){const c=t[i];if(q){if(c==='"'){if(t[i+1]==='"'){f+='"';i++}else q=false}else f+=c}else if(c==='"')q=true;else if(c===','){row.push(f);f=''}else if(c==='\n'||c==='\r'){if(c==='\r'&&t[i+1]==='\n')i++;end()}else f+=c}end();return R}
function pdate(s,fmt='MDY'){s=String(s||'').trim();let y,m,d,x;if(x=s.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})/))[,y,m,d]=x;else if(x=s.match(/^(\d{4})(\d\d)(\d\d)$/))[,y,m,d]=x;else if(x=s.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d\d)\b/)){[,m,d,y]=x;if(fmt==='DMY'||+m>12)[m,d]=[d,m];if(y.length===2)y='20'+y}else if(/[a-z]{3}/i.test(s)&&/\d{4}/.test(s)){const v=new Date(s);return isNaN(v)?'':dstr(v)}else return'';
 const v=new Date(+y,+m-1,+d);return v.getMonth()===+m-1&&v.getDate()===+d?dstr(v):''}
/* rows [{date,desc,amt}] -> what to add, what to join to something typed in by hand, what is already there */
function planImport(rows,acctId){const seen=new Map(),have=new Set(all('tx').map(t=>t.imp).filter(Boolean)),used=new Set(),paid=new Set(),out={add:[],join:[],skip:0};
 for(const r of rows){const key=[acctId,r.date,r.desc.toLowerCase(),r.amt.toFixed(2)].join('|');const n=(seen.get(key)||0)+1;seen.set(key,n);const id=hash(key+'|'+n);if(have.has(id)){out.skip++;continue}
  const m=all('tx').find(t=>!t.imp&&!used.has(t.id)&&t.acct===acctId&&Math.abs(t.amt-r.amt)<.005&&Math.abs(days(t.date,r.date))<=5);if(m){used.add(m.id);out.join.push({t:m,imp:id});continue}
  const t={date:r.date,desc:r.desc,amt:r2(r.amt),acct:acctId,cat:'',src:'import',imp:id,ok:false};const i=matchFee(r.desc,t.amt);if(i&&!paid.has(i.id)){paid.add(i.id);t.cat='invpay';t.alloc=[{inv:i.id,amt:t.amt}]}else t.cat=guess(r.desc,t.amt);out.add.push(t)}
 return out}

/* ---- books check ---- */
function check(){return memo('chk',()=>{const t=today(),y=+t.slice(0,4),I=[],T=all('tx');const add=(sev,key,title,detail,fix,ids=[])=>I.push({sev,key,title,detail,fix,ids,dis:S.dism.has(key)});
 const G=new Map();for(const x of T){const k=x.acct+x.amt;G.set(k,(G.get(k)||[]).concat(x))}
 for(const L of G.values()){L.sort((a,b)=>a.date<b.date?-1:1);for(let i=1;i<L.length;i++){const a=L[i-1],b=L[i];if(days(b.date,a.date)<=3&&(a.date===b.date||norm(a.desc)===norm(b.desc)))add(1,'dup-'+a.id+'-'+b.id,'Possible duplicate: '+money(a.amt),`“${a.desc}” on ${fd(a.date)} and “${b.desc}” on ${fd(b.date)}. Dismiss this if both are real.`,['Open the later one','editTx:'+b.id],[a.id,b.id])}}
 for(const i of overdue())add(days(t,i.due)>30?0:1,'od-'+i.id,`${perName(i.per)}: invoice ${i.num} is overdue`,`${money(invBal(i))} was due ${fd(i.due)}.`,['Open invoice','editInv:'+i.id]);
 for(const d of deadlines())if(!d.done){const n=days(d.due,t);if(n<0)add(0,'dl-'+d.key,'Past due: '+d.what,'It was due '+fd(d.due)+'.',['Open plan','go:plan']);else if(d.plan&&n<=45)add(1,'rn-'+d.key+d.due,d.what+' by '+fd(d.due),n+' days left.',['Open plan','go:plan'])}
 const list=(sev,k,L,title,detail,f)=>{if(L.length)add(sev,k+'-'+L.length,L.length+' '+(L.length===1?title.replace('transactions','transaction').replace('purchases','purchase').replace('categories','category'):title),detail,['Show them','txFilter:'+f],L.map(x=>x.id))};
 list(1,'unc',T.filter(x=>!x.cat),'transactions with no category','They are left out of your totals.','unc');
 list(1,'norc',T.filter(x=>isNoRc(x)&&x.date>=(y-1)+'-01-01'),biz()?'business purchases with no receipt':'purchases you may claim, with no receipt','CRA can refuse a cost that has no receipt.','norc');
 list(2,'sug',T.filter(x=>x.cat&&x.ok===false),'automatic categories not checked yet','Usually right, but worth a look.','rev');
 if(biz())list(2,'pers',T.filter(x=>CAT[x.cat]?.type==='expense'&&/netflix|spotify|disney|crave|prime video|liquor|skip ?the|doordash|uber ?eats|cineplex|playstation|xbox|sephora/.test(x.desc.toLowerCase())),'purchases that might be personal','Change them to Personal if they were not for the business.','pers');
 const rcs=all('rc').filter(r=>!r.tx&&r.status!=='reading');if(rcs.length)add(1,'rc-'+rcs.length,rcs.length+(rcs.length===1?' receipt':' receipts')+' not attached','Attach each one to its purchase, or add it as a cash purchase.',['Open receipts','go:receipts']);
 for(const a of S.set.accts){if(a.type==='cash'||!T.some(x=>x.acct===a.id&&x.src==='import'))continue;const l=all('recon').filter(r=>r.acct===a.id).sort((p,q)=>p.end<q.end?1:-1)[0];if(!l||days(t,l.end)>45)add(2,'rec-'+a.id+(l?l.end:''),a.name+(l?' not reconciled since '+fd(l.end):' has never been reconciled'),'Matching your statement shows that nothing is missing or counted twice.',['Reconcile','go:reconcile'])}
 for(const a of S.att.values())if(a.date<t&&a.date>=addDay(t,-60))for(const [k,r] of Object.entries(a.rows||{}))if(on('time')&&r.in&&!r.out&&!r.abs&&S.per.has(k))add(1,'att-'+a.date+k,`${perName(k)} has no finish time on ${fd(a.date)}`,'The hours for that day are not counted.',['Open that day','attDay:'+a.date]);
 {const ym=t.slice(0,7);for(const x of budgetSum(ym).over)add(1,'bud-'+ym+x.c.id,x.c.name+' is over budget this month',`${money(x.spent)} spent of ${money(x.limit)}.`,['Open budget','go:budget'])}
 if(biz()&&on('space')&&hasYear(y)&&!homePct(y))add(1,'space-'+y,'Work space at home for '+y+' is not filled in','If you work from home you may be missing a claim for part of your rent, heat and power. Dismiss this if you do not.',['Fill it in','go:space']);
 if(biz()&&on('km')&&vehCost(summary(y+'-01-01',y+'-12-31'))>0&&!vehPct(y))add(1,'km-'+y,'Vehicle costs are not counted yet','Add trips and your odometer readings so the business share can be worked out.',['Open mileage','go:mileage']);
 if(T.length>20&&(!S.set.lastBackup||days(t,S.set.lastBackup)>30))add(2,'bk-'+t.slice(0,7),'Time for a backup',S.set.lastBackup?'Your last one was '+fd(S.set.lastBackup)+'.':'You have not downloaded one yet.',['Download backup','backup']);
 return I.sort((a,b)=>a.sev-b.sev)})}
