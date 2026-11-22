/**
 * Server-Sent Events (SSE) client ([D2] Issue #43, hardened in [I1] Issue #84).
 *
 * Load this script only on pages that use live events. Each open stream holds
 * a server worker thread, so the browser keeps ONE connection for all tabs:
 *
 *  - Tabs elect a leader with the Web Locks API. The tab holding the
 *    'iris-sse-leader' lock opens the only EventSource. When it closes or
 *    crashes, the browser releases the lock and a waiting tab takes over.
 *  - The leader re-sends every event on BroadcastChannel('iris-sse').
 *  - Every tab dispatches `sse:<type>` CustomEvents on window and calls
 *    handlers registered with AppEvents.on(type, fn).
 *
 * Without Web Locks or BroadcastChannel the tab connects on its own; the
 * server's subscriber cap still protects the worker.
 */
(function () {
  'use strict';

  var EVENT_TYPES = ['system_status', 'database_updated', 'person_created', 'alert'];
  var LOCK_NAME = 'iris-sse-leader';
  var CHANNEL_NAME = 'iris-sse';
  var MIN_BACKOFF = 5000;
  var MAX_BACKOFF = 60000;

  var evtSource = null;
  var channel = null;
  var reconnectTimer = null;
  var backoff = MIN_BACKOFF;
  var isLeader = false;
  var stopped = false;
  var releaseLeadership = null;
  var handlers = {};

  function deliver(type, payload) {
    window.dispatchEvent(new CustomEvent('sse:' + type, { detail: payload }));
    (handlers[type] || []).slice().forEach(function (fn) {
      try { fn(payload); } catch (err) { console.error(err); }
    });
  }

  function scheduleReconnect() {
    if (stopped || reconnectTimer) return;
    // Exponential backoff with jitter so many clients don't retry together.
    var delay = backoff / 2 + Math.random() * (backoff / 2);
    backoff = Math.min(backoff * 2, MAX_BACKOFF);
    reconnectTimer = setTimeout(function () {
      reconnectTimer = null;
      openSource();
    }, delay);
  }

  function openSource() {
    if (stopped || evtSource) return;
    try {
      evtSource = new EventSource('/api/events');
    } catch (err) {
      evtSource = null;
      scheduleReconnect();
      return;
    }

    evtSource.addEventListener('connected', function () {
      backoff = MIN_BACKOFF;
    });

    EVENT_TYPES.forEach(function (type) {
      evtSource.addEventListener(type, function (e) {
        var payload;
        try { payload = JSON.parse(e.data); } catch (err) { return; }
        deliver(type, payload);
        if (channel) channel.postMessage({ type: type, payload: payload });
      });
    });

    evtSource.onerror = function () {
      // CONNECTING: the stream ended normally (lifetime limit) or dropped;
      // the browser reconnects by itself after the server's `retry:` delay.
      // CLOSED: the server refused (e.g. 503 at the subscriber cap); back off.
      if (evtSource && evtSource.readyState === EventSource.CLOSED) {
        evtSource = null;
        scheduleReconnect();
      }
    };
  }

  function closeSSE() {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (evtSource) {
      evtSource.close();
      evtSource = null;
    }
  }

  function stop() {
    stopped = true;
    closeSSE();
    if (releaseLeadership) {
      releaseLeadership();
      releaseLeadership = null;
    }
    isLeader = false;
  }

  function start() {
    if (typeof EventSource === 'undefined') {
      console.warn('EventSource is not supported by this browser.');
      return;
    }

    var canShare = typeof BroadcastChannel !== 'undefined' &&
      navigator.locks && typeof navigator.locks.request === 'function';

    if (!canShare) {
      openSource();
      return;
    }

    channel = new BroadcastChannel(CHANNEL_NAME);
    channel.onmessage = function (e) {
      var msg = e.data || {};
      if (!isLeader && EVENT_TYPES.indexOf(msg.type) !== -1) deliver(msg.type, msg.payload);
    };

    // Waits until this tab gets the lock; holds it until the page goes away.
    navigator.locks.request(LOCK_NAME, function () {
      if (stopped) return undefined;
      isLeader = true;
      openSource();
      return new Promise(function (resolve) { releaseLeadership = resolve; });
    }).catch(function () {
      if (!stopped) openSource();
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }

  window.addEventListener('pagehide', closeSSE);
  window.addEventListener('beforeunload', closeSSE);
  // Coming back from the back/forward cache: reconnect if this tab leads.
  window.addEventListener('pageshow', function (e) {
    if (e.persisted && !stopped && (isLeader || !channel)) openSource();
  });

  window.AppEvents = {
    on: function (type, fn) {
      (handlers[type] = handlers[type] || []).push(fn);
      return function off() {
        handlers[type] = (handlers[type] || []).filter(function (h) { return h !== fn; });
      };
    },
    isLeader: function () { return isLeader; },
    getConnectionStatus: function () {
      return !!(evtSource && evtSource.readyState === EventSource.OPEN);
    },
    disconnect: stop
  };
})();
