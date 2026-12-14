'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname,'../browser/practice-runner.js'),'utf8');
const {parseMap, storyLines, missingAnswers, requestsFor, spokenText, planFor, selectReply} =
  require('../browser/practice-runner.js');

const info = {
  id:7,storyQuestion:{quBody:JSON.stringify(['Guide: The bus is here.', 'Visitor：Thank you!'])},
  wordsQuestions:[{id:1,quBody:'station'}, {id:2,quBody:'We ___ on time.',standardAnswer:'arrived'}],
};
const partial = {storysAnswer:JSON.stringify({'Thank you!':{url:'local'}}),
  wordsAnswer:{1:{url:'local',total:0},2:{url:'local',total:null}}};

test('server progress overrides local visual progress, including a score of zero', () => {
  assert.deepEqual(storyLines(info),['The bus is here.','Thank you!']);
  assert.deepEqual(missingAnswers('story', info, partial),[1]);
  assert.deepEqual(missingAnswers('words', info, partial),[2]);
  assert.deepEqual(requestsFor(info,partial).map(r=>r.text),['The bus is here.','We arrived on time.']);
  assert.deepEqual(requestsFor(info,{storyCnt:1,wordsCnt:1}),[]);
});

test('empty or malformed answers and missing fill-in words are handled explicitly',()=>{
  assert.deepEqual(parseMap(null),{});
  assert.throws(()=>parseMap('[]'));
  assert.throws(()=>spokenText({quBody:'A ___ day.'}));
  assert.equal(spokenText({quBody:'___, then ___!',standardAnswer:'go'}),'go, then go!');
  assert.equal(spokenText({quBody:'Let’s  begin .'}),"Let's begin.");
});

test('dialogue only uses an unused match and never falls back to an unrelated answer',()=>{
  const plan=planFor(7,[{contains:['where do','which place'],text:'The museum.'}]);
  assert.equal(selectReply(plan,'WHERE do we go?',new Set()),'7_d_1');
  assert.equal(selectReply(plan,'Where do we go?',new Set(['7_d_1'])),null);
  assert.equal(selectReply(plan,'How did you get there?',new Set()),null);
  assert.throws(()=>planFor(7,[{contains:[''],text:'no'}]));
});

function panelHarness(demo=false) {
  const elements = new Map();
  const ui = id => {
    if (!elements.has(id)) elements.set(id,{click(){return this.onclick();}});
    return elements.get(id);
  };
  const calls=[];
  const location = new URL(demo?'http://127.0.0.1/preview.html':
      'https://speak.51learning.com.cn/nextpractice?parentId=7&topic=Commuting');
  const panel = {getElementById:ui,querySelector:ui};
  const document = {
    documentElement:{hasAttribute:()=>demo},
    body:{append(){}},createElement:()=>({attachShadow:()=>panel}),
  };
  const delays=[];
  const window={confirm:()=>true,prompt:()=> 'x'.repeat(32)};
  const sandbox = {
    URL, URLSearchParams, AbortSignal, window, document, location,
    localStorage:{getItem:()=>JSON.stringify({value:'mock-session'})},
    setTimeout:fn=>delays.push(fn),
    fetch:async(target,options)=>{
      calls.push({target,options});
      return {ok:true,status:200,json:async()=>target.hostname==='127.0.0.1'?
        {paused:false}:{code:200,data:[{id:7,practiceName:'Commuting',amsPracticeAnswer:{}}]}};
    },
  };
  vm.runInNewContext(source,sandbox,{timeout:1000});
  return {ui,calls,window,delays};
}

test('preview uses no service, pauses at the next boundary, resumes and collapses', async()=>{
  const {ui,calls,delays}=panelHarness(true);
  ui('check').click();
  assert.match(ui('badge').textContent,/0\/5/);
  const start=ui('start').click();
  ui('pause').click();
  delays.shift()();
  await start;
  assert.match(ui('badge').textContent,/1\/5/);
  ui('hide').click();
  assert.equal(ui('section').hidden,true);
  ui('restore').click();
  assert.equal(ui('section').hidden,false);
  const next=ui('start').click();
  assert.match(ui('badge').textContent,/2\/2/);
  ui('pause').click();
  delays.shift()();
  await next;
  assert.equal(calls.length,0);
});

test('read-only progress makes one first-party request and does not contact localhost',async()=>{
  const {ui,calls}=panelHarness();
  assert.equal(calls.length,0);
  await ui('check').click();
  assert.equal(calls.length,1);
  const {target,options}=calls[0];
  assert.equal(target.hostname,'speak.51learning.com.cn');
  assert.equal(options.method??'GET','GET');
  assert.equal(options.redirect,'error');
  assert.equal(options.headers['X-Practice-Key'],undefined);
  assert.match(ui('badge').textContent,/0\/1/);
});

test('local requests omit website credentials and fail closed without a virtual microphone',async()=>{
  const {window,calls}=panelHarness();
  await window.speakPracticeKit.start();
  const local=calls.filter(c=>c.target.hostname==='127.0.0.1');
  assert.equal(local.length,2);
  for(const {options} of local) {
    assert.equal(options.credentials,'omit');
    assert.equal(options.referrerPolicy,'no-referrer');
    assert.equal(options.headers.Authorization,undefined);
    assert.ok(!JSON.stringify(options).includes('mock-session'));
  }
  assert.equal(window.speakPracticeKit.snapshot().running,false);
  assert.ok(!calls.some(c=>c.options.method==='POST'));
});
