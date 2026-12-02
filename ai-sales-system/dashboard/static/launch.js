'use strict';
// Launch room. All agent output is inserted as text, or shown in a sandboxed
// iframe without scripts: it is written by an AI and must not run on this page.

const $ = id => document.getElementById(id);
const AGENTS = {
    ceo: { name: 'CEO', icon: 'crown', job: 'Plans and reviews' },
    product: { name: 'Product', icon: 'target', job: 'Writes the spec' },
    engineer: { name: 'Engineer', icon: 'code', job: 'Builds the page' },
    marketing: { name: 'Marketing', icon: 'megaphone', job: 'Writes the copy' },
    qa: { name: 'QA', icon: 'shield', job: 'Checks everything' },
};
const STATUS = {
    running: ['Running', 'is-live', null],
    success: ['Finished, QA passed', 'is-ok', 'check'],
    attention: ['Finished, QA did not pass', 'is-fail', 'alert'],
    failed: ['Finished with failures', 'is-fail', 'x'],
    blocked: ['Not started', 'is-fail', 'alert'],
    error: ['Crashed', 'is-fail', 'x'],
    stopped: ['Stopped', 'is-mute', 'minus'],
    interrupted: ['Interrupted', 'is-fail', 'alert'],
};
const CONN_STATES = { ok: ['check', 'is-ok'], failed: ['x', 'is-fail'], skipped: ['minus', 'is-mute'] };

let current = null;   // { id, events, run }
let pollTimer = null;
let lastAnnounced = '';

// ── Small helpers ──────────────────────────────────────────
function el(tag, props, ...kids) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
        if (k in node) node[k] = v; else node.setAttribute(k, v);
    }
    node.append(...kids.filter(k => k !== null && k !== undefined && k !== ''));
    return node;
}
function icon(name, cls = '') {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'icon ' + cls);
    svg.setAttribute('aria-hidden', 'true');
    const use = document.createElementNS(ns, 'use');
    use.setAttribute('href', '#i-' + name);
    svg.append(use);
    return svg;
}
const text = v => typeof v === 'string' ? v : v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v);
const clean = v => text(v).replace(/[\p{Extended_Pictographic}️]\s*/gu, '').trim();
const list = v => Array.isArray(v) ? v : v ? [v] : [];
const nameOf = a => AGENTS[a] ? AGENTS[a].name : a === 'slack' ? 'Slack' : 'System';
const clock = iso => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
function duration(ms) {
    const s = Math.max(0, Math.round(ms / 1000));
    return s < 60 ? s + 's' : Math.floor(s / 60) + 'm ' + String(s % 60).padStart(2, '0') + 's';
}
async function api(path, body) {
    const opts = body === undefined ? {} : {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-LaunchMind': '1' }, body: JSON.stringify(body),
    };
    const res = await fetch('/api/launch/' + path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.error || 'The dashboard answered with HTTP ' + res.status + '.'), { data, status: res.status });
    return data;
}
const problem = e => e instanceof TypeError ? 'The dashboard is not answering. Is its window still open?' : e.message;

// ── Connections ────────────────────────────────────────────
function renderConn(target, checks, note) {
    target.replaceChildren(...['AI', 'GitHub', 'Slack', 'Gmail'].map(name => {
        const [state, detail] = (checks && checks[name]) || ['', note];
        const [ic, cls] = CONN_STATES[state] || ['minus', 'is-mute'];
        return el('li', {}, icon(ic, cls), el('strong', {}, name), el('span', {}, detail));
    }));
}
async function runCheck(target) {
    renderConn(target, null, 'Checking…');
    try {
        const { checks } = await api('check', {});
        renderConn(target, checks);
        return checks;
    } catch (e) {
        renderConn(target, null, 'Not checked');
        throw e;
    }
}
$('check').onclick = async () => {
    $('check').disabled = true;
    try { await runCheck($('conn-list')); }
    catch (e) { renderConn($('conn-list'), null, problem(e)); }
    $('check').disabled = false;
};

// ── Starting ───────────────────────────────────────────────
const mode = () => document.querySelector('input[name=mode]:checked').value;
document.querySelectorAll('input[name=mode]').forEach(r => r.onchange = () => {
    $('start').textContent = mode() === 'live' ? 'Review live run' : 'Start demo run';
});
$('idea').oninput = () => { $('idea-error').textContent = ''; };

