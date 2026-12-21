// Offline DOM fixture: no browser, network or real account.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
global.innerWidth = 1200;
global.window = { innerWidth: 1200 };
global.getComputedStyle = () => ({ display: 'block', visibility: 'visible' });
function element(text, x, y, width, height) {
  return {
    innerText: text, textContent: text, children: [], parentElement: null,
    getAttribute: () => '', querySelector: () => null,
    getBoundingClientRect: () => ({ left: x, top: y, width, height, right: x + width, bottom: y + height }),
  };
}
const box = element('', 500, 700, 650, 40);
function fixture(label, outgoing, state = '', copies = 1) {
  const nodes = [];
  if (label) nodes.push(element(label, 760, 150, 80, 20));
  for (let i = 0; i < copies; i++) {
    const message = element('1', outgoing ? 1000 : 450, 220 + i * 70, 70, 30);
    const row = element('1 ' + state, outgoing ? 950 : 420, 210 + i * 70, 200, 55);
    row.children = [message];
    message.parentElement = row;
    nodes.push(message);
  }
  global.document = { querySelectorAll: selector => selector === 'img,video,canvas' ? [] : nodes };
}
const scan = new Function(input.scan);
const count = new Function(input.count);
const todayTokens = ['2026-12-21'];
const cases = [
  { label: '今天 10:00', outgoing: true, ok: true, count: 1 },
  { label: '2026-12-21 10:00', outgoing: true, ok: true, count: 1 },
  { label: '今天 10:00', outgoing: false, ok: false, count: 0 },
  { label: '昨天 23:00', outgoing: true, ok: false, count: 1 },
  { label: '', outgoing: true, ok: false, count: 1 },
  { label: '今天 10:00', outgoing: true, state: '发送失败', ok: false, count: 0 },
  { label: '今天 10:00', outgoing: true, state: '发送中', ok: false, count: 0 },
  { label: '今天 10:00', outgoing: true, state: '未送达', ok: false, count: 0 },
  { label: '今天 10:00', outgoing: true, copies: 2, ok: true, count: 2 },
];
for (const c of cases) {
  fixture(c.label, c.outgoing, c.state, c.copies);
  assert.equal(scan(box, todayTokens, true).ok, c.ok, JSON.stringify(c));
  assert.equal(count(box, '1'), c.count, JSON.stringify(c));
}
// A sender container plus its same-text child must count as one bubble.
const leaf = element('1', 1000, 250, 70, 30);
const parent = element('1', 990, 245, 90, 40);
parent.children = [leaf]; leaf.parentElement = parent;
global.document = { querySelectorAll: () => [parent, leaf] };
assert.equal(count(box, '1'), 1);
console.log('10 offline DOM scenarios passed');
