// Production only: events and "Soon in …" lists and the contact form, both served by the HR CRM.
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

  // Markup of the Webflow collection templates ("Events <city>" and "Soon in …").
  function eventItem(item) {
    const wrapper = node('div', 'me_list-item');
    wrapper.setAttribute('role', 'listitem');
    const long = item.title.length > 40 || (item.summary || '').length > 120;
    const block = node('div', long ? 'me_block is-long' : 'me_block');
    const head = node('div', 'me_head');
    const icon = node('div', 'me_head-icon');
    const union = node('img');
    union.src = config.unionIcon;
    union.alt = '';
    icon.append(union);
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
    const picture = image(item);
    if (picture) media.append(picture);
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

  function fill(wrapper, items, build, listClass) {
    if (!wrapper || !items.length) return; // the block stays hidden (Webflow's CSS; on Mbeya, "hidden")
    const list = node('div', listClass);
    list.setAttribute('role', 'list');
    items.forEach(item => list.append(build(item)));
    const empty = wrapper.querySelector('.w-dyn-empty');
    if (empty) empty.hidden = true;
    wrapper.prepend(list);
    wrapper.closest('section').hidden = false;
  }

  async function events() {
    const lists = {
      event: document.querySelector('.section-me .me_list-wrapper'),
      soon: document.querySelector('.section-events .events_list-wrapper'),
    };
    if (!lists.event && !lists.soon) return;
    let data;
    try {
      ({ data } = await request('/events?casino=' + encodeURIComponent(config.casino || 'all') +
        '&locale=' + encodeURIComponent(config.lang)));
    } catch {
      return; // the CRM is unreachable: the blocks stay hidden
    }
    if (!data || !Array.isArray(data.events)) return;
    // Same rule as the CRM, for answers from a cache: gone at the end time, or a day after the start.
    const now = Date.now();
    const current = data.events.filter(item => {
      if (!item || typeof item.title !== 'string') return false;
      const end = item.endsAt ? Date.parse(item.endsAt) : Date.parse(item.startsAt) + DAY;
      return Number.isNaN(end) || end >= now;
    });
    fill(lists.event, current.filter(item => item.kind === 'event'), eventItem, 'me_list');
    fill(lists.soon, current.filter(item => item.kind === 'soon'), soonItem, 'events_list');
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
    const field = name => form.elements.namedItem(name);
    const EDITABLE = ['name', 'email', 'message'];
    let state = 'idle'; // idle → loading → ready ⇄ sending | cooldown; off = cannot send
    let widget = null;
    let token = '';
    let submissionId = null; // one per message: a repeated send is stored once

    function say(message, isError) {
      status.dataset.kind = isError ? 'error' : '';
      status.textContent = message || '';
    }

    function to(next) {
      state = next;
      send.disabled = next !== 'ready';
    }

    function switchOff(canRetry) {
      to(canRetry ? 'idle' : 'off');
      token = '';
      if (widget !== null) { window.turnstile.remove(widget); widget = null; }
      say(t.unavailable, true);
      retry.hidden = !canRetry;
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
        if (!data.capabilities.contactForm || !siteKey) { switchOff(false); return; }
        const turnstile = await loadTurnstile();
        widget = turnstile.render(captchaBox, {
          sitekey: siteKey,
          theme: 'dark',
          language: config.lang === 'zh-Hans' ? 'zh-cn' : 'en',
          size: form.clientWidth >= 300 ? 'flexible' : 'compact',
          action: 'contact',
          callback: value => {
            token = value;
            if (status.textContent === t.captcha) say('');
          },
          'expired-callback': () => { token = ''; },
          'error-callback': () => { if (state !== 'sending') switchOff(true); return true; },
        });
        to('ready');
        say('');
      } catch {
        switchOff(true);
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
      const end = Date.now() + seconds * 1000;
      to('cooldown');
      // The shown minute is rounded up, so that it is never too early.
      say(t.rateLimited.replace('{time}', new Intl.DateTimeFormat(config.lang, { hour: 'numeric', minute: '2-digit' })
        .format(end + 59999)), true);
      setTimeout(() => { if (state === 'cooldown') { to('ready'); say(''); } }, seconds * 1000);
    }

    function sent() {
      submissionId = null;
      form.hidden = true;
      done.style.display = 'block';
      done.focus();
    }

    async function submit() {
      const values = Object.fromEntries(EDITABLE.map(name => [name, field(name).value.trim()]));
      const invalid = localErrors(values);
      markFields(invalid);
      if (invalid.length) { say(t.validation, true); return; }
      if (!token) { say(t.captcha, true); return; }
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
        say(t.captcha, true);
      } else if (error.code === 'unavailable') {
        switchOff(true);
      } else {
        say(t.failed, true);
      }
    }

    form.addEventListener('submit', event => {
      event.preventDefault();
      event.stopPropagation();
      if (state === 'ready') submit();
    });
    retry.addEventListener('click', prepare);
    say('');
    form.querySelector('fieldset').disabled = false;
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
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
})();
