// Runs apps_script/Code.gs against stand-ins for Google's services: node tests/test_sender.js
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
const code = fs.readFileSync(path.join(__dirname, '../apps_script/Code.gs'), 'utf8');

function world(options = {}) {
  const w = { sent: [], props: {}, triggers: ['old'], now: '2026-12-29T07:30:00+05:30', status: 200,
    briefing: { date: '2026-12-29', subject: 'S', text: 'T', html: 'H' }, mailFails: false, feeds: true, ...options };
  class FakeDate extends Date { constructor(...a) { super(...(a.length ? a : [w.now])); } static now() { return +new Date(w.now); } }
  const feed = `<rss><item><title><![CDATA[Ben &amp; <b>Ann</b>]]></title><link>https://x.y/?a=1&amp;b=2</link>
    <pubDate>Mon, 28 Dec 2026 10:00:00 GMT</pubDate></item><item><title>Old</title><link>https://x.y/o</link>
    <pubDate>Sun, 27 Dec 2026 10:00:00 GMT</pubDate></item></rss>`;
  const context = { console: { warn() {} }, Date: FakeDate,
    Utilities: { formatDate(d, zone, f) {
      const s = new Date(+d + 330 * 60000).toISOString();
      return f === 'HHmm' ? s.slice(11, 13) + s.slice(14, 16) : s.slice(0, 10); } },
    LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock() {} }) },
    PropertiesService: { getScriptProperties: () => ({ getProperty: k => w.props[k] || null, setProperty: (k, v) => { w.props[k] = v; } }) },
    Session: { getEffectiveUser: () => ({ getEmail: () => 'me@example.com' }) },
    MailApp: { sendEmail(m) { if (w.mailFails) throw new Error('mail'); w.sent.push(m); } },
    UrlFetchApp: { fetch(url) {
      const ours = url.includes('latest.json');
      if (!ours && !w.feeds) throw new Error('down');
      return { getResponseCode: () => ours ? w.status : 200, getContentText: () => ours ? JSON.stringify(w.briefing) : feed }; } },
    ScriptApp: { getProjectTriggers: () => w.triggers.map(t => ({ getHandlerFunction: () => 'sendDailyBriefing', t })),
      deleteTrigger(t) { w.triggers = w.triggers.filter(x => x !== t.t); },
      newTrigger: () => ({ timeBased: () => ({ everyMinutes: n => ({ create() { w.triggers.push('every' + n); } }) }) }) } };
  vm.runInNewContext(code, context);
  w.at = (time) => { w.now = `2026-12-29T${time}:00+05:30`; context.sendDailyBriefing(); return w; };
  w.run = context;
  return w;
}
const old = { date: '2026-12-28', subject: 'Old', text: 'T', html: 'H' };
const tests = {
  'sends once, at 7:30 and not before'() {
    const w = world(); w.at('07:29'); assert.equal(w.sent.length, 0);
    w.at('07:30').at('07:35').at('09:00'); assert.equal(w.sent.length, 1);
    assert.equal(w.sent[0].to, 'me@example.com'); },
  'never sends yesterday\'s briefing; waits, then sends headlines'() {
    const w = world({ briefing: old }); w.at('07:30').at('07:35'); assert.equal(w.sent.length, 0);
    w.at('07:40').at('07:45'); assert.equal(w.sent.length, 1);
    assert.match(w.sent[0].subject, /^Morning headlines: Ben & Ann/);
    assert.ok(w.sent[0].htmlBody.includes('https://x.y/?a=1&amp;b=2') && !w.sent[0].body.includes('Old')); },
  'uses the full briefing if it turns up at 7:35'() {
    const w = world({ briefing: old }); w.at('07:30'); w.briefing = { ...old, date: '2026-12-29', subject: 'New' };
    assert.equal(w.at('07:35').sent[0].subject, 'New'); },
  'GitHub down sends headlines'() { const w = world({ status: 503 }); assert.equal(w.at('07:41').sent.length, 1); },
  'a failed send is retried'() {
    const w = world({ mailFails: true }); assert.throws(() => w.at('07:30')); w.mailFails = false;
    assert.equal(w.at('07:35').sent.length, 1); },
  'everything down: no blank email, retries, stops at noon'() {
    const w = world({ status: 503, feeds: false }); assert.throws(() => w.at('07:40')); assert.equal(w.sent.length, 0);
    w.feeds = true; assert.equal(w.at('12:00').sent.length, 0); assert.equal(w.at('11:55').sent.length, 1); },
  'setup leaves exactly one trigger and sends a test'() {
    const w = world(); w.run.setup(); w.run.setup(); assert.deepEqual(w.triggers, ['every5']);
    assert.match(w.sent[0].subject, /^\[Test\] S/); assert.equal(w.at('07:30').sent.length, 3); },
};
for (const [name, test] of Object.entries(tests)) { test(); console.log('ok -', name); }