async function startRun(extra) {
    const { id } = await api('runs', { idea: $('idea').value, mode: mode(), ...extra });
    openRun(id, true);
}
$('launch-form').onsubmit = async ev => {
    ev.preventDefault();
    if (!$('idea').value.trim()) {
        $('idea-error').textContent = 'Describe your startup idea first.';
        $('idea').focus();
        return;
    }
    if (mode() === 'live') return confirmLive();
    $('start').disabled = true;
    try { await startRun({}); }
    catch (e) { $('idea-error').textContent = problem(e); }
    $('start').disabled = false;
};

let checkNo = 0;
async function confirmLive() {
    const mine = ++checkNo;
    $('confirm-error').textContent = '';
    $('override').checked = false;
    $('override-row').hidden = true;
    $('confirm-yes').disabled = true;
    $('confirm').showModal();
    $('confirm-no').focus();
    try {
        const checks = await runCheck($('confirm-conn'));
        if (mine !== checkNo) return;  // the dialog was closed and opened again meanwhile
        const bad = Object.values(checks).some(([s]) => s === 'failed');
        $('override-row').hidden = !bad;
        $('confirm-yes').disabled = bad;
    } catch (e) { $('confirm-error').textContent = problem(e); }
}
$('override').onchange = () => { $('confirm-yes').disabled = !$('override').checked; };
$('confirm-no').onclick = () => $('confirm').close();
$('confirm').onclose = () => { checkNo++; $('start').focus(); };
$('confirm-yes').onclick = async () => {
    $('confirm-yes').disabled = true;
    try {
        await startRun({ confirm_live: true, allow_failures: $('override').checked });
        $('confirm').close();
    } catch (e) { $('confirm-error').textContent = problem(e); }
};

$('stop').onclick = async () => {
    // First click arms the button, second click stops
    if ($('stop').dataset.armed !== '1') {
        $('stop').dataset.armed = '1';
        $('stop').textContent = 'Click again to stop';
        setTimeout(disarmStop, 4000);
        return;
    }
    $('stop').disabled = true;
    try { await api('runs/' + current.id + '/stop', {}); } catch (e) { showNotice(problem(e)); }
    $('stop').disabled = false;
    disarmStop();
    poll();
};
function disarmStop() { $('stop').dataset.armed = ''; $('stop').textContent = 'Stop run'; }

