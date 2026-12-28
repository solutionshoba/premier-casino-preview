// All visitors follow the same East Africa Time hour, including after tab suspension.
(() => {
  const stage = document.currentScript.previousElementSibling;
  const hero = stage.closest('.section-home');
  const images = {
    black: ['/assets/premier-home-black-v1-1600.webp', '/assets/premier-home-black-v1-2560.webp', '/assets/premier-home-black-v1-3840.webp'],
    red: ['/assets/premier-home-red-v1-1600.webp', '/assets/premier-home-red-v1-2560.webp', '/assets/premier-home-red-v1-3840.webp'],
    gold: ['/assets/premier-home-gold-v1-1600.webp', '/assets/premier-home-gold-v1-2560.webp', '/assets/premier-home-gold-v1-3840.webp']
  };
  const looks = Object.keys(images);
  const hour = 3600000;
  const lookAt = now => looks[new Date(now + 3 * hour).getUTCHours() % looks.length];
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  let timer, request, warmed;

  function photo(look) {
    const image = new Image();
    const [small, medium, large] = images[look];
    image.alt = '';
    image.fetchPriority = 'high';
    image.sizes = '(orientation: portrait) 110vh, 100vw';
    image.srcset = small + ' 1600w, ' + medium + ' 2560w, ' + large + ' 3840w';
    image.src = small;
    return { look, image };
  }

  function show(look, image) {
    const previous = stage.lastElementChild;
    const frame = document.createElement('div');
    frame.dataset.photo = look;
    frame.append(image);
    stage.append(frame);
    hero.dataset.look = look;
    if (!previous) return;
    if (reduce.matches || !frame.animate) {
      previous.remove();
      return;
    }
    const fade = frame.animate([{opacity: 0}, {opacity: 1}], {duration: 1700, easing: 'ease-in-out'});
    fade.onfinish = () => previous.remove();
  }

  async function sync() {
    clearTimeout(timer);
    if (document.hidden) return;
    const now = Date.now();
    const look = lookAt(now);
    const left = hour - now % hour;
    // Fetch the next photo only in the final 20 seconds of a visible hour.
    const upcoming = lookAt(now + hour);
    if (left <= 20000 && warmed?.look !== upcoming && hero.dataset.look === look)
      warmed = photo(upcoming);
    timer = setTimeout(sync, left > 20000 ? left - 20000 : left);
    if (request?.look === look) return;
    const visible = stage.lastElementChild;
    if (visible?.dataset.photo === look && visible.firstElementChild.naturalWidth) return;
    const pending = warmed?.look === look ? warmed : photo(look);
    warmed = null;
    request = pending;
    if (!hero.dataset.look) hero.dataset.look = look;
    try {
      await pending.image.decode();
      if (request === pending && lookAt(Date.now()) === look)
        show(look, pending.image);
    } catch {
      if (request !== pending) return;
      // A failed download must not replace a visible frame with a blank one.
      if (!stage.childElementCount) {
        const fallback = new Image();
        fallback.alt = '';
        fallback.src = images.black[0];
        show('black', fallback);
      }
      clearTimeout(timer);
      timer = setTimeout(sync, Math.min(60000, hour - Date.now() % hour));
    } finally {
      if (request === pending) request = null;
    }
  }
  document.addEventListener('visibilitychange', sync);
  window.addEventListener('pageshow', sync);
  window.addEventListener('focus', sync);
  sync();
})();
