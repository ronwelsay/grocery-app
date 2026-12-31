// All helpers live inside this IIFE: the file used to declare
// const DISCOUNT_LABEL (and others) at top level, which collided with
// the same-named var in index.html's inline script and threw
// 'SyntaxError: Identifier DISCOUNT_LABEL has already been declared',
// killing the WHOLE inline script on a real phone (no go(), no nav
// wiring, no renderList — dead tabs + empty list in v9). Only
// parseZones escapes, as window.parseZones / module.exports.
(function(){
'use strict';
 // Zone-based receipt parsing over row strings built from OCR word boxes.
 // v9 (Dec 30, 2026): same rules as the line parser in index.html —
 // keep the two in sync. Fixes for the Dec 30 receipt (v8 read $14.05,
 // should be $16.05):
 //  (a) tax/GST lines are NEVER items — including "G= GST 5% … 0.10",
 //      and payment / "Number of Items" / CARD lines;
 //  (b) discount lines (Member Pricing, DIGITAL COUPON, ARCP, any
 //      negative-price line) are applied to the previous item, never
 //      pushed as rows — previously only ARCP was, so Member Pricing
 //      and DIGITAL COUPON became -$0.50 / -$1.00 "items";
 //  (c) a weight/qty line ("1.055 kg @ $1.72/kg 1.81", or its misread
 //      fragment "72/KG 1.81") stays attached to its item name instead
 //      of becoming a standalone row;
 //  (d) pending (an item name read without its price line) survives a
 //      discount line and a department header — a discount must not
 //      clear it, or the item between two discount lines is dropped.
 const lev=(a,b)=>{let p=[...Array(b.length+1).keys()];for(let i=1;i<=a.length;i++){const c=[i];for(let j=1;j<=b.length;j++)c[j]=Math.min(p[j]+1,c[j-1]+1,p[j-1]+(a[i-1]!==b[j-1]));p=c}return p[b.length]};
 const PRICE=/(-?)\s*\$?(\d{1,4})[.,]\s?(\d{2})(-?)(?:\s+[A-Z]{1,4})?$/;
 const cents=m=>(m[1]||m[4]?-1:1)*(+m[2]*100+ +m[3]);
 const label=r=>r.replace(PRICE,'').toUpperCase().replace(/[^A-Z]/g,'');
 const near=(r,w)=>{const s=label(r).slice(0,w.length);return s.length>=4&&lev(s,w)<=Math.floor(w.length/4)};
 const DISCOUNT_LABEL=/MEMBER PRICING|DIGITAL COUPON|ARCP|COUPON|DISCOUNT|MEMBER SAVINGS/i;
 function isWeightOnlyText(t){
  const x=String(t||'').replace(/\d+(?:\.\d+)?\s*(?:kg|g|lb)\b/gi,'').replace(/[\d\.\s$\/@]/g,'').toUpperCase().trim();
  return x===''||x==='KG'||x==='G'||x==='LB'||x==='KGS';
 }
 function stripWeight(name){
  return name.replace(/\s*@\s*\$?[\d.]+(?:\/(?:kg|lb))?/gi,'')
   .replace(/\s*\d+(?:\.\d+)?\s*\/\s*(?:kg|lb)\b/gi,'')
   .replace(/\s*\d+(?:\.\d+)?\s*(?:kg|g|lb)\b/gi,'').trim();
 }
 function parseZones(lines){
 const rows=lines.map(l=>l.normalize('NFKC').trim()).filter(Boolean);
 let end=rows.findIndex(r=>near(r,'SUBTOTAL')||near(r,'TOTAL'));
 const found=end>=0;if(!found)end=rows.length;
 let start=rows.findIndex((r,i)=>i<end&&(/^\d{2}\s*-\s*[A-Z]/.test(r)||/\d{10,}/.test(r)));
 if(start<0)start=0;
 const items=[];let pending='';
 for(const r of rows.slice(start,end)){
 if(/^\d{2}\s*-\s*[A-Z]/.test(r))continue;// department header — pending survives (v9d)
 const m=r.match(PRICE);
 // Tax / footer lines inside the zone are never items (v9a).
 if(/\b(GST|PST|HST|TAX)\b/i.test(r)||/^\s*G\s*=/.test(r)||/NUMBER OF ITEMS/i.test(r)||/^CARD\b/i.test(r)||/DIG STAMP/i.test(r))continue;
 // Discount line (v9b): apply to the previous item, never a row.
 // Pending (an item name without its price yet) survives a discount.
 if(DISCOUNT_LABEL.test(r)||(m&&cents(m)<0)){
  if(m&&items.length){
   const disc=Math.abs(cents(m));
   const lbl=r.replace(PRICE,'').trim()||'discount';
   items.at(-1).cents=Math.max(0,items.at(-1).cents-disc);
  }
  continue}
 if(!m){pending=r;continue}
 let text=r.slice(0,m.index).trim();
 if(/^\d+\s*@/.test(text)||(/^\d/.test(text)&&/kg|@/i.test(text)))text=(pending?pending+' ':'')+text;// weight/qty line belongs to the name above
 pending='';
 // Weight-only line (v9c): its price belongs to the previous item —
 // or to a pending item name that has no price line of its own yet.
 if(isWeightOnlyText(text)){
  if(pending){items.push({name:stripWeight(pending),qty:1,cents:cents(m)});pending='';continue}
  if(items.length){items.at(-1).cents=cents(m);continue}
  continue}
 // v8 fix (Dec 28, 2026): the "(2)" quantity regex had no capture group,
 // so q[1] was undefined and qty came out NaN. Added the group.
 const q=text.match(/^\((\d+)\)/)||text.match(/(\d+)\s*@\s*\$?[\d.]+/);
 const name=stripWeight(text.replace(/^\(\d+\)/,'').replace(/\d{8,}/,'').replace(/\d+\s*@\s*\S+/,'').trim());
 if(!name||name.length<2)continue;
 items.push({name,qty:q?+q[1]:1,cents:cents(m)});
 }
 const sum=items.reduce((s,i)=>s+i.cents,0);
 // printed subtotal and total: check both, so one misread does not decide it
 const printed=rows.slice(end,end+3).filter(r=>near(r,'SUBTOTAL')||near(r,'TOTAL'))
 .map(r=>r.match(PRICE)).filter(Boolean).map(cents);
 const verified=items.length>0&&printed.includes(sum);
 return{items,sum:sum/100,printed:printed.map(c=>c/100),verified};
 }
if(typeof window!=='undefined')window.parseZones=parseZones;
if(typeof module!=='undefined')module.exports={parseZones};
})();
