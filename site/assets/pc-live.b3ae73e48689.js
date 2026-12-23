// Production only: jackpots, events and "Soon in …" lists and the contact form, all served by the HR CRM.
// The build adds a JSON config (#pc-live) with the API base, page language, casino and texts.
(() => {
  'use strict';
  const configElement = document.getElementById('pc-live');
  if (!configElement) return;
  const config = JSON.parse(configElement.textContent);
  const API = config.api;
  const CRM = new URL(API).origin;
  const t = config.t;
  const TIMEOUT = 20000;
  const DAY = 24 * 60 * 60 * 1000;
  const STALE = 5 * 60 * 1000;

  function node(tag, cls, text) {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    if (text) element.textContent = text;
    return element;
  }

  // One deadline for the whole answer, body included. Rejects only when no answer arrived; an
  // unreadable or stalled body gives `data: null`. With `isFinal`, the status alone can settle it.
  async function request(path, options = {}, isFinal = () => false) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT);
    try {
      const response = await fetch(API + path, { credentials: 'omit', mode: 'cors', signal: controller.signal, ...options });
      const data = isFinal(response.status) ? null : await response.json().catch(() => null);
      return { ok: response.ok, status: response.status, headers: response.headers, data };
    } finally {
      clearTimeout(timer);
      controller.abort(); // drops a body nobody reads
    }
  }

  // What the CRM has for this page's casino, in the page's language.
  function feed(name) {
    return request('/' + name + '?casino=' + encodeURIComponent(config.casino || 'all') +
      '&locale=' + encodeURIComponent(config.lang));
  }

  // Loads with the page. An open page stays as it is; only a return to the tab after a while loads
  // once more, counted from the last request, whatever came of it.
  function loadAndReturn(load, inUse = () => false) {
    let asked;
    const run = () => { asked = Date.now(); load(); };
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && Date.now() - asked > STALE && !inUse()) run();
    });
    run();
  }

  // Only http(s) links and images; relative image paths belong to the CRM.
  function safeUrl(value, base) {
    if (!value) return null;
    try {
      const url = new URL(value, base);
      return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null;
    } catch {
      return null;
    }
  }

  // Chinese pages open the Chinese version of our own privacy notice.
  function inPageLanguage(notice) {
    const url = new URL(notice);
    const own = url.host === location.host || /^(www\.)?premiercasino\.tz$/.test(url.host);
    if (own && url.pathname === '/privacy' && config.lang === 'zh-Hans') url.pathname = '/zh/privacy';
    return url.href;
  }

  // ---------------------------------------------------------------- jackpots
  const AMOUNT = new Intl.NumberFormat('en-US'); // 8,790,403 in both languages

  function jackpotCard(row, i, rows) {
    const card = node('div', i === rows.length - 1 ? 'jackpot_card is-last' : 'jackpot_card');
    const value = node('div', i ? 'jackpot_value' : 'jackpot_value is-gold');
    value.append(node('div', 'jackpot_value-text', AMOUNT.format(row.amount)), node('div', 'jackpot_value-text', row.currency));
    card.append(node('div', 'jackpot_card-number', String(i + 1).padStart(2, '0')), node('div', 'text-size-large is-jackpot', row.name), value);
    return card;
  }

  const isText = value => typeof value === 'string' && value.trim() !== '';
  const isJackpot = row => row && isText(row.id) && isText(row.name) && Number.isInteger(row.amount) && row.amount >= 1 &&
    row.amount <= 99999999999 && row.currency === 'TZS' && isText(row.updatedAt) && !Number.isNaN(Date.parse(row.updatedAt));

  // No amount is better than a wrong one: only a complete answer changes the block. The build
  // leaves it hidden and empty; an answer without rows hides it again.
  function jackpots() {
    const block = document.querySelector('.jackpot_block');
    if (!block) return;
    const title = document.querySelector('.jackpot_title').querySelector('h3').firstChild; // "TOP 5 "

    loadAndReturn(async () => {
      const { status, data } = await feed('jackpots').catch(() => ({}));
      const rows = status === 200 && data && data.jackpots;
      if (!Array.isArray(rows) || rows.length > 10 || !rows.every(isJackpot)) return;
      if (new Set(rows.map(row => row.id)).size < rows.length) return;
      block.replaceChildren(...rows.map(jackpotCard));
      title.textContent = title.textContent.replace(/\d+/, rows.length);
      block.closest('section').hidden = !rows.length;
    });
  }

  // ---------------------------------------------------------------- events
  const DATE = new Intl.DateTimeFormat(config.lang, {
    day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Africa/Dar_es_Salaam',
  });

  function when(item) {
    const start = new Date(item.startsAt);
    if (Number.isNaN(start.getTime())) return '';
    const end = item.endsAt ? new Date(item.endsAt) : null;
    if (end && !Number.isNaN(end.getTime()) && DATE.format(end) !== DATE.format(start)) {
      return DATE.format(start) + ' – ' + DATE.format(end);
    }
    return DATE.format(start);
  }

  function place(item) {
    return item.casino === 'all' ? t.allLocations : (t.casinos[item.casino] || '');
  }

  function titleWithLink(element, item) {
    const href = safeUrl(item.ctaUrl, location.href);
    if (!href) {
      element.textContent = item.title;
      return element;
    }
    const link = node('a', 'pc-event-link', item.title);
    link.href = href;
    if (new URL(href).origin !== location.origin) {
      link.target = '_blank';
      link.rel = 'noopener';
    }
    element.append(link);
    return element;
  }

  function image(item, cls) {
    const src = safeUrl(item.imageUrl, CRM);
    if (!src) return null;
    const img = node('img', cls);
    img.src = src;
    img.alt = '';
    img.loading = 'lazy';
    return img;
  }

  function brandMark() {
    const mark = node('img');
    mark.src = config.unionIcon;
    mark.alt = '';
    return mark;
  }

  // Markup of the Webflow collection templates ("Events <city>" and "Soon in …").
  function eventItem(item) {
    const wrapper = node('div', 'me_list-item');
    wrapper.setAttribute('role', 'listitem');
    const long = item.title.length > 40 || (item.summary || '').length > 120;
    const block = node('div', long ? 'me_block is-long' : 'me_block');
    const head = node('div', 'me_head');
    const icon = node('div', 'me_head-icon');
    icon.append(brandMark());
    head.append(node('div', 'text-size-regular text-color-blue text-style-allcaps mobile-small', when(item)), icon,
      node('div', 'text-size-regular text-color-blue text-style-allcaps mobile-small', place(item)));
    const title = node('div', 'me_title');
    const subheading = node('div', 'me_subheading');
    subheading.append(node('div', 'text-size-regular', item.summary));
    title.append(titleWithLink(node('h2', 'me_heading'), item), subheading);
    const disclaimer = node('div', 'me_disc');
    disclaimer.append(node('div', 'text-size-xsmall', t.disclaimer));
    const background = node('div', 'me_bg');
    const picture = image(item);
    if (picture) background.append(picture);
    background.append(node('div', 'me_bg-plug'));
    block.append(head, title, disclaimer, background);
    wrapper.append(block);
    return wrapper;
  }

  function soonItem(item) {
    const wrapper = node('div', 'events_list-item');
    wrapper.setAttribute('role', 'listitem');
    const card = node('div', 'event_card');
    const media = node('div', 'event_card-media');
    // No image, or one that does not load: the brand mark in its place (on phones nothing at all).
    const withoutImage = () => {
      media.className = 'event_card-media pc-no-image';
      media.replaceChildren(brandMark());
    };
    const picture = image(item);
    if (picture) {
      picture.onerror = withoutImage;
      media.append(picture);
    } else {
      withoutImage();
    }
    const content = node('div', 'events_card-content');
    const info = node('div', 'events_card-info');
    info.append(node('div', 'text-size-medium text-color-blue', when(item)),
      node('div', 'text-size-medium text-color-blue', place(item)));
    const text = node('div', 'events_card-text');
    text.append(titleWithLink(node('div', 'heading-style-h4'), item), node('div', 'text-size-regular', item.summary));
    content.append(info, text);
    card.append(media, content);
    wrapper.append(card);
    return wrapper;
  }

  function events() {
    const blocks = [
      { kind: 'event', wrapper: document.querySelector('.section-me .me_list-wrapper'), build: eventItem, listClass: 'me_list' },
      { kind: 'soon', wrapper: document.querySelector('.section-events .events_list-wrapper'), build: soonItem, listClass: 'events_list' },
    ].filter(block => block.wrapper);
    if (!blocks.length) return;
    let known = []; // the last good answer
    // Somebody is using a link in the lists: they are left alone.
    const inUse = () => blocks.some(({ wrapper }) => wrapper.contains(document.activeElement));

    loadAndReturn(async () => {
      try {
        const { ok, data } = await feed('events');
        if (ok && data && Array.isArray(data.events)) known = data.events.filter(item => item && typeof item.title === 'string');
      } catch { /* the CRM is unreachable: what is known stays */ }
      if (inUse()) return;
      // Same rule as the CRM: gone at the end time, or a day after the start.
      const now = Date.now();
      const current = known.filter(item => !((item.endsAt ? Date.parse(item.endsAt) : Date.parse(item.startsAt) + DAY) < now));
      for (const { kind, wrapper, build, listClass } of blocks) {
        const items = current.filter(item => item.kind === kind);
        const list = node('div', listClass);
        list.setAttribute('role', 'list');
        list.append(...items.map(build));
        wrapper.querySelectorAll('.w-dyn-empty, .' + listClass).forEach(old => old.remove());
        wrapper.prepend(list);
        wrapper.closest('section').hidden = !items.length;
      }
    }, inUse);
  }

  // ---------------------------------------------------------------- contact form
  function loadTurnstile() {
    if (window.turnstile) return Promise.resolve(window.turnstile);
    return new Promise((resolve, reject) => {
      const script = document.createElement('script');
      const settle = () => {
        clearTimeout(timer);
        if (window.turnstile) { resolve(window.turnstile); return; }
        script.remove(); // the next try loads it again
        reject(new Error('turnstile'));
      };
      const timer = setTimeout(settle, TIMEOUT);
      script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
      script.async = true;
      script.onload = settle;
      script.onerror = settle;
      document.head.append(script);
    });
  }

  // Seconds or an HTTP date; the CRM's own window (10 minutes) when the header is missing.
  function retryAfter(headers) {
    const value = headers.get('Retry-After');
    const seconds = /^\d+$/.test(value || '') ? Number(value) : (Date.parse(value) - Date.now()) / 1000;
    return Math.min(Math.max(Number.isNaN(seconds) ? 600 : seconds, 1), 24 * 3600);
  }

  function contactForm(dialog) {
    const form = dialog.querySelector('form.pc-contact');
    const done = dialog.querySelector('.w-form-done');
    const status = form.querySelector('.pc-status');
    const send = form.querySelector('button[type=submit]');
    const retry = form.querySelector('.pc-retry');
    const captchaBox = form.querySelector('.pc-captcha');
    const fields = form.querySelector('.pc-fields');
    const again = dialog.querySelector('.pc-again');
    const privacy = form.querySelector('.pc-privacy');
    const field = name => form.elements.namedItem(name);
    const EDITABLE = ['name', 'email', 'message'];
    let state = 'idle'; // idle → loading → ready ⇄ sending → sent; back to idle when it fails
    let widget = null;
    let token = '';
    let submissionId = null; // one per message: a repeated send is stored once
    let rejected = false; // the CRM did not accept the last captcha token
    let waitUntil = 0; // end of the CRM's rate limit, whatever happens to the captcha
    let waitTimer;

    function say(message, isError) {
      status.dataset.kind = isError ? 'error' : '';
      status.textContent = message || '';
    }

    const waiting = () => Date.now() < waitUntil;

    function to(next) {
      state = next;
      fields.disabled = next === 'sending'; // what was sent is what the visitor sees
      send.disabled = next !== 'ready' || waiting();
    }

    // Ready to send, or the time from which it is possible again. The minute is rounded up.
    function sayReady() {
      say(waiting() ? t.rateLimited.replace('{time}', new Intl.DateTimeFormat(config.lang, { hour: 'numeric', minute: '2-digit' })
        .format(waitUntil + 59999)) : '', waiting());
    }

    function dropCaptcha() {
      token = '';
      if (widget !== null) { window.turnstile.remove(widget); widget = null; }
    }

    // The fields appear once the form can be used. Hidden fields keep the draft.
    function offer(available) {
      fields.hidden = !available;
      privacy.hidden = !available;
    }

    // "Try again" and reopening the dialog check once more.
    function fail() {
      to('idle');
      dropCaptcha();
      say(t.unavailable, true);
      retry.hidden = false;
    }

    async function prepare() {
      if (state !== 'idle') return;
      to('loading');
      retry.hidden = true;
      say(t.loading);
      try {
        const { data } = await request('/vacancies');
        if (!data || !data.capabilities) throw new Error('config');
        const siteKey = data.captcha && data.captcha.siteKey;
        // Without a privacy notice to show, the form is not offered.
        const notice = safeUrl(data.privacyNotice && data.privacyNotice.url);
        if (!data.capabilities.contactForm || !siteKey || !notice) { offer(false); fail(); return; }
        privacy.href = inPageLanguage(notice);
        const turnstile = await loadTurnstile();
        widget = turnstile.render(captchaBox, {
          sitekey: siteKey,
          theme: 'dark',
          language: config.lang === 'zh-Hans' ? 'zh-cn' : 'en',
          size: form.clientWidth >= 300 ? 'flexible' : 'compact',
          action: 'contact',
          callback: value => {
            token = value;
            if (status.textContent === t.captcha) say(rejected ? t.captchaRejected : '', rejected);
          },
          'expired-callback': () => { token = ''; },
          'error-callback': () => { if (state !== 'sending') fail(); return true; },
        });
        offer(true);
        to('ready');
        sayReady();
      } catch {
        fail();
      }
    }

    function markFields(names) {
      EDITABLE.forEach(name => field(name).removeAttribute('aria-invalid'));
      names.forEach(name => field(name).setAttribute('aria-invalid', 'true'));
      if (names.length) field(names[0]).focus();
    }

    function localErrors(values) {
      return EDITABLE.filter(name => !values[name] || values[name].length > field(name).maxLength ||
        (name === 'email' && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email)));
    }

    function coolDown(seconds) {
      waitUntil = Date.now() + seconds * 1000;
      checkWait();
    }

    function checkWait() {
      clearTimeout(waitTimer);
      if (waiting()) waitTimer = setTimeout(checkWait, waitUntil - Date.now() + 50);
      if (state === 'ready') { to('ready'); sayReady(); }
    }

    function sent() {
      submissionId = null;
      dropCaptcha();
      to('sent');
      form.hidden = true;
      done.style.display = 'block';
      again.hidden = false;
      done.focus();
    }

    // The button that was pressed is gone, so the focus moves on, unless the visitor has moved it.
    async function checkAgain() {
      const pressed = document.activeElement;
      await prepare();
      if ([pressed, document.body].includes(document.activeElement)) (retry.hidden ? field('message') : retry).focus();
    }

    // Name and email stay; the message, its id and the captcha start anew.
    function startAgain() {
      field('message').value = '';
      done.style.display = '';
      again.hidden = true;
      form.hidden = false;
      offer(false);
      to('idle');
      checkAgain();
    }

    async function submit() {
      const values = Object.fromEntries(EDITABLE.map(name => [name, field(name).value.trim()]));
      const invalid = localErrors(values);
      markFields(invalid);
      if (invalid.length) { say(t.validation, true); return; }
      if (!token) { say(t.captcha, true); return; }
      if (waiting()) { to('ready'); sayReady(); return; }
      rejected = false;
      const focused = document.activeElement;
      submissionId = submissionId || crypto.randomUUID();
      to('sending');
      say(t.sending);
      let answer = null;
      try {
        answer = await request('/contact', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            ...values,
            submissionId,
            casino: config.casino,
            locale: config.lang,
            pageUrl: location.origin + location.pathname,
            captchaToken: token,
            website: field('website').value,
          }),
        }, code => code === 201);
      } catch { /* no answer: handled as uncertain below */ }
      if (answer && answer.status === 201) { sent(); return; }

      token = '';
      window.turnstile.reset(widget); // a token works once
      to('ready');
      if (document.activeElement === document.body) focused.focus(); // lost when the fields were locked
      const error = (answer && answer.data && answer.data.error) || {};
      if (!answer || (answer.status >= 500 && !error.code)) {
        say(t.uncertain, true); // the same submissionId makes the next try safe
      } else if (answer.status === 429) {
        coolDown(retryAfter(answer.headers));
      } else if (answer.status === 409) {
        submissionId = null;
        say(t.conflict, true);
      } else if (error.code === 'validation' && EDITABLE.some(name => name in (error.fields || {}))) {
        markFields(EDITABLE.filter(name => name in error.fields));
        say(t.validation, true);
      } else if (error.code === 'captcha') {
        rejected = true;
        say(t.captchaRejected, true);
      } else if (error.code === 'unavailable') {
        fail();
      } else {
        say(t.failed, true);
      }
    }

    form.addEventListener('submit', event => {
      event.preventDefault();
      event.stopPropagation();
      if (state === 'ready') submit();
    });
    retry.addEventListener('click', checkAgain);
    again.addEventListener('click', startAgain);
    say('');
    fields.disabled = false;
    return prepare;
  }

  function contactDialog() {
    const dialog = document.querySelector('.pc-dialog');
    const link = document.querySelector('.pc-contact-link');
    if (!dialog || !link) return;
    const prepare = contactForm(dialog);
    const close = dialog.querySelector('.pc-close');
    const open = () => {
      if (dialog.open) return;
      dialog.showModal(); // keeps focus inside and closes on Escape
      prepare();
    };
    dialog.querySelector('.pc-close-link').remove();
    close.hidden = false;
    close.addEventListener('click', () => dialog.close());
    dialog.querySelector('.pop_bg').addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => link.focus());
    link.addEventListener('click', event => { event.preventDefault(); open(); });
    dialog.classList.add('is-ready');
    if (location.hash === '#' + dialog.id) open(); // clicked before this script was ready
  }

  function start() {
    events();
    contactDialog();
    jackpots();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
})();
