// Real existing FastAPI app + read-only calendar; deterministic QA mode, no live LLM claims.
const {chromium}=require('../.tmp/browser-check/node_modules/playwright');
const {spawn}=require('node:child_process');
const path=require('node:path');
const fs=require('node:fs');
const assert=require('node:assert/strict');
const net=require('node:net');
const root=path.resolve(__dirname,'..'),out=path.join(root,'reports/home-ui');
async function port(){const probe=net.createServer();await new Promise(r=>probe.listen(0,'127.0.0.1',r));const p=probe.address().port;await new Promise(r=>probe.close(r));return p;}
(async()=>{
  fs.mkdirSync(out,{recursive:true});
  const endpoint=await port();
  const log=fs.openSync(path.join(out,'qa-server.log'),'w');
  const server=spawn(path.join(root,'.venv/Scripts/python.exe'),['-m','uvicorn','qa_suite.server:app','--host','127.0.0.1','--port',String(endpoint),'--no-access-log'],{
    cwd:root,windowsHide:true,stdio:['ignore',log,log],env:{...process.env,APP_ENV:'test',AUTH_MODE:'public',
      OMTC_QA_DATABASE:path.join(root,'calendar.local.db'),OMTC_QA_DATABASE_URL_ENV:'',
      LLM_BACKEND:'disabled',UNDERSTANDING_ENABLED:'false',HYBRID_AI_ENABLED:'false',
      SESSION_BACKEND:'memory',RATE_LIMIT_BACKEND:'memory',RAG_ENABLED:'false',DOCUMENTS_ENABLED:'false',OM_TAMIL_ONLY:'false'}});
  let browser;
  const results=[];
  try{
    const base=`http://127.0.0.1:${endpoint}`;
    for(let n=0;n<80;n++){
      try{if((await fetch(base+'/healthz')).ok)break;}catch(_){}
      if(n===79)throw new Error('QA app did not start');await new Promise(r=>setTimeout(r,250));
    }
    const installed=[path.join(process.env.ProgramFiles||'','Google/Chrome/Application/chrome.exe'),
      path.join(process.env['ProgramFiles(x86)']||'','Microsoft/Edge/Application/msedge.exe')].find(p=>fs.existsSync(p));
    browser=await chromium.launch({headless:true,...(installed?{executablePath:installed}:{})});
    for(const viewport of [{width:390,height:844},{width:320,height:568},{width:1366,height:900}]){
      const context=await browser.newContext({viewport,extraHTTPHeaders:{'X-OMTC-QA-Date':'2026-11-19'}});
      const page=await context.newPage();
      await page.clock.install({time:new Date('2026-11-19T06:30:00Z')});
      const errors=[],questions=[];let homeRequests=0;
      page.on('pageerror',e=>errors.push(e.message));
      page.on('request',r=>{if(r.url().endsWith('/api/home'))homeRequests++;if(r.url().endsWith('/api/chat'))questions.push(r.postDataJSON());});
      await page.goto(base);
      await page.waitForFunction(()=>document.querySelectorAll('#question-grid button').length===10);
      assert.equal(await page.locator('#featured-cards button').count(),6);
      await page.waitForFunction(()=>document.querySelectorAll('#glass-suggestions button').length===4);
      assert.equal(await page.locator('#floating-assistant').count(),1);
      assert.equal(await page.locator('script[src*="voice"]').count(),0);
      assert.equal(await page.locator('#microphone').count(),0);
      assert.equal(homeRequests,1);
      await page.locator('#open-chat').click();
      await page.waitForFunction(()=>document.querySelectorAll('#followup-suggestions button').length===10);
      assert.equal(await page.locator('#messages article').count(),0);
      await page.screenshot({path:path.join(out,`chat-empty-${viewport.width}.png`),fullPage:true});
      await page.locator('#back-home').click();
      await page.screenshot({path:path.join(out,`home-${viewport.width}.png`),fullPage:true});
      const dockBounds=await page.locator('#assistant-dock').boundingBox();
      const tileBounds=await page.locator('#question-grid').boundingBox();
      assert.ok(dockBounds.y>=tileBounds.y+tileBounds.height,'dock must not cover category tiles');
      const overflow=await page.evaluate(()=>({page:document.documentElement.scrollWidth,viewport:innerWidth,
        nodes:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).map(e=>({tag:e.tagName,id:e.id,cls:e.className})).slice(0,12)}));
      assert.ok(overflow.page<=overflow.viewport,JSON.stringify(overflow));
      if(viewport.width===390){
        await page.evaluate(()=>document.activeElement?.blur());
        await page.mouse.move(0,0);
        const rail=page.locator('#featured-cards');
        await page.clock.runFor(6500); // Navigation focus-out has a documented six-second idle pause.
        await rail.evaluate(element=>{element.scrollLeft=0;});
        await page.clock.runFor(2200);
        const moved=await rail.evaluate(e=>e.scrollLeft);assert.ok(moved>5,'carousel must move slowly');assert.ok(moved<50);
        await rail.dispatchEvent('pointerdown',{pointerType:'touch',clientX:100,clientY:10});
        await page.clock.runFor(7000);assert.equal(await rail.evaluate(e=>e.scrollLeft),moved);
        await rail.evaluate(e=>{e.scrollLeft=70;});
        await rail.dispatchEvent('pointermove',{pointerType:'touch',clientX:20,clientY:10});
        await rail.dispatchEvent('pointerup',{pointerType:'touch'});
        await rail.locator('button').first().dispatchEvent('click',{detail:1});
        assert.equal(questions.length,0,'swiping must not submit');
        await page.clock.runFor(7100);assert.ok(await rail.evaluate(e=>e.scrollLeft)>70,'resume after idle');
        for(let index=0;index<10;index++){
          const response=page.waitForResponse(r=>r.url().endsWith('/api/chat'));
          await page.locator('#question-grid button').nth(index).click();
          const answer=await(await response).json();
          await page.waitForFunction(()=>!document.querySelector('#send').disabled);
          assert.equal(await page.locator('#chat-screen').isVisible(),true);
          assert.ok(await page.locator('#followup-suggestions button').count()>0);
          assert.equal(answer.original_query,questions.at(-1).message);
          assert.equal(questions.at(-1).language,'ta');
          assert.match(questions.at(-1).message,/2026-11-19/);
          assert.ok(['ok','no_results','clarification'].includes(answer.status));
          assert.equal(await page.locator('#messages article.user').count(),index+1);
          if(index===1){assert.equal(answer.intent,'nalla_neram');assert.equal(answer.data.day.date,'2026-11-19');}
          if(index===2)assert.ok(answer.data.records.every(r=>r.kind==='GOWRI_NALLA'));
          if(index===0)await page.screenshot({path:path.join(out,'chat-390.png'),fullPage:true});
          await page.locator('#back-home').click();
        }
        assert.equal(questions.length,10);
        assert.equal(homeRequests,1,'back navigation must reuse date-specific home data');
        // Midnight refresh: same existing QA API, new clock/header.
        await context.setExtraHTTPHeaders({'X-OMTC-QA-Date':'2026-11-20'});
        await page.clock.fastForward(86400000);
        await page.waitForResponse(r=>r.url().endsWith('/api/home'));
        await page.waitForFunction(()=>document.querySelector('#today-date').textContent.includes('20'));
        assert.equal(homeRequests,2);
        await page.locator('#question-grid button').nth(1).click();
        await page.waitForFunction(()=>!document.querySelector('#send').disabled);
        assert.match(questions.at(-1).message,/2026-11-20/);
      }
      assert.deepEqual(errors,[]);
      results.push({viewport,passed:true,scope:'existing FastAPI + source database; deterministic QA, not live Agaram'});
      await context.close();
    }
    const context=await browser.newContext({viewport:{width:390,height:844},reducedMotion:'reduce',extraHTTPHeaders:{'X-OMTC-QA-Date':'2026-11-19'}});
    const page=await context.newPage();await page.clock.install({time:new Date('2026-11-19T06:30:00Z')});
    let attempts=0;
    await page.route('**/api/home',route=>++attempts===1?route.fulfill({status:503,json:{status:'unavailable'}}):route.continue());
    await page.goto(base);await page.waitForSelector('#home-retry:visible');
    assert.equal(await page.locator('#question-grid button').count(),0);
    await page.locator('#home-retry').click();await page.waitForFunction(()=>document.querySelectorAll('#question-grid button').length===10);
    await page.clock.runFor(3000);assert.equal(await page.locator('#featured-cards').evaluate(e=>e.scrollLeft),0);
    await page.route('**/api/chat',route=>route.fulfill({status:503,json:{detail:'PRIVATE_INTERNAL_ERROR'}}));
    await page.locator('#question-grid button').first().click();await page.waitForFunction(()=>!document.querySelector('#send').disabled);
    assert.ok(await page.locator('#request-status').innerText());assert.doesNotMatch(await page.locator('body').innerText(),/PRIVATE_INTERNAL_ERROR/);
    assert.ok(await page.locator('#message').inputValue(),'failed query remains available for retry');
    results.push({scenario:'home retry, reduced motion and chat error sanitization',passed:true});
    await context.close();
    fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(results,null,2));console.log(JSON.stringify(results));
  }finally{if(browser)await browser.close();server.kill();fs.closeSync(log);}
})().catch(e=>{console.error(e);process.exitCode=1;});
