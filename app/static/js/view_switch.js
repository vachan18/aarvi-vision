/**
 * view_switch.js - generic layout switch (presentation only).
 *
 * Markup:
 *   <div data-view-switch data-target="people-grid" data-storage="ai_person_people_view" data-default="grid">
 *     <button type="button" data-view="grid" aria-pressed="true">…</button>
 *     <button type="button" data-view="list" aria-pressed="false">…</button>
 *   </div>
 * Sets class "is-view-<name>" on the target element and remembers the choice
 * in this browser. Used by Manage people (grid/list) and History (timeline/table).
 */
(function () {
  'use strict';

  Array.prototype.forEach.call(document.querySelectorAll('[data-view-switch]'), function (group) {
    var target = document.getElementById(group.getAttribute('data-target'));
    var key = group.getAttribute('data-storage');
    var buttons = group.querySelectorAll('[data-view]');
    if (!target || !buttons.length) return;
    var views = Array.prototype.map.call(buttons, function (b) { return b.getAttribute('data-view'); });

    function apply(view, persist) {
      views.forEach(function (v) { target.classList.toggle('is-view-' + v, v === view); });
      Array.prototype.forEach.call(buttons, function (b) {
        b.setAttribute('aria-pressed', b.getAttribute('data-view') === view ? 'true' : 'false');
      });
      if (persist && key) {
        try { localStorage.setItem(key, view); } catch (e) { /* storage blocked */ }
      }
    }

    var saved = null;
    try { saved = key ? localStorage.getItem(key) : null; } catch (e) { /* ignore */ }
    apply(views.indexOf(saved) !== -1 ? saved : (group.getAttribute('data-default') || views[0]), false);

    Array.prototype.forEach.call(buttons, function (b) {
      b.addEventListener('click', function () { apply(b.getAttribute('data-view'), true); });
    });
  });
})();
