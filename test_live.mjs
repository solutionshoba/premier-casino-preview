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
  replaceChildren(...elements) { this.children = []; this.append(...elements); }
  prepend(element) { element.parent = this; this.children.unshift(element); }
  remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
  all() { return this.children.flatMap(child => [child, ...child.all()]); }
  contains(element) { return element === this || this.all().includes(element); }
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

async function page(answer, jackpots = null) {
  const empty = () => new Element('div', 'w-dyn-empty');
  const heading = new Element('h3');
  heading.firstChild = { textContent: 'TOP 5 ' };
  const body = new Element('body', '',
    new Element('section', 'section-jackpot', new Element('div', 'jackpot_title', heading), new Element('div', 'jackpot_block')),
    new Element('section', 'section-me', new Element('div', 'me_list-wrapper w-dyn-list', empty())),
    new Element('section', 'section-events', new Element('div', 'events_list-wrapper w-dyn-list', empty())));
  body.querySelector('.section-jackpot').hidden = true;
  const state = { answer, jackpots, jackpotStatus: 200, now: Date.parse('2027-01-01T12:00:00Z'), requests: 0, jackpotRequests: [] };
  const config = { api: 'https://crm.example/api/public/v1', lang: 'en', casino: 'mbeya', unionIcon: '/mark.svg', t: { casinos: {} } };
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
      const reply = (body, status = 200) => ({ ok: status < 300, status, headers: new Headers(), json: async () => body });
      if (new URL(url).pathname.endsWith('/jackpots')) {
        state.jackpotRequests.push(new URL(url).search);
        if (!state.jackpots) throw new TypeError('unreachable');
        return reply(state.jackpots, state.jackpotStatus);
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
    top: () => body.querySelector('.section-jackpot').hidden ? 'hidden' : heading.firstChild.textContent,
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

test('a "Soon in …" item without an image, or with one that does not load, shows the brand mark in its place', async () => {
  const mbeya = await page([soon('With', { imageUrl: '/api/public/v1/events/1/image' }), soon('Without'),
    soon('Empty', { imageUrl: null }), soon('Unsafe', { imageUrl: 'javascript:alert(1)' })]);
  const media = () => mbeya.body.querySelectorAll('.event_card-media').map(element =>
    [element.has('.pc-no-image'), ...element.children.map(img => [img.src, img.alt])]);
  const mark = [true, ['/mark.svg', '']], picture = [false, ['https://crm.example/api/public/v1/events/1/image', '']];
  assert.deepEqual(media(), [picture, mark, mark, mark]);
  mbeya.body.querySelector('.event_card-media').children[0].onerror();
  assert.deepEqual(media(), [mark, mark, mark, mark]);
});

const jackpot = (name, amount, more) => ({ id: name, name, amount, currency: 'TZS', updatedAt: '2027-01-01T10:00:00.123456+00:00', ...more });
const list = (...jackpots) => ({ jackpots });

test('jackpots show what the CRM has, and nothing when it has none', async () => {
  const mbeya = await page([], list(jackpot('Grand', 8790403), jackpot('Major', 99999999999), jackpot('Minor', 1)));
  assert.deepEqual(mbeya.jackpotRequests, ['?casino=mbeya&locale=en']);
  assert.deepEqual([mbeya.top(), mbeya.rows()],
    ['TOP 3 ', ['|is-gold|01|Grand|8,790,403|TZS', '||02|Major|99,999,999,999|TZS', 'is-last||03|Minor|1|TZS']]);
  mbeya.jackpots = list(jackpot('Only', 5));
  await mbeya.comeBack(4);
  assert.equal(mbeya.jackpotRequests.length, 1);
  await mbeya.comeBack(2);
  assert.deepEqual([mbeya.jackpotRequests.length, mbeya.top(), mbeya.rows()], [2, 'TOP 1 ', ['is-last|is-gold|01|Only|5|TZS']]);
  mbeya.jackpots = list();
  await mbeya.comeBack(6);
  assert.deepEqual([mbeya.top(), mbeya.rows()], ['hidden', []]);
  mbeya.jackpots = list(...Array.from({ length: 10 }, (_, i) => jackpot('J' + i, i + 1)));
  await mbeya.comeBack(6);
  assert.deepEqual([mbeya.top(), mbeya.rows().length, mbeya.rows()[9]], ['TOP 10 ', 10, 'is-last||10|J9|10|TZS']);
});

test('an incomplete jackpot answer counts as none: hidden at first, later the confirmed rows stay', async () => {
  const good = jackpot('Good', 7), without = key => ({ ...jackpot('A', 1), [key]: undefined });
  const bad = [null, 'text', jackpot(' ', 1, { id: 'a' }), jackpot(7, 1), jackpot('A', '1'), jackpot('A', 1.5), jackpot('A', 0), jackpot('A', -1),
    jackpot('A', 100000000000), jackpot('A', 1, { currency: 'USD' }), jackpot('A', 1, { updatedAt: 'soon' }), jackpot('A', 1, { id: 'Good' }),
    ...['id', 'name', 'amount', 'currency', 'updatedAt'].map(without)];
  const answers = [[null], [{}], [[]], [{ jackpots: null }], [{ jackpots: 'text' }], [list(good), 206], [list(good), 503], [list(), 503],
    [list(...Array.from({ length: 11 }, (_, i) => jackpot('J' + i, 1)))], ...bad.map(row => [list(good, row)])];
  for (const [answer, status = 200] of answers) {
    const mbeya = await page([], list(good));
    mbeya.jackpots = answer;
    mbeya.jackpotStatus = status;
    await mbeya.comeBack(6);
    const name = JSON.stringify([answer, status]);
    assert.deepEqual([mbeya.jackpotRequests.length, mbeya.top(), mbeya.rows()], [2, 'TOP 1 ', ['is-last|is-gold|01|Good|7|TZS']], name);
    if (status === 200) assert.deepEqual([(await page([], answer)).top(), (await page([], answer)).rows()], ['hidden', []], name);
  }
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
