/* Date-aware shortcuts into the existing text chat. No speech/audio APIs. */
(function(root){
  'use strict';
  const symbols={sun:'☀',clock:'◷',spark:'✧',star:'✦',moon:'☾',flower:'❋',zodiac:'♋',leaf:'❦',calendar:'▦',orbit:'◎',home:'⌂'};
  function kolkataDate(now=new Date()) {
    return new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(now);
  }
  function carousel(track,env=root) {
    let frame=null,last=null,pausedUntil=0,direction=1,dragging=false,hover=false,focus=false,disposed=false,remainder=0;
    const media=env.matchMedia('(prefers-reduced-motion: reduce)');
    const pause=()=>{pausedUntil=env.performance.now()+6000;};
    const down=()=>{dragging=true;pause();};
    const up=()=>{dragging=false;pause();};
    const enter=event=>{if(event.pointerType!=='touch'){hover=true;pause();}};
    const leave=()=>{hover=false;pause();};
    const focusIn=()=>{focus=true;pause();};
    const focusOut=()=>{focus=false;pause();};
    const listeners=[['pointerdown',down],['pointerup',up],['pointercancel',up],['pointerenter',enter],
      ['pointerleave',leave],['focusin',focusIn],['focusout',focusOut],['wheel',pause],['keydown',pause],['click',pause]];
    for(const [event,fn] of listeners) track.addEventListener(event,fn,{passive:true});
    // Pointer-up may happen outside the rail after a drag.
    env.addEventListener('pointerup',up,{passive:true});
    function tick(now){
      if(disposed)return;
      const delta=last===null?0:Math.min(now-last,50);last=now;
      if(!media.matches && !env.document.hidden && !dragging && !hover && !focus && now>=pausedUntil){
        const edge=track.scrollWidth-track.clientWidth;
        if(edge>1){
          // Bounce gently at the ends; no cloned buttons or abrupt loop jump.
          if(track.scrollLeft>=edge-1)direction=-1;
          if(track.scrollLeft<=1)direction=1;
          remainder+=delta*.014;
          if(remainder>=1){const pixels=Math.floor(remainder);track.scrollLeft+=direction*pixels;remainder-=pixels;}
        }
      }
      frame=env.requestAnimationFrame(tick);
    }
    frame=env.requestAnimationFrame(tick);
    return ()=>{disposed=true;env.cancelAnimationFrame(frame);env.removeEventListener('pointerup',up);
      for(const [event,fn] of listeners)track.removeEventListener(event,fn);};
  }
  function mount(env=root){
    const document=env.document;
    const home=document.querySelector('#home-screen'),chat=document.querySelector('#chat-screen');
    const featured=document.querySelector('#featured-cards'),questions=document.querySelector('#question-grid');
    const status=document.querySelector('#home-status'),retry=document.querySelector('#home-retry');
    const dateNode=document.querySelector('#today-date'),tamilDate=document.querySelector('#tamil-date');
    let cache=null,inflight=null,controller=null,disposed=false,stopCarousel=()=>{};
    let pointer=null,dragged=false;
    featured.addEventListener('pointerdown',e=>{pointer={x:e.clientX,y:e.clientY};dragged=false;},{passive:true});
    featured.addEventListener('pointermove',e=>{if(pointer && Math.hypot(e.clientX-pointer.x,e.clientY-pointer.y)>9)dragged=true;},{passive:true});
    function navigate(){
      const inChat=env.location.hash==='#chat';home.hidden=inChat;chat.hidden=!inChat;
      if(inChat)document.querySelector('#chat-title').focus({preventScroll:true});
      else void load();
    }
    function ask(item){
      if(document.querySelector('#send').disabled)return;
      if(disposed || !cache || item.date!==kolkataDate() || !cache.suggestions.some(s=>s.id===item.id&&s.question===item.question)){
        cache=null;void load(true);return;
      }
      if(typeof env.submit!=='function')return;
      env.location.hash='chat';home.hidden=true;chat.hidden=false;
      void env.submit(item.question);
    }
    function card(item,index,isFeatured){
      const button=document.createElement('button');button.type='button';button.className=`suggestion tone-${index%6} ${isFeatured?'feature':'compact'}`;
      const icon=document.createElement('span');icon.className='card-icon';icon.setAttribute('aria-hidden','true');icon.textContent=symbols[item.icon]||'✦';
      const copy=document.createElement('span');copy.className='card-copy';
      const title=document.createElement('span');title.className='card-title';title.textContent=item.title;
      const hint=document.createElement('span');hint.className='card-hint';hint.lang='en';hint.textContent=item.hint;
      copy.append(title,hint);button.append(icon,copy);
      const arrow=document.createElement('span');arrow.className='card-arrow';arrow.textContent='↗';arrow.setAttribute('aria-hidden','true');button.append(arrow);
      button.addEventListener('click',event=>{if(isFeatured&&dragged&&event.detail!==0)return;ask(item);});
      return button;
    }
    function render(data){
      stopCarousel();featured.replaceChildren();questions.replaceChildren();
      dateNode.textContent=new Intl.DateTimeFormat('ta-IN',{timeZone:'Asia/Kolkata',weekday:'long',day:'numeric',month:'long',year:'numeric'}).format(new Date(data.date+'T12:00:00+05:30'));
      const day=data.tamil_date;
      tamilDate.textContent=day?`${day.month} ${day.day}`:'இந்தத் தேதிக்கான பதிவுகள் கிடைக்கவில்லை.';
      const items=Array.isArray(data.suggestions)?data.suggestions.filter(s=>s&&typeof s.id==='string'&&
        typeof s.title==='string'&&typeof s.hint==='string'&&typeof s.question==='string'&&
        s.question.trim()&&s.question.length<=1000&&s.date===data.date):[];
      cache={...data,suggestions:items};
      document.dispatchEvent(new CustomEvent('om:home',{detail:cache}));
      if(!items.length){status.textContent='இன்றைய கேள்விகள் கிடைக்கவில்லை.';retry.hidden=false;return;}
      (data.featured||items.slice(0,6)).filter(s=>items.some(i=>i.id===s.id)).forEach((item,index)=>featured.append(card(item,index,true)));
      items.slice(0,10).forEach((item,index)=>questions.append(card(item,index,false)));
      status.textContent='';retry.hidden=true;stopCarousel=carousel(featured,env);
    }
    async function load(force=false){
      if(disposed)return;
      if(inflight)return inflight;
      if(!force&&cache&&cache.date===kolkataDate())return;
      cache=null;stopCarousel();featured.replaceChildren();questions.replaceChildren();
      status.textContent='இன்றைய தகவல்களை ஏற்றுகிறோம்…';retry.hidden=true;
      controller=new env.AbortController();
      const timer=env.setTimeout(()=>controller.abort(),12000);
      inflight=(async()=>{
        try{
          const response=await env.fetch('/api/home',{credentials:'same-origin',headers:env.authorizedHeaders?env.authorizedHeaders():{},signal:controller.signal});
          if(!response.ok)throw new Error('home unavailable');
          const data=await response.json();
          if(disposed)return;
          if(!/^\d{4}-\d{2}-\d{2}$/.test(data.date)||data.date!==kolkataDate())throw new Error('home date mismatch');
          render(data);
        }catch(_){if(!disposed){status.textContent='தகவலைப் பெற முடியவில்லை. மீண்டும் முயலுங்கள்.';retry.hidden=false;}}
        finally{env.clearTimeout(timer);inflight=null;controller=null;}
      })();return inflight;
    }
    retry.addEventListener('click',()=>void load(true));
    document.querySelector('#back-home').addEventListener('click',()=>{env.location.hash='home';navigate();});
    document.querySelector('#open-chat').addEventListener('click',()=>{env.location.hash='chat';navigate();});
    env.addEventListener('hashchange',navigate);
    const refresh=()=>{if(!document.hidden)void load();};
    document.addEventListener('visibilitychange',refresh);env.addEventListener('focus',refresh);
    const dailyTimer=env.setInterval(refresh,30000);
    const dispose=()=>{disposed=true;stopCarousel();if(controller)controller.abort();env.clearInterval(dailyTimer);
      env.removeEventListener('hashchange',navigate);env.removeEventListener('focus',refresh);document.removeEventListener('visibilitychange',refresh);};
    env.addEventListener('pagehide',dispose,{once:true});
    env.addEventListener('pageshow',event=>{if(event.persisted)env.location.reload();});
    navigate();void load();return {load,dispose};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={kolkataDate,carousel};
  else mount(root);
})(typeof window!=='undefined'?window:globalThis);
