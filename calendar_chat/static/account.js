/* OAuth authorization-code + PKCE for a configured public client. Tokens stay in memory. */
let authConfig;
let currentIdentity = {authenticated: false, roles: []};
const accountStatus = document.querySelector('#identity-status');
const documentStatus = document.querySelector('#document-status');
const documentList = document.querySelector('#document-list');
const uploadForm = document.querySelector('#document-form');
let documentPoll;
const base64url = bytes => btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '');

async function requestJSON(url, options = {}) {
  const response = await fetch(url, {...options, headers: authorizedHeaders(options.headers), credentials: 'same-origin'});
  if (!response.ok) throw new Error(response.status === 401 ? 'Sign in to access private sources.' : response.status === 403 ? 'You do not have permission for this action.' : 'Source service unavailable. Please retry.');
  return response.status === 204 ? null : response.json();
}

async function refreshIdentity() {
  currentIdentity = await requestJSON('/api/me');
  accountStatus.textContent = currentIdentity.authenticated ? `Signed in · ${currentIdentity.tenant}` : 'Public calendar access';
  document.querySelector('#login').hidden = currentIdentity.authenticated || !authConfig.enabled;
  document.querySelector('#logout').hidden = !accessToken;
  uploadForm.hidden = !currentIdentity.roles.some(role => ['Admin', 'Content Manager', 'Editor'].includes(role));
}

document.querySelector('#login').addEventListener('click', async () => {
  try {
    const verifier = base64url(crypto.getRandomValues(new Uint8Array(48)));
    const state = base64url(crypto.getRandomValues(new Uint8Array(32)));
    const challenge = base64url(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))));
    const redirect = authConfig.redirect_uri || `${location.origin}/`;
    if (new URL(redirect).origin !== location.origin) throw new Error('Sign-in redirect must use this site.');
    sessionStorage.setItem('omtc-oauth', JSON.stringify({verifier, state, redirect, time: Date.now()}));
    const url = new URL(authConfig.authorization_url);
    for (const [key, value] of Object.entries({response_type: 'code', client_id: authConfig.client_id, redirect_uri: redirect,
      scope: authConfig.scopes, state, code_challenge: challenge, code_challenge_method: 'S256'})) url.searchParams.set(key, value);
    location.assign(url);
  } catch (error) { accountStatus.textContent = error.message; }
});

document.querySelector('#logout').addEventListener('click', async () => {
  accessToken = null;
  messages.replaceChildren();
  documentList.replaceChildren();
  sessionStorage.removeItem('omtc-oauth');
  await fetch('/api/auth/logout', {method: 'POST', credentials: 'same-origin'});
  await refreshIdentity();
});

async function loadDocuments() {
  clearTimeout(documentPoll);
  documentList.replaceChildren();
  try {
    const documents = await requestJSON('/api/documents');
    documentStatus.textContent = documents.length ? '' : 'No accessible sources yet.';
    for (const doc of documents) {
      const item = document.createElement('li');
      const title = document.createElement('span');
      title.textContent = `${doc.title} · v${doc.version} · ${doc.status}`;
      item.append(title);
      if (doc.owner_id === currentIdentity.subject || currentIdentity.roles.includes('Admin')) {
        for (const [label, method, suffix] of [['Reindex', 'POST', '/reindex'], ['Delete', 'DELETE', '']]) {
          const button = document.createElement('button');
          button.type = 'button';
          button.textContent = label;
          button.addEventListener('click', async () => {
            if (label === 'Delete' && !confirm(`Delete source "${doc.title}"?`)) return;
            try { await requestJSON(`/api/documents/${doc.id}${suffix}`, {method}); await loadDocuments(); }
            catch (error) { documentStatus.textContent = error.message; }
          });
          item.append(button);
        }
      }
      documentList.append(item);
    }
    if (documents.some(doc => ['PENDING', 'PROCESSING'].includes(doc.status)) && document.querySelector('#knowledge-panel').open) {
      documentPoll = setTimeout(loadDocuments, 2000);
    }
  } catch (error) { documentStatus.textContent = error.message; }
}

document.querySelector('#knowledge-panel').addEventListener('toggle', event => {
  if (event.target.open) loadDocuments();
});

uploadForm.addEventListener('submit', async event => {
  event.preventDefault();
  const file = document.querySelector('#document-file').files[0];
  if (!file || file.size > 10 * 1024 * 1024) { documentStatus.textContent = 'Choose a source up to 10 MiB.'; return; }
  const extension = file.name.split('.').pop().toLowerCase();
  const mime = {pdf: 'application/pdf', txt: 'text/plain', html: 'text/html'}[extension];
  if (!mime) { documentStatus.textContent = 'Choose a PDF, UTF-8 text or HTML article.'; return; }
  const query = new URLSearchParams({title: document.querySelector('#document-title').value, source: document.querySelector('#document-source').value});
  if (document.querySelector('#document-share').checked) query.append('allowed_roles', 'User');
  const button = uploadForm.querySelector('button');
  button.disabled = true;
  documentStatus.textContent = 'Uploading source…';
  try {
    await requestJSON(`/api/documents?${query}`, {method: 'POST', headers: {'Content-Type': mime}, body: file});
    uploadForm.reset();
    await loadDocuments();
  } catch (error) { documentStatus.textContent = error.message; }
  finally { button.disabled = false; }
});

async function initializeAccount() {
  authConfig = await requestJSON('/api/auth/config');
  document.querySelector('#login').hidden = !authConfig.enabled;
  const params = new URLSearchParams(location.search);
  if (params.has('code') || params.has('error')) {
    const saved = sessionStorage.getItem('omtc-oauth');
    sessionStorage.removeItem('omtc-oauth');
    history.replaceState({}, '', location.pathname);
    const flow = saved ? JSON.parse(saved) : null;
    if (!flow || typeof flow.verifier !== 'string' || !Number.isFinite(flow.time) || Date.now() - flow.time < 0 || Date.now() - flow.time > 300000 || params.get('state') !== flow.state || params.has('error')) throw new Error('Sign-in could not be verified. Please retry.');
    const response = await fetch(authConfig.token_url, {method: 'POST', headers: {'Content-Type': 'application/x-www-form-urlencoded'},
      body: new URLSearchParams({grant_type: 'authorization_code', code: params.get('code'), client_id: authConfig.client_id,
        redirect_uri: flow.redirect, code_verifier: flow.verifier})});
    if (!response.ok) throw new Error('Sign-in failed. Please retry.');
    const token = await response.json();
    if (token.token_type?.toLowerCase() !== 'bearer' || typeof token.access_token !== 'string') throw new Error('Invalid sign-in response.');
    accessToken = token.access_token;
    if (Number.isFinite(token.expires_in)) setTimeout(() => {
      accessToken = null;
      messages.replaceChildren();
      documentList.replaceChildren();
      uploadForm.hidden = true;
      document.querySelector('#login').hidden = !authConfig.enabled;
      document.querySelector('#logout').hidden = true;
      accountStatus.textContent = 'Session expired. Please sign in.';
    }, Math.max(0, token.expires_in * 1000));
  }
  await refreshIdentity();
}
initializeAccount().catch(error => { accountStatus.textContent = error.message; });
