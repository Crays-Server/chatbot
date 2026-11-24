const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {kolkataDate}=require('../calendar_chat/static/home.js');

test('home date rolls over at Kolkata midnight, not UTC midnight',()=>{
  assert.equal(kolkataDate(new Date('2026-11-19T18:29:59Z')),'2026-11-19');
  assert.equal(kolkataDate(new Date('2026-11-19T18:30:00Z')),'2026-11-20');
});

test('active home uses existing text chat and no speech assets',()=>{
  const page=fs.readFileSync('calendar_chat/static/index.html','utf8');
  assert.match(page,/\/static\/chat\.js/);
  assert.match(page,/\/static\/account\.js/);
  assert.match(page,/id="chat-form"/);
  assert.doesNotMatch(page,/voice\.js|microphone|speechSynthesis|SpeechRecognition|<audio/);
  const script=fs.readFileSync('calendar_chat/static/home.js','utf8');
  assert.doesNotMatch(script,/speechSynthesis|SpeechRecognition|\.speak\(/);
});
