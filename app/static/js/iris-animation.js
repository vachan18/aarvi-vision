(() => {
  'use strict';

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const logo = document.querySelector('.iris-animated-logo');
  if (!logo) return;

  let nextBlink;
  let closeTimer;
  const eye = () => logo;

  function scheduleBlink() {
    if (reducedMotion.matches || document.hidden) return;
    nextBlink = window.setTimeout(() => {
      const svg = eye();
      if (svg) {
        svg.classList.add('blink');
        closeTimer = window.setTimeout(() => svg.classList.remove('blink'), 90);
      }
      scheduleBlink();
    }, 5000 + Math.random() * 3000);
  }

  function reset() {
    window.clearTimeout(nextBlink);
    window.clearTimeout(closeTimer);
    eye()?.classList.remove('blink');
    scheduleBlink();
  }

  logo.addEventListener('load', reset);
  document.addEventListener('visibilitychange', reset);
  reducedMotion.addEventListener?.('change', reset);
  if (logo.contentDocument?.readyState === 'complete') reset();
})();
