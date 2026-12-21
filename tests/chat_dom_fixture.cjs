// Offline fixtures based on the observed public DOM schema; no account data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const snapshot = new Function(input.snapshot);
function row(id, text, outgoing, label, y, status = '') {
  const content = { innerText: text, textContent: text };
  return {
    getAttribute: name => name === 'data-message-server-id' ? id : null,
    getBoundingClientRect: () => ({ top: y }),
    querySelector: selector => {
      if (selector === '[data-e2e="msg-item-content"]') return content;
      if (selector === '[class*="MessageBoxTime"]') return label ? { innerText: label } : null;
      if (selector === '[class*="messageMessageBoxcontentBox"][class*="isFromMe"]') return outgoing ? {} : null;
      if (selector === '[class*="ContentSide"]') return { innerText: status, getAttribute: () => '' };
      return null;
    },
  };
}
const cases = [
  row('90071992547409931', '1', true, '5分钟前', -500),
  row('90071992547409932', '1', true, '刚刚', 500),
  row('90071992547409933', '1', false, '刚刚', 400),
  row('90071992547409934', '1', true, '刚刚', 300, '发送失败'),
  row('90071992547409935', '1', true, '刚刚', 200, '发送中'),
  row('90071992547409936', '1', true, '刚刚', 100, '未送达'),
  row('0', '1', true, '刚刚', 90),
  row('local-temp', '1', true, '刚刚', 80),
];
global.document = { querySelectorAll: () => cases };
const result = snapshot();
const byId = new Map(result.map(message => [message.id, message]));
assert.equal(byId.get('90071992547409931').settled, true);
assert.equal(byId.get('90071992547409932').settled, true);
assert.equal(byId.get('90071992547409933').outgoing, false);
for (const id of ['90071992547409934','90071992547409935','90071992547409936','0','local-temp']) {
  assert.equal(byId.get(id).settled, false, id);
}
assert.equal(result[0].id, '90071992547409931');
assert.notEqual(result[0].id, '90071992547409932');
console.log('server-ID DOM scenarios passed');
