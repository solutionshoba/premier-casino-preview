// When the event lists load and what a return to the tab leaves on the page: runs the real
// overrides/pc-live.js on a minimal stand-in for the Mbeya page.   node --test test_live.mjs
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
  closest(tag) { return this.tag === tag ? this : this.parent.closest(tag); }
  has(selector) { return this.className.split(' ').includes(selector.slice(1)); }
  within(selector) { return Boolean(this.parent) && (this.parent.has(selector) || this.parent.within(selector)); }
  querySelectorAll(selectors) { // classes only: ".a", ".a .b" and ".a, .b"
    const wanted = selectors.split(',').map(selector => selector.trim().split(' ').reverse());
    return this.all().filter(element => wanted.some(([own, outer]) => element.has(own) && (!outer || element.within(outer))));
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
}

const settle = () => new Promise(resolve => setTimeout(resolve, 5));

async function page(answer) {
  const empty = () => new Element('div', 'w-dyn-empty');
  const body = new Element('body', '',
    new Element('section', 'section-me', new Element('div', 'me_list-wrapper w-dyn-list', empty())),
    new Element('section', 'section-events', new Element('div', 'events_list-wrapper w-dyn-list', empty())));
  const state = { answer, now: Date.parse('2027-01-01T12:00:00Z'), requests: 0 };
  const config = { api: 'https://crm.example/api/public/v1', lang: 'en', casino: 'mbeya', t: { casinos: {} } };
  let onVisible;
  const document = {
    body, activeElement: body, readyState: 'complete', hidden: false,
    getElementById: () => ({ textContent: JSON.stringify(config) }),
    createElement: tag => new Element(tag),
    querySelector: selector => body.querySelector(selector),
    addEventListener: (type, listener) => { onVisible = listener; },
  };
  vm.runInNewContext(SCRIPT, {
    document, location: new URL('https://www.premiercasino.tz/mbeya'), URL, Intl, AbortController, setTimeout, clearTimeout,
    Date: class extends Date { static now() { return state.now; } },
    fetch: async () => {
      state.requests += 1;
      if (state.during) state.during();
      if (!state.answer) throw new TypeError('unreachable');
      return { ok: true, status: 200, headers: new Headers(), json: async () => ({ events: state.answer }) };
    },
  });
  await settle();
  return Object.assign(state, {
    document, body,
    titles: () => body.querySelectorAll('.heading-style-h4').map(element => element.textContent),
    lists: () => ['.me_list', '.events_list', '.w-dyn-empty'].map(selector => body.querySelectorAll(selector).length),
    hidden: () => ['.section-me', '.section-events'].map(selector => body.querySelector(selector).hidden),
    comeBack: async minutes => { state.now += minutes * MINUTE; onVisible(); await settle(); },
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