// ── Reading events into a picture of the run ───────────────
function reduce(events, run) {
    const s = { agents: {}, spec: null, html: '', copy: null, qa: null, result: null, engineer: null, email: '', slack: '', revisions: 0, checks: null };
    for (const a in AGENTS) s.agents[a] = { state: 'idle', text: AGENTS[a].job, ms: 0, since: null, started: false };
    let active = null;

    const leave = (time, state) => {
        if (!active) return;
        const a = s.agents[active];
        a.ms += new Date(time) - a.since;
        a.since = null;
        a.state = state;
        active = null;
    };
    const enter = (who, time, note) => {
        if (!s.agents[who]) return;
        if (active !== who) {
            leave(time, active === 'ceo' ? 'waiting' : 'done');
            active = who;
            s.agents[who].since = new Date(time);
        }
        Object.assign(s.agents[who], { state: 'working', text: note, started: true });
    };

    for (const e of events) {
        const p = e.payload || {};
        if (e.kind === 'preflight') s.checks = e.checks;
        else if (e.kind === 'step') enter(e.agent, e.time, clean(e.text));
        else if (e.kind === 'thought') enter(e.agent, e.time, clean(e.text));
        else if (e.kind === 'status') {
            if (e.text.startsWith('Email sent')) s.email = 'sent';
            if (e.text.startsWith('Slack notification')) s.slack = 'sent';
        } else if (e.kind === 'message') {
            if (p.spec) s.spec = p.spec;
            if (e.type === 'revision_request') {
                s.revisions++;
                enter(e.to, e.time, 'Revising after feedback');
            } else if (e.type === 'task' && s.agents[e.to] && !s.agents[e.to].started) {
                Object.assign(s.agents[e.to], { state: 'queued', text: 'Briefed, waiting for its turn' });
            } else if (e.to === 'ceo') {
                let state = 'done', note = 'Work delivered';
                if (e.sender === 'engineer') {
                    s.engineer = { ...s.engineer, ...p };
                    if (p.html) s.html = p.html;
                    note = p.revised ? 'Revised page delivered' : 'Landing page delivered';
                    if (p.github_status === 'failed') { state = 'issues'; note = 'Page built, but GitHub rejected it'; }
                }
                if (e.sender === 'marketing') { s.copy = p.copy || p; note = 'Copy delivered'; }
                if (e.sender === 'product') note = 'Spec delivered';
                if (e.sender === 'qa') {
                    s.qa = p;
                    state = p.verdict === 'pass' ? 'done' : 'issues';
                    note = p.verdict === 'pass' ? 'Passed' : p.verdict === 'fail' ? list(p.issues).length + ' issue(s) found' : 'Review could not be read';
                }
                if (s.agents[e.sender]) {
                    if (active === e.sender) leave(e.time, state);
                    Object.assign(s.agents[e.sender], { state, text: note });
                    enter('ceo', e.time, 'Reviewing the ' + nameOf(e.sender) + ' work');
                }
            } else if (e.to === 'slack') enter('ceo', e.time, 'Posting the final summary');
        } else if (e.kind === 'end') {
            const who = active;
            leave(e.time, e.status === 'finished' ? 'done' : 'issues');
            if (e.status === 'finished') {
                s.result = e.result;
                s.spec = e.result.product_spec;
                s.html = e.result.engineer_result.html || s.html;
                s.engineer = e.result.engineer_result;
                s.copy = e.result.marketing_result;
                s.qa = e.result.qa_result;
                Object.assign(s.agents.ceo, { state: 'done', text: 'Run closed' });
                if (s.engineer.github_status === 'failed') Object.assign(s.agents.engineer, { state: 'issues', text: 'Page built, but GitHub rejected it' });
            } else if (who) s.agents[who].text = e.status === 'stopped' ? 'Stopped here' : 'Failed here';
        }
    }
    if (active && run.status === 'interrupted') {
        const a = s.agents[active];
        Object.assign(a, { state: 'issues', text: 'Interrupted here', since: null });
    }
    if (run.status !== 'running') {
        for (const a of Object.values(s.agents)) if (['idle', 'queued'].includes(a.state)) Object.assign(a, { state: 'idle', text: 'Not reached' });
            else if (a.state === 'waiting') Object.assign(a, { state: 'ended', text: 'Run ended early' });
    }
    s.active = active;
    return s;
}

// ── Drawing ────────────────────────────────────────────────
const AGENT_STATES = {
    idle: ['Waiting', null], ended: ['Ended', null], queued: ['Up next', null], waiting: ['Overseeing', null],
    working: ['Working', 'beat'], done: ['Done', 'check'], issues: ['Needs attention', 'alert'],
};
function renderTeam(s) {
    $('team').replaceChildren(...Object.entries(AGENTS).map(([key, info]) => {
        const a = s.agents[key];
        const [label, mark] = AGENT_STATES[a.state];
        const ms = a.ms + (a.since ? Date.now() - a.since : 0);
        return el('li', { className: 'agent ' + a.state, title: a.text },
            el('div', { className: 'agent-top' }, icon(info.icon), info.name),
            el('div', { className: 'agent-state' }, mark === 'beat' ? el('span', { className: 'beat' }) : mark ? icon(mark) : '', label),
            el('p', { className: 'agent-text' }, a.text),
            el('div', { className: 'agent-time' }, a.started ? duration(ms) : ''));
    }));
}

function renderDelivery(s, run) {
    const over = run.status !== 'running';
    // What we can honestly say when no final result exists
    const guess = (agent) => !s.agents[agent].started ? (over ? 'not reached' : 'pending')
        : over ? 'unknown' : 'pending';
    const noKey = name => s.checks && s.checks[name] && s.checks[name][1] === 'not configured' ? 'skipped' : '';
    const d = s.result ? s.result.delivery : {
        'GitHub issue': s.engineer && s.engineer.issue_status || guess('engineer'),
        'GitHub PR': s.engineer && s.engineer.github_status || guess('engineer'),
        'Email': s.email || noKey('Gmail') || guess('marketing'),
        'Slack': s.slack || guess('marketing'),
    };
    const links = { 'GitHub issue': s.engineer && s.engineer.issue_url, 'GitHub PR': s.engineer && s.engineer.pr_url };
    const icons = { 'GitHub issue': 'list', 'GitHub PR': 'git', 'Email': 'mail', 'Slack': 'chat' };
    const words = {
        created: ['Created', 'is-ok'], sent: ['Sent', 'is-ok'], failed: ['Failed, see raw log', 'is-fail'],
        skipped: [run.mode === 'demo' ? 'Off in demo' : 'Skipped, no key', 'is-mute'],
        pending: ['Pending', 'is-mute'], 'not reached': ['Not reached', 'is-mute'],
        unknown: ['Unknown, check the account', 'is-fail'],
    };
    $('delivery').replaceChildren(...Object.keys(icons).map(name => {
        const st = d[name];
        const [word, cls] = words[st] || [text(st), 'is-mute'];
        const url = text(links[name]);
        const link = url.startsWith('https://github.com/')
            ? el('a', { href: url, target: '_blank', rel: 'noopener' }, 'Open #' + url.split('/').pop()) : '';
        return el('li', {}, icon(icons[name], cls), el('div', {}, el('strong', {}, name), el('span', { className: cls }, word), link ? ' · ' : '', link));
    }));
}

