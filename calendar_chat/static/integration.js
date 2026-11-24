/* Additive OM chatbot integration. Existing home/category navigation is preserved. */
(function(){
  'use strict';
  const dock=document.querySelector('#assistant-dock'),chips=document.querySelector('#glass-suggestions');
  const followups=document.querySelector('#followup-suggestions');
  const opener=document.querySelector('#floating-assistant');
  let home=null,lastResult=null;
  function event(name,category=null){
    // Explicit opt-in only; no text, persistent user ID, or third-party analytics.
    try{if(localStorage.getItem('om.analytics.consent')!=='yes')return;}catch(_){return;}
    fetch('/api/events',{method:'POST',credentials:'same-origin',headers:authorizedHeaders({'Content-Type':'application/json'}),
      body:JSON.stringify({event:name,category}),keepalive:true}).catch(()=>{});
  }
  function open(){location.hash='chat';event('chat_opened');}
  opener.addEventListener('click',open);
  function button(question,title,category,kind){
    const item=document.createElement('button');item.type='button';item.className=kind;
    const icons={nalla_neram:'☀️',thithi:'🌙',nakshatra:'⭐',festival:'🗓',yogam:'⚖️',
      chandrashtamam:'☸️',rasi_palan:'🛕',calendar_by_date:'📅',panchangam:'📋',important_days:'✦'};
    const icon=document.createElement('span');icon.className='followup-icon';icon.setAttribute('aria-hidden','true');icon.textContent=icons[category]||'✦';
    const copy=document.createElement('span');copy.className='followup-copy';copy.textContent=title;
    item.append(icon,copy);item.dataset.intent=category||'';
    item.addEventListener('click',()=>{
      if(document.querySelector('#send').disabled)return;
      open();event(kind==='glass-chip'?'suggestion_tapped':'followup_tapped',category);void submit(question);
    });return item;
  }
  function updateDock(){
    dock.hidden=location.hash==='#chat';
  }
  function renderFollowups(result){
    followups.replaceChildren();
    const target=result.data?.day?.date || result.diagnostics?.resolved_date || null;
    const options=[];
    if(result.status==='ok'&&result.intent==='nalla_neram'){
      options.push(['மாலையில் மட்டும் சொல்லுங்கள்.','மாலையில் மட்டும்','nalla_neram']);
      options.push(['நாளைக்கு எப்படி?','நாளைக்கு எப்படி?','nalla_neram']);
    }
    if(home){for(const item of home.suggestions||[]){
      if(item.intent===result.intent)continue;
      // Reuse the answer date, not stale today metadata, for contextual categories.
      const question=target?item.question.replace(/\d{4}-\d{2}-\d{2}$/,target):item.question;
      options.push([question,item.title,item.intent]);
    }}
    for(const [question,title,category] of options.slice(0,10))followups.append(button(question,title,category,'followup-chip'));
    followups.parentElement.hidden=!options.length;
  }
  document.addEventListener('om:home',e=>{
    home=e.detail;chips.replaceChildren();
    for(const id of ['nalla_neram','thithi','nakshatra','festival']){
      const item=home.suggestions.find(s=>s.id===id);if(item)chips.append(button(item.question,item.title,item.intent,'glass-chip'));
    }
    renderFollowups(lastResult||{status:'idle',data:{},diagnostics:{}});
    updateDock();event('home_opened');
  });
  document.addEventListener('om:answer',e=>{lastResult=e.detail;renderFollowups(lastResult);});
  window.addEventListener('hashchange',updateDock);updateDock();
  // Float only when the reserved area is fully visible, so no category is covered.
  const zone=document.querySelector('#assistant-zone');
  if('IntersectionObserver' in window){
    const observer=new IntersectionObserver(entries=>{
      dock.classList.toggle('docked',entries[0].intersectionRatio>=.98);
    },{threshold:[0,.98,1]});observer.observe(zone);
  }
  document.querySelector('#chat-retry').addEventListener('click',()=>{
    const message=document.querySelector('#message').value;if(message.trim())void submit(message);
  });
  document.querySelector('#scroll-top').addEventListener('click',()=>window.scrollTo({top:0,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'}));
})();
