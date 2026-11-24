const form = document.querySelector('#chat-form');
const input = document.querySelector('#message');
const messages = document.querySelector('#messages');
const send = document.querySelector('#send');
const status = document.querySelector('#request-status');
let busy = false;
let accessToken = null;

function authorizedHeaders(extra = {}) {
  return accessToken ? {...extra, Authorization: `Bearer ${accessToken}`} : extra;
}

function assistantIcon() {
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 32 32');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','2');svg.setAttribute('aria-hidden','true');
  for(const [name,attrs] of [['rect',{x:5,y:9,width:22,height:18,rx:7}],['path',{d:'M12 21q4 3 8 0M11 15v2m10-2v2M12 9V4m8 5V4M1 16h4m22 0h4'}]]){
    const node=document.createElementNS('http://www.w3.org/2000/svg',name);for(const [key,value] of Object.entries(attrs))node.setAttribute(key,value);svg.append(node);
  }return svg;
}
document.querySelector('.chat-bot-mark')?.replaceChildren(assistantIcon());
document.querySelector('.chat-options')?.addEventListener('click',event=>{
  const screen=document.querySelector('#chat-screen');const expanded=screen.classList.toggle('show-options');
  event.currentTarget.setAttribute('aria-expanded',String(expanded));
  document.querySelector('#chat-options-panel').open=expanded;
});

async function downloadSource(citation) {
  if (!/^\/api\/documents\/[a-f0-9-]{36}\/content$/.test(citation.url)) return;
  const response = await fetch(citation.url, {headers: authorizedHeaders(), credentials: 'same-origin'});
  if (!response.ok) throw new Error('Source access unavailable. Sign in and retry.');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = 'source-document';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function addMessage(text, role, response) {
  const article = document.createElement('article');
  article.className = role;
  if (response) article.lang = response.response_language === 'ta' ? 'ta' : 'en';
  const body = document.createElement('div');
  body.textContent = text;
  article.append(body);
  const sentAt=document.createElement('time');sentAt.className='message-time';sentAt.dateTime=new Date().toISOString();
  sentAt.textContent=new Intl.DateTimeFormat('en-IN',{hour:'numeric',minute:'2-digit'}).format(new Date());
  if (response) {
    article.dataset.intent=response.intent || 'unknown';
    const heading=document.createElement('h2');heading.className='answer-heading';
    const labels={nalla_neram:'இன்றைய நல்ல நேரம்',thithi:'திதி விவரங்கள்',nakshatra:'நட்சத்திர விவரங்கள்',festival:'பண்டிகை விவரங்கள்'};
    heading.textContent=labels[response.intent]||'நாள்காட்டிப் பதில்';article.prepend(heading);
    const avatar=document.createElement('span');avatar.className='assistant-avatar';avatar.append(assistantIcon());article.prepend(avatar);
    const headingIcon=document.createElement('span');headingIcon.className='answer-heading-icon';headingIcon.textContent='▦';headingIcon.setAttribute('aria-hidden','true');heading.prepend(headingIcon);
    if(response.intent==='nalla_neram'&&response.status==='ok'){
      const facts=document.createElement('dl');facts.className='answer-facts';
      const date=response.data?.day?.date;
      if(date){const selected=document.createElement('div');selected.className='answer-selected-date';selected.textContent='🗓 '+new Intl.DateTimeFormat('ta-IN',{day:'numeric',month:'long',year:'numeric',weekday:'long',timeZone:'Asia/Kolkata'}).format(new Date(date+'T12:00:00+05:30'));facts.append(selected);}
      for(const row of response.data?.records||[]){
        if(!row.timing_value)continue;
        const cell=document.createElement('div');cell.className='answer-fact';
        const label=document.createElement('dt');label.textContent=`${row.period==='MORNING'?'☀️':'🌙'} ${row.kind==='GOWRI_NALLA'?'கௌரி ':''}${row.period==='MORNING'?'காலை':'மாலை'} நல்ல நேரம்`;
        const value=document.createElement('dd');value.textContent=row.timing_value;cell.append(label,value);facts.append(cell);
      }
      body.replaceWith(facts);body.className='answer-original';
      const lotus=document.createElement('span');lotus.className='lotus-accent';lotus.textContent='🪷';lotus.setAttribute('aria-hidden','true');article.append(lotus);
    }
    const meta = document.createElement('div');
    meta.className = 'meta';
    meta.textContent = `${response.detected_language} → ${response.response_language} · ${response.status}`;
    article.append(meta);
    if (response.citations?.length) {
      const sources = document.createElement('ol');
      sources.className = 'citations';
      for (const citation of response.citations) {
        const item = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = `${citation.title} · ${citation.page ? `page ${citation.page}` : citation.section || 'source'} · v${citation.version}`;
        button.addEventListener('click', () => downloadSource(citation).catch(error => { status.textContent = error.message; }));
        item.append(button);
        sources.append(item);
      }
      article.append(sources);
    }
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = 'Source records / மூலப் பதிவுகள்';
    const content = document.createElement('pre');
    content.textContent = JSON.stringify({data: response.data, diagnostics: response.diagnostics}, null, 2);
    details.append(summary, content);
    article.append(details);
  }
  article.append(sentAt);
  messages.append(article);
  messages.scrollTop = messages.scrollHeight;
}

async function submit(message) {
  if (busy || !message.trim()) return;
  busy = true;
  const retry=document.querySelector('#chat-retry');if(retry)retry.hidden=true;
  send.disabled = true;
  document.querySelectorAll('.suggestion').forEach(button => { button.disabled = true; });
  addMessage(message, 'user');
  input.value = '';
  status.textContent = 'நாள்காட்டியில் தேடுகிறோம்…';
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 150000);
  try {
    const response = await fetch('/api/chat', {
      method: 'POST', headers: authorizedHeaders({'Content-Type': 'application/json; charset=utf-8'}),
      credentials: 'same-origin',
      body: JSON.stringify({message, language: document.querySelector('#language').value}),
      signal: controller.signal
    });
    const data = await response.json();
    if (!response.ok || !data.answer) {
      const error = new Error(response.status === 401 ? 'தொடர உள்நுழையுங்கள்.' : response.status === 429 ? 'சிறிது நேரம் கழித்து மீண்டும் முயலுங்கள்.' : 'பதிலைப் பெற முடியவில்லை. மீண்டும் முயலுங்கள்.');
      error.userFacing = true; throw error;
    }
    addMessage(data.answer, 'assistant', data);
    document.dispatchEvent(new CustomEvent('om:answer',{detail:data}));
    status.textContent = '';
  } catch (error) {
    status.textContent = error.name === 'AbortError' ? 'பதில் தாமதமாகிறது. மீண்டும் முயலுங்கள்.' : error.userFacing ? error.message : 'இணைப்பில் சிக்கல். மீண்டும் முயலுங்கள்.';
    input.value = message;
    if(retry)retry.hidden=false;
  } finally {
    clearTimeout(timer);
    busy = false;
    send.disabled = false;
    document.querySelectorAll('.suggestion').forEach(button => { button.disabled = false; });
    // Suggestions work without forcing a phone keyboard open.
  }
}
form.addEventListener('submit', event => { event.preventDefault(); submit(input.value); });
document.querySelectorAll('[data-query]').forEach(button => button.addEventListener('click', () => submit(button.dataset.query)));