function feedItem(e) {
    const line = (who, rest, cls) => el('p', { className: cls || '' }, el('span', { className: 'who' }, who + ' '), rest);
    const body = el('div', {});
    if (e.kind === 'step') body.append(line(nameOf(e.agent), clean(e.text)));
    else if (e.kind === 'thought') body.append(line(nameOf(e.agent), clean(e.text), 'soft'));
    else if (e.kind === 'status') body.append(el('p', { className: 'soft' }, clean(e.text)));
    else if (e.kind === 'preflight') {
        const bad = Object.entries(e.checks).filter(([, c]) => c[0] === 'failed').map(([n]) => n);
        body.append(line('System', bad.length ? 'connection check failed for ' + bad.join(', ') : 'connection check passed'));
        body.append(el('ul', {}, ...Object.entries(e.checks).map(([n, [st, why]]) => el('li', {}, n + ': ' + (st === 'failed' ? 'failed, ' : '') + why))));
    } else if (e.kind === 'end') {
        body.append(line('System', e.status === 'finished' ? 'run finished' : text(e.error)));
    } else if (e.kind === 'message') {
        const p = e.payload || {}, to = nameOf(e.to);
        const what = e.type === 'task' ? 'briefed ' + to
            : e.type === 'revision_request' ? 'asked ' + to + ' for changes'
            : e.to === 'slack' ? 'sent the final summary to Slack'
            : e.sender === 'product' && e.to !== 'ceo' ? 'shared the spec with ' + to
            : e.sender === 'qa' ? 'reported: ' + text(p.verdict)
            : (p.revised ? 'delivered a revision to ' : 'reported back to ') + to;
        body.append(line(nameOf(e.sender), what));
        const issues = e.type === 'revision_request' || e.sender === 'qa' ? list(p.issues || p.issue) : [];
        if (issues.length) body.append(el('ul', {}, ...issues.map(i => el('li', {}, text(i)))));
        const shown = JSON.stringify(p, (k, v) => k === 'html' ? '[' + text(v).length + ' characters, see Landing page]' : v, 2);
        body.append(el('details', {}, el('summary', {}, 'Message content'), el('pre', {}, shown)));
    }
    return el('li', {}, el('time', { dateTime: e.time }, clock(e.time)), body);
}
function appendFeed(events) {
    const feed = $('feed');
    const atEnd = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 60;
    feed.append(...events.map(feedItem));
    if (atEnd) feed.scrollTop = feed.scrollHeight;
    $('feed-count').textContent = current.events.length + ' events';
}

const drawn = {};  // last data drawn per pane, so iframes and scroll positions are not reset on every poll
function pane(id, data, draw, empty) {
    const key = JSON.stringify(data) + (data ? '' : empty);
    if (drawn[id] === key) return;
    drawn[id] = key;
    $(id).replaceChildren(...(data ? draw(data) : [el('p', { className: 'empty' }, empty)]));
}
function safeFrame(html, title) {
    const f = el('iframe', { title });
    f.setAttribute('sandbox', '');
    f.srcdoc = html;
    return f;
}
const section = (title, ...kids) => kids.length ? [el('h3', {}, title), ...kids] : [];
const bullets = items => items.length ? [el('ul', {}, ...items.map(i => el('li', {}, i)))] : [];

