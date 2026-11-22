/*
 * Applies saved display preferences before first paint, so the React app never
 * flashes the wrong theme or text size. Uses the same localStorage keys and
 * attribute values as the classic pages (app/static/js/theme.js), so a choice
 * made on either interface applies to both.
 */
(function () {
  var root = document.documentElement;
  function read(key) {
    try {
      return localStorage.getItem(key);
    } catch (e) {
      return null;
    }
  }
  var theme = read('theme-preference');
  if (theme === 'system') {
    theme =
      window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
  }
  root.setAttribute('data-theme', theme === 'light' ? 'light' : 'dark');

  var prefs = [
    ['ai_person_text_size', 'data-text-size', ['large', 'larger']],
    ['ai_person_contrast', 'data-contrast', ['high']],
    ['ai_person_motion', 'data-motion', ['reduce']],
  ];
  for (var i = 0; i < prefs.length; i++) {
    var value = read(prefs[i][0]);
    if (prefs[i][2].indexOf(value) !== -1) root.setAttribute(prefs[i][1], value);
  }
  if (read('ai_person_sidebar_collapsed') === 'true') root.setAttribute('data-sidebar', 'collapsed');
})();
