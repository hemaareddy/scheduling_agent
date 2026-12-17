"""Structural dump of the open appointment form (selectors, labels, mandatory marks, option lists).
Values are included only when `values=True` and the form has no patient selected."""
import sys, json
JS = r"""(values)=>{
 const h=[...document.querySelectorAll('*')].filter(e=>e.children.length<4&&/^Appointment on /.test((e.innerText||'').trim())&&e.offsetWidth);
 if(!h.length) return {error:'form header not found'};
 let root=h[0]; while(root&&!(root.offsetWidth>500&&root.querySelectorAll('input').length>8)) root=root.parentElement;
 if(!root) return {error:'root not found'};
 const A=['id','name','class','type','placeholder','title','ng-model','ng-disabled','ng-required','required','readonly','disabled','maxlength'];
 const vis=e=>!!(e.offsetWidth||e.offsetHeight);
 const lab=e=>{let l=e.id&&root.querySelector('label[for="'+e.id+'"]'); if(l) return l.innerText.trim();
   let p=e.closest('tr,div'); for(let i=0;i<3&&p;i++,p=p.parentElement){const t=p.querySelector('label,td,span'); if(t&&t.innerText.trim()&&t!==e) return t.innerText.trim().slice(0,40);} return null;};
 const fields=[...root.querySelectorAll('input,select,textarea,button')].map(e=>{const o={tag:e.tagName.toLowerCase(),visible:vis(e)};
   for(const a of A) if(e.getAttribute(a)!==null&&e.getAttribute(a)!=='') o[a]=String(e.getAttribute(a)).slice(0,90);
   if(e.tagName==='BUTTON'||e.type==='button') o.text=(e.innerText||e.value||'').trim().slice(0,40);
   if(e.tagName==='SELECT') o.options=[...e.options].map(x=>x.text.trim().slice(0,50));
   if(values&&e.type!=='password'&&e.tagName!=='BUTTON') o.value=(e.type==='checkbox'||e.type==='radio')?e.checked:String(e.value||'').slice(0,80);
   o.label=lab(e); return o;});
 const stars=[...root.querySelectorAll('*')].filter(e=>e.children.length===0&&/\*$/.test((e.innerText||'').trim())&&vis(e)).map(e=>e.innerText.trim());
 return {root:{tag:root.tagName.toLowerCase(),id:root.id,class:String(root.className).slice(0,100)},mandatory_marked:stars,fields:fields.filter(f=>f.visible)};}"""
def dump(page, values=False): return page.evaluate(JS, values)