function renderOutputs(s, run) {
    const gone = run.status !== 'running' ? 'This run ended before this was made.' : '';
    pane('p-page', s.html, html => {
        const frame = safeFrame(html, 'Landing page preview');
        const full = el('button', { type: 'button', className: 'btn btn-quiet' }, 'Full screen');
        full.onclick = () => frame.requestFullscreen();
        return [el('div', { className: 'frame-bar' }, el('span', { className: 'help' }, 'Preview without scripts'), full), frame];
    }, gone || 'The page appears here when Engineer delivers it.');

    pane('p-spec', s.spec, spec => [
        ...section('Value proposition', el('p', {}, text(spec.value_proposition))),
        ...section('Features', ...bullets(list(spec.features).map(f => typeof f === 'object' && f ? text(f.name) + (f.description ? ': ' + text(f.description) : '') : text(f)))),
        ...section('Personas', ...bullets(list(spec.personas).map(p => typeof p === 'object' && p ? [p.name, p.role, p.pain_point].filter(Boolean).map(text).join(' · ') : text(p)))),
        ...section('User stories', ...bullets(list(spec.user_stories).map(text))),
    ], gone || 'The spec appears here when Product delivers it.');

    pane('p-copy', s.copy, c => [
        ...section('Tagline', el('p', {}, text(c.tagline))),
        ...section('Description', el('p', {}, text(c.description))),
        ...section('Email: ' + text(c.email_subject), safeFrame(text(c.email_body), 'Email preview')),
        ...section('Social posts', ...bullets(list(c.social_posts).map(text))),
    ], gone || 'The copy appears here when Marketing delivers it.');

    pane('p-qa', s.qa, q => [
        el('div', { className: 'verdict' },
            el('div', {}, el('span', { className: 'help' }, 'Verdict'), el('b', { className: q.verdict === 'pass' ? 'is-ok' : 'is-fail' }, { pass: 'Pass', fail: 'Fail' }[q.verdict] || 'Unverified')),
            el('div', {}, el('span', { className: 'help' }, 'Ethics score'), el('b', {}, text(q.ethics_score) + (q.ethics_score === 'N/A' ? '' : ' / 10'))),
            el('div', {}, el('span', { className: 'help' }, 'Revisions asked'), el('b', {}, String(s.revisions)))),
        ...section('Reason', el('p', {}, text(q.ethics_justification))),
        ...section('Landing page issues', ...bullets(list(q.html_issues).map(text))),
        ...section('Marketing issues', ...bullets(list(q.copy_issues).map(text))),
        list(q.issues).length ? '' : el('h3', {}, q.verdict === 'pass' ? 'No issues found' : 'No specific issues were listed'),
    ], gone || 'The report appears here when QA finishes.');
}

function chip(node, status) {
    const [label, cls, ic] = STATUS[status] || [status, 'is-mute', 'minus'];
    node.className = 'chip ' + cls;
    node.replaceChildren(ic ? icon(ic) : el('span', { className: 'beat' }), label);
}
function showNotice(msg, calm) {
    $('run-notice').hidden = !msg;
    $('run-notice').textContent = msg || '';
    $('run-notice').classList.toggle('calm', !!calm);
}

function render() {
    const { run, events } = current;
    const s = reduce(events, run);
    const running = run.status === 'running';
    const took = duration((run.ended_at ? new Date(run.ended_at) : running ? new Date() : new Date((events.at(-1) || { time: run.started_at }).time)) - new Date(run.started_at));
    $('run-idea').textContent = run.idea;
    $('run-meta').textContent = (run.mode === 'live' ? 'Live run' : 'Demo run') + ' · started ' + new Date(run.started_at).toLocaleString() + ' · ' + took;
    chip($('run-status'), run.status);
    $('stop').hidden = !running;

    if (run.error) showNotice(run.error + (run.status === 'blocked' ? '. Nothing was posted. Fix ai-sales-system/.env and start again.' : ''), run.status === 'stopped');
    else if (run.status === 'interrupted') showNotice('The run ended without reporting a result, for example because the dashboard was closed. ' + (run.mode === 'live' ? 'Check GitHub, Slack and your inbox for what was already sent.' : ''));
    else if (run.mode === 'demo') showNotice('Demo: the answers are fixed samples and do not match your idea. Steps are slowed down so you can follow them.', true);
    else showNotice('');

    renderTeam(s);
    renderDelivery(s, run);
    renderOutputs(s, run);

    const now = running ? (s.active ? nameOf(s.active) + ' is working' : 'Run started') : STATUS[run.status][0];
    document.title = now + ' | LaunchMind';
    if (now !== lastAnnounced) { lastAnnounced = now; $('announce').textContent = now; }
}

