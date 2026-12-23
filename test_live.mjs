// When events and jackpots load, what a return to the tab leaves on the page and which privacy notice
// the dialog links: runs the real overrides/pc-live.js on minimal stand-ins.   node --test test_live.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const SCRIPT = readFileSync(new URL('overrides/pc-live.js', import.meta.url), 'utf8');
const MINUTE = 60 * 1000;

class Element {
  constructor(tag, className = '', ...children) { Object.assign(this, { tag, className, children: [], hidden: false }); this.append(...children); }
  setAttribute(name, value) { this[name] = value; }
  append(...elements) { elements.forEach(element => { element.parent = this; this.children.push(element); }); }
  prepend(element) { element.parent = this; this.children.unshift(element); }
  remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
  all() { return this.children.flatMap(child => [child, ...child.all()]); }
  contains(element) { return element === this || this.all().includes(element); }
  get lastElementChild() { return this.children[this.children.length - 1]; }
  closest(tag) { return this.tag === tag ? this : this.parent.closest(tag); }
  has(selector) { return selector === this.tag || this.className.split(' ').includes(selector.slice(1)); }
  within(selector) { return Boolean(this.parent) && (this.parent.has(selector) || this.parent.within(selector)); }
  querySelectorAll(selectors) { // classes only: ".a", ".a .b" and ".a, .b"
    const wanted = selectors.split(',').map(selector => selector.trim().split(' ').reverse());
    return this.all().filter(element => wanted.some(([own, outer]) => element.has(own) && (!outer || element.within(outer))));
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
}

const settle = () => new Promise(resolve => setTimeout(resolve, 5));

// Texts and classes of the jackpot rows as Webflow has them.
function row([name, amount], i, all) {
  const div = (className, textContent) => Object.assign(new Element('div', className), { textContent });
  return new Element('div', i === all.length - 1 ? 'jackpot_card is-last' : 'jackpot_card', div('jackpot_card-number', '0' + (i + 1)),
    div('text-size-large is-jackpot', name), new Element('div', i ? 'jackpot_value' : 'jackpot_value is-gold',
      div('jackpot_value-text', amount), div('jackpot_value-text', 'TZS')));
}

async function page(answer, jackpots = null) {
  const empty = () => new Element('div', 'w-dyn-empty');
  const heading = new Element('h3');
  heading.firstChild = { textContent: 'TOP 3 ' };
  const body = new Element('body', '',
    new Element('section', 'section-jackpot', new Element('div', 'jackpot_title', heading),
      new Element('div', 'jackpot_block', ...[['GRAND', '3,000,000'], ['MAJOR', '1,000,000'], ['MINOR', '100,000']].map(row))),
    new Element('section', 'section-me', new Element('div', 'me_list-wrapper w-dyn-list', empty())),
    new Element('section', 'section-events', new Element('div', 'events_list-wrapper w-dyn-list', empty())));
  const state = { answer, jackpots, now: Date.parse('2027-01-01T12:00:00Z'), requests: 0, jackpotRequests: [] };
  const config = { api: 'https://crm.example/api/public/v1', lang: 'en', casino: 'mbeya', t: { casinos: {} } };
  const onVisible = [];
  const document = {
    body, activeElement: body, readyState: 'complete', hidden: false,
    getElementById: () => ({ textContent: JSON.stringify(config) }),
    createElement: tag => new Element(tag),
    querySelector: selector => body.querySelector(selector),
    addEventListener: (type, listener) => { onVisible.push(listener); },
  };
  vm.runInNewContext(SCRIPT, {
    document, location: new URL('https://www.premiercasino.tz/mbeya'), URL, Intl, AbortController, setTimeout, clearTimeout,
    Date: class extends Date { static now() { return state.now; } },
    fetch: async url => {
      const reply = body => ({ ok: true, status: 200, headers: new Headers(), json: async () => body });
      if (new URL(url).pathname.endsWith('/jackpots')) {
        state.jackpotRequests.push(new URL(url).search);
        if (!state.jackpots) throw new TypeError('unreachable');
        return reply(state.jackpots);
      }
      state.requests += 1;
      if (state.during) state.during();
      if (!state.answer) throw new TypeError('unreachable');
      return reply({ events: state.answer });
    },
  });
  await settle();
  return Object.assign(state, {
    document, body,
    rows: () => body.querySelector('.jackpot_block').children.map(card => [card.className.slice(13), card.children[2].className.slice(14),
      card.children[0].textContent, card.children[1].textContent, ...card.children[2].children.map(element => element.textContent)].join('|')),
    top: () => heading.firstChild.textContent,
    titles: () => body.querySelectorAll('.heading-style-h4').map(element => element.textContent),
    lists: () => ['.me_list', '.events_list', '.w-dyn-empty'].map(selector => body.querySelectorAll(selector).length),
    hidden: () => ['.section-me', '.section-events'].map(selector => body.querySelector(selector).hidden),
    comeBack: async minutes => { state.now += minutes * MINUTE; onVisible.forEach(listener => listener()); await settle(); },
  });
}

const soon = (title, more) => ({ id: title, kind: 'soon', casino: 'mbeya', title, summary: 'Text', startsAt: '2027-01-05T18:00:00Z', ...more });

test('a return after five minutes leaves exactly one current list in each block', async () => {
  const mbeya = await page([soon('Old'), soon('Second')]);
  assert.deepEqual(mbeya.titles(), ['Old', 'Second']);
  assert.deepEqual(mbeya.lists(), [1, 1, 0]);
  mbeya.answer = [soon('New')];
  await mbeya.comeBack(1);
  assert.deepEqual([mbeya.requests, mbeya.titles()], [1, ['Old', 'Second']]);
  await mbeya.comeBack(5);
  assert.deepEqual([mbeya.requests, mbeya.titles()], [2, ['New']]);
  assert.deepEqual(mbeya.lists(), [1, 1, 0]);
  assert.deepEqual(mbeya.hidden(), [true, false]);
});

test('focus in the lists: no request before, no change after, never more than one in five minutes', async () => {
  const mbeya = await page([soon('Old', { ctaUrl: 'https://example.com/' })]);
  const link = mbeya.body.querySelector('.pc-event-link');
  mbeya.answer = [soon('New')];
  mbeya.document.activeElement = link;
  for (const minutes of [6, 0.1, 0.1, 6]) await mbeya.comeBack(minutes);
  assert.equal(mbeya.requests, 1);
  mbeya.document.activeElement = mbeya.body;
  mbeya.during = () => { mbeya.document.activeElement = link; };
  for (const minutes of [0.1, 0.1, 0.1]) await mbeya.comeBack(minutes);
  mbeya.document.activeElement = mbeya.body;
  await mbeya.comeBack(1);
  assert.equal(mbeya.requests, 2);
  assert.ok(mbeya.body.contains(link));
});

test('a failed request keeps the current items and is not repeated within five minutes', async () => {
  const mbeya = await page([soon('Over', { endsAt: '2027-01-01T12:03:00Z', startsAt: '2027-01-01T10:00:00Z' }), soon('Stays')]);
  assert.deepEqual(mbeya.titles(), ['Over', 'Stays']);
  mbeya.answer = null;
  for (const minutes of [6, 1, 1]) await mbeya.comeBack(minutes);
  assert.deepEqual([mbeya.requests, mbeya.titles()], [2, ['Stays']]);
});

const jackpot = (name, amount, more) => ({ id: name, name, amount, currency: 'TZS', updatedAt: '2027-01-01T10:00:00Z', ...more });
const BUILT_IN = ['|is-gold|01|GRAND|3,000,000|TZS', '||02|MAJOR|1,000,000|TZS', 'is-last||03|MINOR|100,000|TZS'];

test('jackpots from the CRM fill the same rows, numbers and heading', async () => {
  const mbeya = await page([], { jackpots: [jackpot('Grand', 8790403), jackpot(' Major ', 1000), jackpot('Minor', 0)] });
  assert.deepEqual(mbeya.jackpotRequests, ['?casino=mbeya&locale=en']);
  assert.deepEqual(mbeya.rows(), ['|is-gold|01|Grand|8,790,403|TZS', '||02|Major|1,000|TZS', 'is-last||03|Minor|0|TZS']);
  const [first] = mbeya.body.querySelectorAll('.jackpot_card');
  mbeya.jackpots = { jackpots: [jackpot('Only', 5)] };
  await mbeya.comeBack(4);
  assert.equal(mbeya.jackpotRequests.length, 1);
  await mbeya.comeBack(2);
  assert.deepEqual([mbeya.jackpotRequests.length, mbeya.rows(), mbeya.top()], [2, ['is-last|is-gold|01|Only|5|TZS'], 'TOP 1 ']);
  mbeya.jackpots = { jackpots: Array.from({ length: 10 }, (_, i) => jackpot('J' + i, i)) };
  await mbeya.comeBack(6);
  assert.deepEqual([mbeya.rows().length, mbeya.rows()[8], mbeya.rows()[9], mbeya.top()], [10, '||09|J8|8|TZS', 'is-last||10|J9|9|TZS', 'TOP 10 ']);
  assert.equal(mbeya.body.querySelectorAll('.jackpot_card')[0], first, 'rows on the page are reused');
});

test('the rows on the page stay unless the whole answer can be shown', async () => {
  const good = jackpot('Good', 1);
  const answers = [null, {}, [], { jackpots: [] }, { jackpots: null }, { jackpots: 'text' }, { jackpots: Array(11).fill(good) },
    ...[null, jackpot('', 1), jackpot('  ', 1), jackpot(7, 1), jackpot('A', '1'), jackpot('A', 1.5), jackpot('A', -1), jackpot('A', null),
      jackpot('A', 1, { currency: 'USD' })].map(bad => ({ jackpots: [good, bad] }))];
  for (const answer of answers) {
    const mbeya = await page([], answer);
    assert.deepEqual([mbeya.rows(), mbeya.top()], [BUILT_IN, 'TOP 3 '], JSON.stringify(answer));
  }
  const mbeya = await page([], { jackpots: [good] });
  mbeya.jackpots = { jackpots: [] };
  await mbeya.comeBack(6);
  assert.deepEqual(mbeya.rows(), ['is-last|is-gold|01|Good|1|TZS']);
});

// The address behind "Privacy notice" once the contact dialog has asked the CRM.
async function noticeLink(lang, notice, host = 'www.premiercasino.tz') {
  const elements = {};
  const find = selector => elements[selector] ||= {
    dataset: {}, classList: { add() {} }, querySelector: find, remove() {}, showModal() {},
    addEventListener(type, listener) { this[type] = listener; },
  };
  const config = { api: 'https://crm.example/api/public/v1', lang, casino: null, t: {} };
  const answer = { capabilities: { contactForm: true }, captcha: { siteKey: 'key' }, privacyNotice: { url: notice } };
  vm.runInNewContext(SCRIPT, {
    document: {
      readyState: 'complete', addEventListener() {}, getElementById: () => ({ textContent: JSON.stringify(config) }),
      querySelector: selector => ['.pc-dialog', '.pc-contact-link'].includes(selector) ? find(selector) : null,
    },
    window: { turnstile: { render: () => 'widget' } }, location: new URL(`https://${host}/`),
    URL, Intl, AbortController, setTimeout, clearTimeout,
    fetch: async () => ({ ok: true, status: 200, headers: new Headers(), json: async () => answer }),
  });
  find('.pc-contact-link').click({ preventDefault() {} });
  await settle();
  assert.equal(find('.pc-privacy').hidden, false);
  return find('.pc-privacy').href;
}

test('the dialog links the notice of the CRM; Chinese pages open our own one in Chinese', async () => {
  const www = 'https://www.premiercasino.tz', stand = 'stand.example.app';
  assert.equal(await noticeLink('zh-Hans', www + '/privacy'), www + '/zh/privacy');
  assert.equal(await noticeLink('zh-Hans', `https://${stand}/privacy`, stand), `https://${stand}/zh/privacy`);
  assert.equal(await noticeLink('en', www + '/privacy'), www + '/privacy');
  assert.equal(await noticeLink('zh-Hans', 'https://example.com/privacy'), 'https://example.com/privacy');
});
