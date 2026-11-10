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
  if (response) {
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
  messages.append(article);
  messages.scrollTop = messages.scrollHeight;
}

async function submit(message) {
  if (busy || !message.trim()) return;
  busy = true;
  send.disabled = true;
  addMessage(message, 'user');
  input.value = '';
  status.textContent = 'Looking up… / தேடுகிறது…';
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 75000);
  try {
    const response = await fetch('/api/chat', {
      method: 'POST', headers: authorizedHeaders({'Content-Type': 'application/json; charset=utf-8'}),
      credentials: 'same-origin',
      body: JSON.stringify({message, language: document.querySelector('#language').value}),
      signal: controller.signal
    });
    const data = await response.json();
    if (!data.answer) throw new Error(response.status === 401 ? 'Sign in to continue.' : response.status === 429 ? 'Request limit reached. Please wait and retry.' : 'Could not complete the request. Please retry.');
    addMessage(data.answer, 'assistant', data);
    status.textContent = '';
  } catch (error) {
    status.textContent = error.name === 'AbortError' ? 'The request timed out. Please retry. / மீண்டும் முயற்சிக்கவும்.' : error.message;
    input.value = message;
  } finally {
    clearTimeout(timer);
    busy = false;
    send.disabled = false;
    input.focus();
  }
}
form.addEventListener('submit', event => { event.preventDefault(); submit(input.value); });
document.querySelectorAll('[data-query]').forEach(button => button.addEventListener('click', () => submit(button.dataset.query)));
