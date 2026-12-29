// Zone-based receipt parsing over row strings built from OCR word boxes.
const lev=(a,b)=>{let p=[...Array(b.length+1).keys()];for(let i=1;i<=a.length;i++){const c=[i];for(let j=1;j<=b.length;j++)c[j]=Math.min(p[j]+1,c[j-1]+1,p[j-1]+(a[i-1]!==b[j-1]));p=c}return p[b.length]};
const PRICE=/(-?)\s*\$?(\d{1,4})[.,]\s?(\d{2})(-?)(?:\s+[A-Z]{1,4})?$/;
const cents=m=>(m[1]||m[4]?-1:1)*(+m[2]*100+ +m[3]);
const label=r=>r.replace(PRICE,'').toUpperCase().replace(/[^A-Z]/g,'');
const near=(r,w)=>{const s=label(r).slice(0,w.length);return s.length>=4&&lev(s,w)<=Math.floor(w.length/4)};
function parseZones(lines){
const rows=lines.map(l=>l.normalize('NFKC').trim()).filter(Boolean);
let end=rows.findIndex(r=>near(r,'SUBTOTAL')||near(r,'TOTAL'));
const found=end>=0;if(!found)end=rows.length;
let start=rows.findIndex((r,i)=>i<end&&(/^\d{2}\s*-\s*[A-Z]/.test(r)||/\d{10,}/.test(r)));
if(start<0)start=0;
const items=[];let pending='';
for(const r of rows.slice(start,end)){
if(/^\d{2}\s*-\s*[A-Z]/.test(r))continue;// department header
const m=r.match(PRICE);
if(/ARCP/i.test(r)){if(m&&items.length)items.at(-1).cents-=Math.abs(cents(m));continue}
if(!m){pending=r;continue}
let text=r.slice(0,m.index).trim();
if(/^\d+\s*@/.test(text))text=pending+' '+text;// "2 @ $5.50" belongs to the name above
pending='';
// v8 fix (Dec 28, 2026): the "(2)" quantity regex had no capture group,
// so q[1] was undefined and qty came out NaN. Added the group.
const q=text.match(/^\((\d+)\)/)||text.match(/(\d+)\s*@/);
const name=text.replace(/^\(\d+\)/,'').replace(/\d{8,}/,'').replace(/\d+\s*@\s*\S+/,'').trim();
items.push({name,qty:q?+q[1]:1,cents:cents(m)});
}
const sum=items.reduce((s,i)=>s+i.cents,0);
// printed subtotal and total: check both, so one misread does not decide it
const printed=rows.slice(end,end+3).filter(r=>near(r,'SUBTOTAL')||near(r,'TOTAL'))
.map(r=>r.match(PRICE)).filter(Boolean).map(cents);
const verified=items.length>0&&printed.includes(sum);
return{items,sum:sum/100,printed:printed.map(c=>c/100),verified};
}
if(typeof module!=='undefined')module.exports={parseZones};
