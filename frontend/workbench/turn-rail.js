'use strict';
// Reusable turn navigation. Incoming strings are rendered as text, never as HTML.
window.MakeTurnRail = function ({label, turnLabel, onNavigate}) {
 const el=(tag,cls)=>{const n=document.createElement(tag);if(cls)n.className=cls;return n;};
 const nav=el('nav','bp-turn-rail');
 nav.setAttribute('aria-label',label);nav.hidden=true;
 const ticks=el('ol','bp-turn-rail-ticks');
 const select=el('select','bp-turn-rail-select');
 select.setAttribute('aria-label',label);
 const preview=el('div','bp-turn-rail-preview');
 const title=el('strong'),snippet=el('span');
 preview.append(title,snippet);preview.hidden=true;preview.setAttribute('aria-hidden','true');
 nav.append(ticks,select,preview);
 let items=[],buttons=[],active=-1,hovered=null,focused=null;
 const hide=()=>{preview.hidden=true;};
 function show(){
  const button=hovered??focused;
  const item=button&&items[buttons.indexOf(button)];
  if(!item){hide();return;}
  title.textContent=item.question;
  snippet.textContent=item.preview??'';
  snippet.hidden=!item.preview;
  preview.hidden=false;
  const navHeight=nav.clientHeight, y=button.getBoundingClientRect().top-nav.getBoundingClientRect().top;
  preview.style.top=Math.max(0,Math.min(y,navHeight-preview.offsetHeight))+'px';
 }
 function setActive(key){
  const index=items.findIndex(item=>item.key===key);
  if(index===active)return;
  buttons[active]?.removeAttribute('aria-current');
  active=index;
  if(index<0)return;
  const button=buttons[index];
  button.setAttribute('aria-current','location');
  select.value=String(index);
  const offset=button.getBoundingClientRect().top-ticks.getBoundingClientRect().top+ticks.scrollTop;
  if(offset<ticks.scrollTop)ticks.scrollTop=offset;
  else if(offset+button.offsetHeight>ticks.scrollTop+ticks.clientHeight)
   ticks.scrollTop=offset+button.offsetHeight-ticks.clientHeight;
 }
 function replace(next){
  const focusedIndex=buttons.indexOf(document.activeElement);
  const oldKey=items[active]?.key, focusedKey=items[focusedIndex]?.key;
  items=next;active=-1;hovered=null;focused=null;
  ticks.replaceChildren();select.replaceChildren();hide();
  nav.hidden=items.length<2;
  if(nav.hidden){buttons=[];return;}
  buttons=items.map((item,index)=>{
   const title=turnLabel(index+1,item.question);
   const row=el('li'),button=el('button','bp-turn-rail-tick'),option=el('option');
   button.type='button';button.setAttribute('aria-label',title);
   button.addEventListener('click',()=>onNavigate(item.key));
   button.addEventListener('pointerenter',event=>{if(event.pointerType==='mouse'){hovered=button;show();}});
   button.addEventListener('pointerleave',()=>{hovered=null;show();});
   button.addEventListener('focus',()=>{focused=button;show();});
   button.addEventListener('blur',()=>{focused=null;show();});
   button.addEventListener('keydown',event=>{
    const dest={ArrowUp:index-1,ArrowDown:index+1,Home:0,End:items.length-1}[event.key];
    if(typeof dest!=='number')return;
    event.preventDefault();buttons[Math.min(items.length-1,Math.max(0,dest))]?.focus();
   });
   row.append(button);ticks.append(row);
   option.value=String(index);option.textContent=title;select.append(option);
   return button;
  });
  setActive(oldKey??items[0].key);
  if(focusedIndex>=0)buttons[items.findIndex(item=>item.key===focusedKey)]?.focus({preventScroll:true});
 }
 ticks.addEventListener('scroll',show,{passive:true});
 select.addEventListener('change',()=>{const item=items[Number(select.value)];if(item)onNavigate(item.key);});
 return {node:nav,replace,setActive};
};