async function loadLog() {
    const id = current.id;
    const { log } = await api('runs/' + id + '/log');
    if (!current || current.id !== id || drawn['p-log'] === log) return;
    drawn['p-log'] = log;
    const box = $('p-log');
    const atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
    box.replaceChildren(log ? el('pre', {}, log) : el('p', { className: 'empty' }, 'No output yet.'));
    if (atEnd) box.scrollTop = box.scrollHeight;
}

// ── Following a run ────────────────────────────────────────
async function poll() {
    clearTimeout(pollTimer);
    const mine = current;
    if (!mine) return;
    try {
        const data = await api('runs/' + mine.id + '?after=' + mine.events.length);
        if (mine !== current) return;
        const wasRunning = mine.run && mine.run.status === 'running';
        mine.run = data.run;
        mine.events.push(...data.events);
        if (data.events.length) appendFeed(data.events);
        render();
        if (!$('p-log').hidden) await loadLog();
        if (data.run.status !== 'running') { if (wasRunning) loadHistory(); return; }
    } catch (e) {
        if (mine !== current) return;
        if (e.status === 404) { closeRun(); $('idea-error').textContent = 'That run was not found.'; return; }
        showNotice('Live view lost: ' + problem(e) + ' Trying again.');
    }
    pollTimer = setTimeout(poll, 1000);
}

function openRun(id, push) {
    current = { id, events: [], run: null };
    for (const k in drawn) delete drawn[k];
    $('feed').replaceChildren();
    // Nothing of the previous run may stay on screen while this one loads
    for (const n of ['p-log', 'team', 'delivery', 'run-idea', 'run-meta', 'run-status', 'feed-count']) $(n).replaceChildren();
    $('run-status').className = '';
    $('stop').hidden = true;
    showNotice('');
    disarmStop();
    $('composer').hidden = true;
    $('run').hidden = false;
    $('new-run').hidden = false;
    if (push) history.pushState({}, '', '/launch?run=' + id);
    window.scrollTo(0, 0);
    poll();
    loadHistory();
}
function closeRun() {
    clearTimeout(pollTimer);
    current = null;
    $('composer').hidden = false;
    $('run').hidden = true;
    $('new-run').hidden = true;
    document.title = 'Launch room | LaunchMind';
    loadHistory();
}
$('new-run').onclick = () => { history.pushState({}, '', '/launch'); closeRun(); $('idea').focus(); };
function route() {
    const id = new URLSearchParams(location.search).get('run');
    if (id) openRun(id, false); else closeRun();
}
window.onpopstate = route;

async function loadHistory() {
    let runs;
    try { runs = await api('runs'); }
    catch (e) { $('history').replaceChildren(el('li', { className: 'help' }, problem(e))); return []; }
    $('history').replaceChildren(...(runs.length ? runs.map(r => {
        const c = el('span', {});
        chip(c, r.status);
        const a = el('a', { href: '/launch?run=' + r.id },
            el('span', { className: 'h-when' }, new Date(r.started_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })),
            el('span', { className: 'h-mode' }, r.mode === 'live' ? 'Live' : 'Demo'),
            el('span', { className: 'h-idea' }, r.idea), c);
        if (current && current.id === r.id) a.setAttribute('aria-current', 'true');
        a.onclick = ev => { if (ev.ctrlKey || ev.metaKey || ev.shiftKey) return; ev.preventDefault(); openRun(r.id, true); };
        return el('li', {}, a);
    }) : [el('li', { className: 'help' }, 'No runs yet. Start with a demo run to see how it works.')]));
    return runs;
}

// ── Result tabs ────────────────────────────────────────────
const tabs = [...document.querySelectorAll('[role=tab]')];
function pick(tab) {
    for (const t of tabs) {
        const on = t === tab;
        t.setAttribute('aria-selected', on);
        t.tabIndex = on ? 0 : -1;
        $(t.getAttribute('aria-controls')).hidden = !on;
    }
    if (tab.id === 't-log' && current) loadLog().catch(() => {});
}
tabs.forEach((t, i) => {
    t.onclick = () => pick(t);
    t.onkeydown = ev => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[ev.key];
        if (!step) return;
        const next = tabs[(i + step + tabs.length) % tabs.length];
        pick(next);
        next.focus();
    };
});

renderConn($('conn-list'), null, 'Not checked yet');
route();
// Opening the page during a run shows that run
if (!current) loadHistory().then(runs => { const r = runs.find(x => x.status === 'running'); if (r && !current) openRun(r.id, false); });
