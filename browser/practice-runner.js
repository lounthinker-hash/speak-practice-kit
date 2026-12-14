(() => {
  'use strict';

  const origin = 'https://speak.51learning.com.cn';
  const service = 'http://127.0.0.1:8782';
  const synthesis = service;
  const playback = service + '/playback';
  const answerPath = '/ams/practice/updatePracticeAnswer';

  function parseMap(raw) {
    if (!raw) return {};
    const value = typeof raw === 'string' ? JSON.parse(raw) : raw;
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw Error('平台答案格式异常');
    return value;
  }

  function storyLines(info) {
    const rows = JSON.parse(info.storyQuestion.quBody);
    return rows.map(row => String(row).replace(/^[^:：]{1,20}[:：]\s*/, '').trim());
  }

  function missingAnswers(part, info, answer) {
    if (part === 'story') {
      const scores = parseMap(answer.storysAnswer);
      return storyLines(info).flatMap((line, index) => scores[line] ? [] : [index + 1]);
    }
    const scores = parseMap(answer.wordsAnswer);
    return info.wordsQuestions.filter(q => !scores[q.id]?.url || !Number.isFinite(scores[q.id].total)).map(q => q.id);
  }

  function normalizeQuestion(text) {
    return String(text ?? '').replace(/_+/g, ' ').replace(/[’‘]/g, "'").replace(/\s+/g, ' ').replace(/\s+([,.;!?])/g, '$1').trim();
  }

  function spokenText(question) {
    const raw = String(question.quBody ?? '').trim();
    if (!raw) throw Error('词句内容为空');
    if (!raw.includes('_')) return normalizeQuestion(raw);
    const answer = String(question.standardAnswer ?? '').trim();
    if (!answer || answer.includes('_')) throw Error('缺少填空内容，请检查题目');
    return normalizeQuestion(raw.replace(/_+/g, () => ' ' + answer + ' '));
  }

  function requestsFor(info, answer) {
    const result = [];
    if (!(answer.storyCnt >= 1)) {
      const lines = storyLines(info);
      for (const n of missingAnswers('story', info, answer)) {
        result.push({key: info.id + '_s_' + String(n).padStart(2, '0'), text: lines[n - 1], priority: 20});
      }
    }
    if (!(answer.wordsCnt >= 1)) {
      const todo = new Set(missingAnswers('words', info, answer));
      for (const q of info.wordsQuestions) {
        if (todo.has(q.id)) result.push({key: info.id + '_w_' + q.id, text: spokenText(q), priority: 10});
      }
    }
    return result;
  }

  function selectReply(plan, latest, used) {
    const prompt = normalizeQuestion(latest).toLowerCase();
    if (!prompt) return null;
    return plan.find(({key, contains}) =>
        !used.has(key) && contains.some(phrase => prompt.includes(phrase.toLowerCase())))?.key || null;
  }

  function planFor(id, entries) {
    if (!Array.isArray(entries) || entries.length > 40) throw Error('对话计划格式不正确');
    return entries.map((entry,i) => {
      const {contains, text} = entry;
      if (!Array.isArray(contains) || !contains.length ||
          !contains.every(s => typeof s === 'string' && s.trim().length >= 3) ||
          typeof text !== 'string' || !text.trim() || text.length > 470) throw Error('请提供匹配短语和英文回答');
      return {key: id + '_d_' + (i + 1), contains: contains.map(normalizeQuestion), text:text.trim()};
    });
  }

  if (typeof module === 'object' && module.exports && typeof window === 'undefined') {
    module.exports = {parseMap, storyLines, missingAnswers, normalizeQuestion, selectReply, planFor, spokenText, requestsFor};
    return;
  }
  const demo = ['file:', 'http:', 'chrome-extension:'].includes(location.protocol) &&
      (location.protocol === 'chrome-extension:' || !location.hostname || location.hostname === '127.0.0.1' || location.hostname === 'localhost') &&
      document.documentElement.hasAttribute('data-speak-demo');
  const params = new URL(location.href).searchParams;
  const parentId = params.get('parentId');
  const home = location.pathname === '/home';
  if (!demo && (location.origin !== origin ||
      !(home || (location.pathname === '/nextpractice' && /^\d+$/.test(parentId || ''))))) {
    window.alert('请先打开口语练习列表或 AI 学伴首页。');
    return;
  }
  const heading = demo ? '城市出行' : home ? 'AI 学伴' : params.get('topic') || '英语';
  const plans = Object.create(null);
  if (window.speakPracticeKit) {
    window.speakPracticeKit.show();
    return;
  }
  const entryURL = location.href;
  let pair = '';
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const visible = e => !!(e?.isConnected && e.getBoundingClientRect().width && e.getBoundingClientRect().height);
  const find = (selector, text) => Array.from(document.querySelectorAll(selector)).find(e => visible(e) && !e.disabled && e.textContent.trim() === text);
  const state = { running: false, stop: false, title: '', id: null, part: '', successes: [], issues: [] };
  let resourceObserver, writeCount = 0, previousGum, pendingDialogue = null;

  class Halt extends Error {}

  const container = document.createElement('aside');
  document.body.append(container);
  const panel = container.attachShadow({ mode: 'closed' });
  panel.innerHTML = `<style>
    :host{position:fixed;right:16px;bottom:16px;z-index:2147483646;color:#182238;font:14px/1.5 system-ui,"Microsoft YaHei",sans-serif}
    [hidden]{display:none!important} section{max-height:calc(100vh - 40px);overflow:auto;width:min(380px,calc(100vw - 32px));box-sizing:border-box;padding:16px;background:#fff;border:1px solid #d6deeb;border-radius:13px;box-shadow:0 8px 32px #1c294926}
    h2{font-size:16px;margin:0 0 8px} p{margin:8px 0;white-space:pre-wrap;overflow-wrap:anywhere} .buttons{display:flex;gap:6px;flex-wrap:wrap}
    button{font:inherit;padding:5px 10px;border:1px solid #c0cce0;border-radius:6px;background:#f4f7ff;color:#162947;cursor:pointer}
    button:disabled{opacity:.48;cursor:default} #start:not(:disabled){background:#244aa2;color:white} label{display:block;margin:8px 0}
    textarea{box-sizing:border-box;width:100%;font:inherit;margin:6px 0;padding:5px} #question{font-size:13px} #badge{color:#415776}</style>
    <section><h2 id="heading"></h2><div id="badge" role="status">已暂停</div>
    <label><input id="ai" type="checkbox" checked> 按提问匹配已准备的 AI 对话录音</label>
    <div class="buttons"><button id="check">只查进度</button><button id="start">开始或继续</button><button id="pause" disabled>暂停</button><button id="hide">收起</button></div>
    <p id="detail"></p><div id="review" hidden><p id="question"></p><textarea id="draft" rows="3" placeholder="填写这一轮贴合提问的英文回答"></textarea><button id="reply">生成并录入这一轮</button></div></section><button id="restore" hidden>展开练习</button>`;
  const ui = id => panel.getElementById(id);
  ui('heading').textContent = heading + '口语练习';
  const report = (message, detail = '') => {
    state.message = message;
    state.detail = detail;
    ui('badge').textContent = message;
    ui('detail').textContent = detail;
  };
  const boundary = () => { if (location.href !== entryURL) throw new Halt('已切换页面，请刷新后重新加载面板'); if (state.stop) throw new Halt('已暂停'); };
  const lockButtons = running => {
    for (const id of ['start','check','ai','reply']) ui(id).disabled = running;
    ui('pause').disabled = !running;
  };
  const collapse = on => {
    panel.querySelector('section').hidden = on;
    ui('restore').hidden = !on;
  };
  ui('hide').onclick = () => collapse(true);
  ui('restore').onclick = () => collapse(false);
  ui('pause').onclick = () => { state.stop = true; report('正在暂停。当前录音收尾后停止。'); };

  if (demo) {
    // A tiny in-memory fixture. This branch never uses fetch, storage or media devices.
    const steps = ['情景故事 · 1/2', '情景故事 · 2/2', '词句积累 · 1/2', '词句积累 · 2/2', 'AI 对话 · 1/1'];
    let cursor = 0;
    ui('check').onclick = () => report('本地演示 · 已完成 ' + cursor + '/' + steps.length);
    ui('start').onclick = async () => {
      if (state.running) return;
      if (cursor === steps.length) cursor = 0;
      state.stop = false;
      state.running = true;
      lockButtons(true);
      while (cursor < steps.length && !state.stop) {
        report('本地演示 · ' + steps[cursor]);
        await sleep(1300);
        cursor++;
      }
      lockButtons(false);
      state.running = false;
      report((state.stop ? '已暂停' : '演示完成') + ' · ' + cursor + '/' + steps.length);
    };
    window.speakPracticeKit = {show: () => collapse(false)};
    return;
  }

  async function request(url, init = {}) {
    const target = new URL(url, location.href);
    const local = target.origin === service;
    if (!local && (target.origin !== origin || !target.pathname.startsWith('/speakApi/') ||
        (init.method || 'GET') !== 'GET')) throw new Halt('请求范围不正确');
    if (local && !pair) throw new Halt('本地服务还未配对');
    const headers = local ? {'X-Practice-Key':pair, ...(init.method === 'POST' ? {'Content-Type':'application/json'} : {})} : init.headers;
    const response = await fetch(target, {
      ...init, headers, credentials:local ? 'omit':'same-origin', redirect:'error',
      cache:'no-store', referrerPolicy:'no-referrer', signal:AbortSignal.timeout(12000)
    });
    if (local && response.status === 403) { pair = ''; throw new Halt('配对已失效，请重新连接'); }
    if (!local && [401,403].includes(response.status)) throw new Halt('请在网站重新登录后再继续');
    const payload = await response.json();
    if (!response.ok || payload.error) throw Error(payload.error || 'HTTP ' + response.status);
    return payload;
  }

  const send = (endpoint, body) => request(service + endpoint, {method:'POST', body:JSON.stringify(body)});

  async function connect() {
    if (!pair) pair = window.prompt('输入本机 speak-kit serve 显示的本次配对码。请勿填写网站密码。')?.trim() || '';
    if (!/^[A-Za-z0-9_-]{32}$/.test(pair)) {pair=''; throw new Halt('已取消配对');}
    const status = await request(service + '/status');
    if (status.paused) await send('/resume',{});
  }

  async function prepare(info, answer) {
    const jobs = requestsFor(info, answer);
    for (let start = 0; start < jobs.length; start += 100) {
      boundary();
      await send('/enqueue', jobs.slice(start,start+100));
    }
  }

  async function site(path) {
    let stored;
    try { stored = JSON.parse(localStorage.getItem('SOY_token')); } catch {}
    const token = stored?.value ?? stored;
    if (typeof token !== 'string' || !token) throw new Halt('网站会话已结束。登录后重新加载脚本即可续做。');
    const result = await request('/speakApi' + path, { headers: { Authorization: 'Bearer ' + token } });
    if (Number(result.code) !== 200) throw Error(result.message || '平台接口 ' + result.code);
    return result.data;
  }

  const list = () => site('/sms/practice/queryAllPracticeIds?parentId=' + parentId);
  const infoFor = id => site('/sms/practice/getPracticeInfo?practiceId=' + id);
  async function answerFor(id) {
    const answer = (await list()).find(item => item.id === id)?.amsPracticeAnswer;
    if (!answer) throw Error('平台尚未创建本主题练习记录');
    return answer;
  }

  async function waitFor(check, message, ms = 8500, interval = 120) {
    const until = Date.now() + ms;
    do {
      const value = await check();
      if (value) return value;
      await sleep(interval);
    } while (Date.now() < until);
    throw Error(message);
  }

  function watchWrites() {
    try {
      resourceObserver = new PerformanceObserver(entries => {
        for (const entry of entries.getEntries()) if (new URL(entry.name).pathname === '/speakApi' + answerPath) writeCount++;
      });
      resourceObserver.observe({ type: 'resource' });
    } catch { resourceObserver = null; }
  }

  async function verifyAnswer(id, test, fromWrite, timeout = 42000) {
    if (writeCount === fromWrite && resourceObserver) {
      try { await waitFor(() => writeCount !== fromWrite, '等待网页保存', 4200, 150); } catch {}
    }
    const until = Date.now() + timeout;
    let delay = 500;
    let error;
    do {
      try { const answer = await answerFor(id); if (test(answer)) return answer; }
      catch (failure) { if (failure instanceof Halt) throw failure; error = failure; }
      if (state.stop) break;
      await sleep(delay);
      delay = Math.min(delay * 2, 4000);
    } while (Date.now() < until);
    if (state.stop) throw new Halt('已暂停。当前录音可在下次按服务器进度核对。');
    throw Error('服务器未确认保存' + (error ? `（${error.message}）` : ''));
  }

  async function driveMic() {
    const media = navigator.mediaDevices;
    const choices = (await media.enumerateDevices()).filter(d => d.kind === 'audioinput' && !['default','communications'].includes(d.deviceId) && d.label.includes('CABLE Output'));
    const device = choices.length === 1 && choices[0];
    if (!device) throw new Halt('浏览器没有可用的 CABLE Output。请核对本页的麦克风权限和虚拟声卡。');
    previousGum = media.getUserMedia;
    media.getUserMedia = function (constraints) {
      if (!constraints?.audio) return previousGum.call(this, constraints);
      const audio = typeof constraints.audio === 'object' ? constraints.audio : {};
      return previousGum.call(this, { ...constraints, audio: { ...audio, deviceId: { exact: device.deviceId }, echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
    };
  }

  function restoreMic() {
    if (previousGum) navigator.mediaDevices.getUserMedia = previousGum;
    previousGum = null;
  }

  async function readyAudio(key, timeout = 240000) {
    return waitFor(async () => {
      boundary();
      const job = (await request(synthesis + '/status?key=' + encodeURIComponent(key))).jobs[0];
      if (!job) throw Error('音频队列没有 ' + key);
      if (job.state === 'error') throw Error(job.error || '音频生成失败');
      return job.state === 'done' ? job : false;
    }, '音频生成超时：' + key, timeout, 1100);
  }

  async function nextReadyLine(pending) {
    const queries = new URLSearchParams(pending.map(line => ['key', line.key]));
    return waitFor(async () => {
      boundary();
      const { jobs } = await request(synthesis + '/status?' + queries);
      const ready = new Map(jobs.filter(job => job.state === 'done').map(job => [job.key, job]));
      const chosen = pending.find(line => ready.has(line.key));
      if (chosen) return { ...chosen, job: ready.get(chosen.key) };
      if (jobs.length !== pending.length) throw Error('语音队列缺少朗读句子');
      if (jobs.every(job => job.state === 'error')) throw Error('剩余朗读语音生成失败');
      return null;
    }, '朗读语音生成超时', 540000, 1800);
  }

  async function playAudio(key, job) {
    const file = key + '.wav';
    const delay = 0.25;
    const response = await request(playback + '/play', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ file, delay }) });
    if (response.state !== 'playing' || response.file !== file) throw Error('播放服务没有接收指定音频');
    if (Number.isFinite(job.audio_seconds)) await sleep(Math.max(0, (job.audio_seconds + delay) * 1000 - 140));
    await waitFor(async () => {
      const result = await request(playback + '/status');
      if (result.file === file && result.state === 'error') throw Error(result.error || '虚拟声卡播放失败');
      return result.file === file && result.state === 'completed';
    }, '虚拟声卡未报告播放完成', 20000, 300);
  }

  const header = () => document.querySelector('.el-dialog__header')?.textContent?.trim();
  async function open(item) {
    boundary();
    const title = '日常对话练习 - ' + item.practiceName;
    if (header() === title && visible(document.querySelector('.el-dialog__header'))) return;
    const close = document.querySelector('.el-dialog__headerbtn');
    if (visible(close)) {
      if (!header()?.startsWith('日常对话练习 - ')) throw new Halt('请先关闭当前窗口');
      close.click();
      await waitFor(() => !visible(document.querySelector('.el-dialog__headerbtn')), '上个题目窗口未关闭');
    }
    const card = find('.practice-col .practice-title', item.practiceName)?.closest('.practice-col');
    if (!card) throw Error('页面找不到 ' + item.practiceName);
    card.click();
    await waitFor(() => header() === title, '未打开指定练习');
  }

  async function phase(name, expected) {
    boundary();
    if (expected()) return;
    const tab = Array.from(document.querySelectorAll('.el-dialog *')).find(e => !e.children.length && visible(e) && e.textContent.trim() === name);
    if (!tab) throw Error('页面未开放 ' + name);
    tab.click();
    await waitFor(expected, '未进入 ' + name);
  }

  async function submit(part, info) {
    boundary();
    const answer = await answerFor(info.id);
    const field = part === 'story' ? 'storyCnt' : 'wordsCnt';
    if (answer[field] >= 1) return answer;
    boundary();
    const missing = missingAnswers(part, info, answer);
    if (missing.length) throw Error('提交前复核：服务器缺少 ' + missing.join('、'));
    const button = find('.el-dialog .submit-btn', '提交');
    if (!button) throw Error('提交按钮未就绪');
    button.click();
    const confirm = await waitFor(() => find('.el-message-box button','确认'), '未出现提交确认');
    if (state.stop) {
      find('.el-message-box button', '取消')?.click();
      boundary();
    }
    confirm.click();
    return verifyAnswer(info.id, a => a[field] >= 1, -1);
  }

  async function recordStories(info) {
    state.part = '情景故事';
    const answer = await answerFor(info.id);
    if (answer.storyCnt >= 1) return;
    boundary();
    await phase('01 情景故事', () => visible(document.querySelector('.practice-story .bubble-row')));
    const lines = storyLines(info);
    const pending = missingAnswers('story', info, answer).map(number => ({
      number, key: `${info.id}_s_${String(number).padStart(2, '0')}`,
    }));
    while (pending.length) {
      boundary();
      report(state.title, `朗读已保存 ${lines.length - pending.length}/${lines.length} 句`);
      const { number, key, job } = await nextReadyLine(pending);
      const row = document.querySelectorAll('.practice-story .bubble-row')[number - 1];
      const text = lines[number - 1];
      if (row?.querySelector('.bubble-text')?.textContent.trim() !== text) throw Error('朗读文本与题库不一致：第 ' + number + ' 句');
      const mic = row.querySelector('button.circle-btn.mic');
      if (!mic) throw Error('第 ' + number + ' 句的录音按钮不可用');
      const written = writeCount;
      boundary();
      mic.click();
      await waitFor(() => mic.classList.contains('recording'), '虚拟麦克风未启动');
      try { await playAudio(key, job); await sleep(250); }
      finally { if (mic.classList.contains('recording')) mic.click(); }
      await verifyAnswer(info.id, a => !!parseMap(a.storysAnswer)[text], written);
      pending.splice(pending.findIndex(line => line.number === number), 1);
    }
    await submit('story', info);
  }

  const shownQuestion = () => normalizeQuestion(document.querySelector('.question-item .read-word')?.textContent);
  async function recordWords(info) {
    state.part = '词句积累';
    let answer = await answerFor(info.id);
    if (answer.wordsCnt >= 1) return;
    boundary();
    await phase('02 词句积累', () => !!shownQuestion());
    const questions = info.wordsQuestions;
    let index = questions.findIndex(q => normalizeQuestion(q.quBody) === shownQuestion());
    if (index < 0) throw Error('无法定位当前词句题');
    const missing = new Set(missingAnswers('words', info, answer));
    while (index > 0 && questions.slice(0, index).some(q => missing.has(q.id))) {
      const previous = find('.question-item button', '上一题');
      if (!previous) throw Error('无法返回先前未保存的词句');
      const prior = normalizeQuestion(questions[--index].quBody);
      previous.click();
      await waitFor(() => shownQuestion() === prior, '上一题未载入');
    }
    for (; index < questions.length; index++) {
      boundary();
      const question = questions[index];
      await waitFor(() => shownQuestion() === normalizeQuestion(question.quBody), '词句题干不一致');
      report(state.title, `词句 ${index + 1}/${questions.length}`);
      if (missing.has(question.id)) {
        const key = `${info.id}_w_${question.id}`;
        const job = await readyAudio(key);
        const mic = document.querySelector('.question-item .read-mic-btn:not(.play-mode)');
        if (!visible(mic) || mic.disabled) throw Error('网站显示已录音，但服务器缺少该题存档');
        const written = writeCount;
        boundary();
        mic.click();
        await waitFor(() => mic.classList.contains('recording'), '词句语音识别未启动，请刷新页面再继续', 10500);
        try {
          if (question.quType === 7) await sleep(350);
          await playAudio(key, job);
          await sleep(question.quType === 7 ? 850 : 250);
        } finally { if (mic.classList.contains('recording')) mic.click(); }
        await verifyAnswer(info.id, a => {
          const entry = parseMap(a.wordsAnswer)[question.id];
          return !!entry?.url && Number.isFinite(entry.total);
        }, written);
      }
      boundary();
      if (index < questions.length - 1) {
        const next = find('.question-item button', '下一题');
        if (!next) throw Error('词句下一题按钮不可用');
        next.click();
      }
    }
    await submit('words', info);
  }

  const messages = session => site('/cms/chat/listMessages?sessionId=' + encodeURIComponent(session));
  const chatResult = session => site('/cms/chat/listChats?sessionIds=' + encodeURIComponent(session)).then(rows => rows[0]);
  const savedUser = m => m.role === 'user' && !!m.audioUrl;
  const visibleMic = () => document.querySelector('.el-dialog button.record-btn.el-button--primary');

  async function chatTurn(session, key) {
    boundary();
    const job = await readyAudio(key);
    const before = new Set((await messages(session)).map(m => m.id));
    const mic = await waitFor(() => { const b = visibleMic(); return visible(b) && !b.disabled && b; }, '对话录音未就绪', 26000);
    boundary();
    mic.click();
    const stop = await waitFor(() => document.querySelector('.el-dialog button.record-btn.stop-btn'), '对话麦克风未启动');
    try { await playAudio(key, job); await sleep(350); }
    finally { if (visible(stop)) stop.click(); }
    let user;
    let replyLimit = Infinity;
    return waitFor(async () => {
      const fresh = (await messages(session)).filter(m => !before.has(m.id));
      const found = fresh.find(savedUser);
      if (found && !user) { user = found; replyLimit = Date.now() + 13000; }
      const assistant = fresh.find(m => m.role === 'assistant');
      return user && (assistant || state.stop || Date.now() >= replyLimit) ? { user, assistant } : null;
    }, '平台没有保存这轮对话录音', 69000, 1000);
  }

  function sessionState(session) {
    const key = 'speak-kit-turns:' + session;
    try { return { key, data: JSON.parse(sessionStorage.getItem(key)) || { used: [] } }; }
    catch { return { key, data: { used: [] } }; }
  }

  async function enterChat(item, info) {
    const expected = () => visible(visibleMic());
    try { await phase('03 AI对话实战', expected); }
    catch (e) {
      const answer = await answerFor(info.id);
      if (e instanceof Halt || answer.wordsCnt < 1) throw e;
      document.querySelector('.el-dialog__headerbtn')?.click();
      await waitFor(() => !visible(document.querySelector('.el-dialog__headerbtn')), '练习窗口未关闭');
      await open(item);
      await phase('03 AI对话实战', expected);
    }
  }


  async function recordChat(item, info) {
    boundary();
    state.part = 'AI 对话';
    await enterChat(item, info);
    const answer = await answerFor(info.id);
    const session = answer.spokenAnswer;
    if (!session) throw Error('平台没有提供 AI 会话');
    if ((await chatResult(session))?.completed === 1) return;
    let conversation = await messages(session);
    if (!conversation.length) {
      const start = find('.el-dialog button','开始对话');
      if (!start) throw Error('找不到开始对话按钮');
      boundary();
      start.click();
      conversation = await waitFor(async () => {
        const current = await messages(session);
        return current.some(m => m.role === 'assistant') && current;
      }, '平台没有产生 AI 开场', 32000, 1000);
    }
    const plan = plans[info.id] || [];
    const { key: store, data } = sessionState(session);
    const used = new Set(data.used);
    if (data.pending) {
      const found = conversation.find(m => savedUser(m) && !data.pending.before.includes(m.id));
      if (found) used.add(data.pending.key);
      data.pending = null;
      data.used = [...used];
      sessionStorage.setItem(store, JSON.stringify(data));
    }
    let previousPrompt;
    while (used.size < plan.length || !plan.length) {
      boundary();
      const latest = conversation.filter(m => m.role === 'assistant').at(-1);
      const shouldRecord = ui('ai').checked && conversation.at(-1)?.role === 'assistant' && latest?.id !== previousPrompt;
      const matched = shouldRecord ? selectReply(plan, latest?.content || '', used) : null;
      const match = matched;
      if (!match) {
        pendingDialogue = { item, session, store, latest, lastId: conversation.at(-1)?.id };
        ui('question').textContent = [info.spokenStudentRole, info.spokenTask, latest?.content || '等待 AI 提问'].filter(Boolean).join(' · ');
        ui('review').hidden = false;
        throw new Halt('需要确认 AI 回答。可在面板输入本轮英语，或打开网页完成对话。');
      }
      report(state.title, `AI 对话 ${used.size + 1}/${plan.length}`);
      data.pending = { key: match, before: conversation.map(m => m.id) };
      sessionStorage.setItem(store, JSON.stringify(data));
      await send('/enqueue', {key:match, text:plan.find(p => p.key === match).text, priority:100});
      await chatTurn(session, match);
      used.add(match);
      data.used = [...used];
      data.pending = null;
      sessionStorage.setItem(store, JSON.stringify(data));
      previousPrompt = latest?.id;
      conversation = await messages(session);
    }
    boundary();
    if (!conversation.some(savedUser)) throw Error('找不到已保存的口语录音');
    const finish = find('.el-dialog button','结束对话');
    if (!finish) throw Error('结束对话按钮未就绪');
    finish.click();
    const confirm = await waitFor(() => find('.el-message-box button', '确定'), '没有出现结束确认');
    if (state.stop) {
      find('.el-message-box button', '继续对话')?.click();
      boundary();
    }
    confirm.click();
    await waitFor(async () => {
      const saved = await chatResult(session);
      return saved?.completed === 1;
    }, '服务器尚未确认结束对话', 43000, 1200);
  }

  async function run(ids) {
    if (state.running) return;
    boundaryReset();
    if (!window.confirm('将使用本地合成语音，通过虚拟麦克风录入并提交所选练习。请仅在获准使用合成语音的场景继续。')) return;
    state.running = true;
    state.stop = false;
    state.successes = [];
    state.issues = [];
    ui('review').hidden = true;
    lockButtons(true);
    try {
      report('读取服务器进度');
      const entries = await list();
      const chosen = ids ?? entries.filter(x => x.amsPracticeAnswer?.complete !== 1).slice(0,1).map(x => x.id);
      if (!Array.isArray(chosen) || !chosen.length) { report('当前列表已无待做练习'); return; }
      await connect();
      boundary();
      await request(playback + '/status');
      await driveMic();
      watchWrites();
      for (const id of chosen) {
        boundary();
        const item = entries.find(x => x.id === id);
        if (!item || item.amsPracticeAnswer?.complete === 1) continue;
        state.title = item.practiceName;
        state.id = id;
        try {
          await open(item);
          const info = await infoFor(id);
          await prepare(info, await answerFor(id));
          await recordStories(info);
          await recordWords(info);
          await recordChat(item, info);
          const last = await verifyAnswer(id, a => a.complete === 1, -1, 22000);
          state.successes.push({ id, name: state.title, timeCnt: last.timeCnt });
        } catch (e) {
          if (e instanceof Halt || state.stop) throw e;
          state.issues.push(`${state.title}（${state.part}）：${e.message}`);
          throw new Halt('当前题未确认，已暂停');
        }
      }
      report(`本次确认完成 ${state.successes.length} 项`, state.issues.join('\n'));
    } catch (e) {
      report(e.message, state.issues.join('\n'));
    } finally {
      if (state.stop && pair) await send('/pause',{}).catch(() => {});
      restoreMic();
      resourceObserver?.disconnect();
      lockButtons(false);
      state.running = false;
    }
  }

  function boundaryReset() {
    if (location.href !== entryURL) throw new Halt('页面已切换，请刷新后再加载面板');
    state.stop = false;
    pendingDialogue = null;
  }

  // The companion page is turn-based. The person using it chooses the topic,
  // starts and ends recording in the page, and confirms before playback.
  if (home) {
    ui('heading').textContent = 'AI 学伴 · 单轮练习';
    ui('ai').parentElement.hidden = true;
    ui('check').hidden = true;
    ui('review').hidden = false;
    ui('reply').textContent = '网页已开始录音，播放';
    ui('reply').disabled = true;
    ui('start').textContent = '准备本轮语音';
    report('选择话题，按实际提问填写英文回答。');
    let turn;
    const reset = () => {
      restoreMic();
      turn = null;
      state.running = false;
      ui('start').disabled = false;
      ui('draft').disabled = false;
      ui('pause').disabled = true;
      ui('reply').disabled = true;
    };
    ui('start').onclick = async () => {
      if (state.running) return;
      const text = ui('draft').value.trim();
      if (!text || text.length > 470) {report('请输入 1 至 470 个字符。');return;}
      try {
        boundaryReset();
        state.running = true;
        ui('draft').disabled = true;
        ui('start').disabled = true;
        ui('pause').disabled = false;
        await connect();
        const key = 'turn_' + crypto.randomUUID();
        await send('/enqueue',{key,text,priority:100});
        report('正在生成本轮语音');
        const job = await readyAudio(key);
        boundary();
        await driveMic();
        turn = {key,job};
        ui('reply').disabled = false;
        report('语音已就绪。请先在网页上点录音，再点下方播放。');
      } catch(e) {reset();report(e.message);}
    };
    ui('reply').onclick = async () => {
      if (!turn || ui('reply').disabled) return;
      ui('reply').disabled = true;
      try {
        boundary();
        report('播放中，请勿提前停止录音');
        await playAudio(turn.key,turn.job);
        ui('draft').value = '';
        report('播放完成，请在网页结束本轮录音并核对结果。');
      } catch(e) {report(e.message);}
      finally { reset(); }
    };
    ui('pause').onclick = () => {
      state.stop=true;
      if (turn && !ui('reply').disabled) {reset(); report('已暂停');}
      else report('正在暂停');
    };
    window.speakPracticeKit = {show:() => collapse(false),pause:() => ui('pause').click()};
    return;
  }

  ui('start').onclick = () => run().catch(e => report(e.message));
  ui('pause').onclick = () => { state.stop = true; report('正在暂停。当前录音收尾后停止。'); };
  ui('check').onclick = async () => {
    try {
      const result = await list();
      report(`已完成 ${result.filter(x => x.amsPracticeAnswer?.complete === 1).length}/${result.length} 项`, result.filter(x => x.amsPracticeAnswer?.complete !== 1).map(x => {
        const a = x.amsPracticeAnswer || {};
        return `${x.practiceName}：${a.storyCnt >= 1 ? '朗读已交' : '朗读已存 ' + Object.keys(parseMap(a.storysAnswer)).length + ' 句'}，${a.wordsCnt >= 1 ? '词句已交' : '词句已存 ' + Object.keys(parseMap(a.wordsAnswer)).length + ' 题'}`;
      }).join('\n'));
    } catch (e) { report(e.message); }
  };
  ui('reply').onclick = async () => {
    if (state.running || !pendingDialogue) return;
    const text = ui('draft').value.trim();
    if (!text || text.length > 470) { report('请填写 1 至 470 字符的英文回答'); return; }
    const selected = pendingDialogue;
    state.running = true;
    state.stop = false;
    lockButtons(true);
    try {
      await connect();
      boundary();
      const current = await messages(selected.session);
      if (current.at(-1)?.id !== selected.lastId) throw new Halt('对话已更新，请重新核对提问后继续');
      if (header() !== '日常对话练习 - ' + selected.item.practiceName) throw Error('当前网页已切换到其他主题');
      await driveMic();
      const key = selected.item.id + '_manual_' + crypto.randomUUID();
      report('为本轮回答生成语音');
      await send('/enqueue',{key,text,priority:100});
      const result = await chatTurn(selected.session, key);
      selected.lastId = result.assistant?.id ?? result.user?.id;
      ui('draft').value = '';
      ui('question').textContent = result.assistant?.content || '本轮回答已保存，AI 暂未返回追问。';
      report('本轮录音已保存');
    } catch (e) { report(e.message); }
    finally { restoreMic(); lockButtons(false); state.running = false; }
  };


  window.speakPracticeKit = {
    start:run, pause:() => ui('pause').click(), show:() => collapse(false),
    check:() => ui('check').click(),
    addPlan:(id,entries) => {
      if (!Number.isSafeInteger(id) || id < 1 || state.running) throw Error('题目编号无效或正在运行');
      plans[id] = planFor(id,entries);
    },
    snapshot:() => ({...state,successes:[...state.successes],issues:[...state.issues]}),
  };
})();
