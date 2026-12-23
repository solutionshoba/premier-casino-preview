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

  function node(tag, cls, text) {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    if (text) element.textContent = text;
    return element;
  }

  async function request(path, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT);
    try {
      return await fetch(API + path, { credentials: 'omit', mode: 'cors', signal: controller.signal, ...options });
    } finally {
      clearTimeout(timer);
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
    const block = node('div', 'me_block');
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
    if (!wrapper || !items.length) return; // keep the "No items found." state
    const list = node('div', listClass);
    list.setAttribute('role', 'list');
    items.forEach(item => list.append(build(item)));
    const empty = wrapper.querySelector('.w-dyn-empty');
    if (empty) empty.hidden = true;
    wrapper.prepend(list);
  }

  async function events() {
    const lists = {
      event: document.querySelector('.section-me .me_list-wrapper'),
      soon: document.querySelector('.section-events .events_list-wrapper'),
    };
    if (!lists.event && !lists.soon) return;
    let data;
    try {
      const response = await request('/events?casino=' + encodeURIComponent(config.casino || 'all') +
        '&locale=' + encodeURIComponent(config.lang));
      if (!response.ok) return;
      data = await response.json();
    } catch {
      return; // the CRM is unreachable: the empty state stays
    }
    if (!data || !Array.isArray(data.events)) return;
    // Past items disappear a day after they end, in case the CRM still lists them.
    const cutoff = Date.now() - 24 * 60 * 60 * 1000;
    const current = data.events.filter(item => {
      if (!item || typeof item.title !== 'string') return false;
      const end = new Date(item.endsAt || item.startsAt).getTime();
      return Number.isNaN(end) || end >= cutoff;
    });
    fill(lists.event, current.filter(item => item.kind === 'event'), eventItem, 'me_list');
    fill(lists.soon, current.filter(item => item.kind === 'soon'), soonItem, 'events_list');
  }

  // ---------------------------------------------------------------- contact form
  function contactForm() {
    const form = document.querySelector('form.pc-contact');
    if (!form) return;
    const block = form.parentElement;
    const done = block.querySelector('.w-form-done');
    const fail = block.querySelector('.w-form-fail');
    const status = form.querySelector('.pc-status');
    const button = form.querySelector('button[type=submit]');
    const captchaBox = form.querySelector('.pc-captcha');
    let state = 'idle'; // idle → loading → ready | unavailable; sending
    let widget = null;
    let token = '';

    function say(message, kind) {
      status.textContent = message || '';
      status.dataset.kind = kind || '';
    }

    function unavailable() {
      state = 'unavailable';
      captchaBox.hidden = true;
      button.disabled = true;
      say(t.unavailable, 'error');
    }

    function loadTurnstile() {
      if (window.turnstile) return Promise.resolve(window.turnstile);
      return new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
        script.async = true;
        script.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error('turnstile')));
        script.onerror = () => reject(new Error('turnstile'));
        document.head.append(script);
      });
    }

    async function prepare() {
      if (state !== 'idle') return;
      state = 'loading';
      say(t.loading);
      try {
        const response = await request('/vacancies');
        if (!response.ok) throw new Error('config');
        const data = await response.json();
        const siteKey = data && data.captcha && data.captcha.siteKey;
        if (!siteKey || !(data.capabilities && data.capabilities.contactForm)) throw new Error('contact form off');
        const turnstile = await loadTurnstile();
        widget = turnstile.render(captchaBox, {
          sitekey: siteKey,
          theme: 'dark',
          language: config.lang === 'zh-Hans' ? 'zh-cn' : 'en',
          size: form.clientWidth >= 300 ? 'flexible' : 'compact',
          action: 'contact',
          callback: value => { token = value; if (status.dataset.kind === 'captcha') say(''); },
          'expired-callback': () => { token = ''; },
          'error-callback': () => { token = ''; },
        });
        state = 'ready';
        say('');
      } catch {
        unavailable();
      }
    }

    // Load the captcha only when the visitor opens the form.
    if ('IntersectionObserver' in window) {
      const observer = new IntersectionObserver(entries => {
        if (entries.some(entry => entry.isIntersecting)) { observer.disconnect(); prepare(); }
      });
      observer.observe(form);
    }
    form.addEventListener('focusin', prepare);

    function markFields(fields) {
      form.querySelectorAll('[aria-invalid]').forEach(field => field.removeAttribute('aria-invalid'));
      let first = null;
      for (const name of fields) {
        const field = form.elements.namedItem(name);
        if (field && field.setAttribute) {
          field.setAttribute('aria-invalid', 'true');
          first = first || field;
        }
      }
      if (first) first.focus();
    }

    function localErrors(values) {
      const fields = [];
      if (!values.name || values.name.length > 120) fields.push('name');
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email) || values.email.length > 254) fields.push('email');
      if (!values.message || values.message.length > 5000) fields.push('message');
      return fields;
    }

    function reset() {
      token = '';
      if (widget !== null && window.turnstile) window.turnstile.reset(widget);
    }

    form.addEventListener('submit', async event => {
      event.preventDefault();
      event.stopPropagation();
      if (state === 'sending') return;
      if (state === 'idle' || state === 'loading') { await prepare(); }
      if (state === 'unavailable') return;
      fail.style.display = 'none';
      const field = name => form.elements.namedItem(name);
      const values = {
        name: field('name').value.trim(),
        email: field('email').value.trim(),
        message: field('message').value.trim(),
      };
      const invalid = localErrors(values);
      markFields(invalid);
      if (invalid.length) { say(t.validation, 'error'); return; }
      if (!token) { say(t.captcha, 'captcha'); return; }
      state = 'sending';
      button.disabled = true;
      say(t.sending);
      let response = null;
      let body = null;
      try {
        response = await request('/contact', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            ...values,
            casino: config.casino,
            locale: config.lang,
            pageUrl: location.href,
            captchaToken: token,
            website: field('website').value,
          }),
        });
        body = await response.json().catch(() => null);
      } catch {
        response = null;
      }
      state = 'ready';
      button.disabled = false;
      if (response && response.status === 201 && body && body.ok) {
        say('');
        form.style.display = 'none';
        done.style.display = 'block';
        done.setAttribute('role', 'status');
        done.tabIndex = -1;
        done.focus();
        return;
      }
      reset();
      const code = body && body.error && body.error.code;
      if (code === 'validation') {
        markFields(Object.keys(body.error.fields || {}));
        say(t.validation, 'error');
      } else if (code === 'captcha') {
        say(t.captcha, 'captcha');
      } else if (code === 'rate_limited') {
        say(t.rateLimited, 'error');
      } else if (code === 'unavailable' || code === 'origin') {
        unavailable();
      } else {
        say('');
        fail.style.display = 'block';
        fail.setAttribute('role', 'alert');
      }
    });
  }

  function start() {
    events();
    contactForm();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
})();
