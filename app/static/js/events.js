/**
 * Server-Sent Events (SSE) Client Listener ([D2] Issue #43).
 *
 * Connects to /api/events, automatically reconnects with backoff,
 * and broadcasts real-time system and database updates to page components.
 */
(function () {
  'use strict';

  var evtSource = null;
  var reconnectDelay = 2000;
  var maxReconnectDelay = 30000;

  function connectSSE() {
    if (typeof EventSource === 'undefined') {
      console.warn('EventSource is not supported by this browser.');
      return;
    }

    try {
      evtSource = new EventSource('/api/events');

      evtSource.addEventListener('connected', function (e) {
        reconnectDelay = 2000;
        console.debug('SSE Connected:', e.data);
      });

      evtSource.addEventListener('system_status', function (e) {
        try {
          var payload = JSON.parse(e.data);
          window.dispatchEvent(new CustomEvent('sse:system_status', { detail: payload }));
        } catch (err) {}
      });

      evtSource.addEventListener('database_updated', function (e) {
        try {
          var payload = JSON.parse(e.data);
          window.dispatchEvent(new CustomEvent('sse:database_updated', { detail: payload }));
          // If on manage page, refresh persons table automatically
          if (typeof window.refreshPersonsTable === 'function') {
            window.refreshPersonsTable();
          }
        } catch (err) {}
      });

      evtSource.addEventListener('person_created', function (e) {
        try {
          var payload = JSON.parse(e.data);
          window.dispatchEvent(new CustomEvent('sse:person_created', { detail: payload }));
        } catch (err) {}
      });

      evtSource.addEventListener('alert', function (e) {
        try {
          var payload = JSON.parse(e.data);
          window.dispatchEvent(new CustomEvent('sse:alert', { detail: payload }));
        } catch (err) {}
      });

      evtSource.onerror = function () {
        if (evtSource) {
          evtSource.close();
          evtSource = null;
        }
        // Automatic exponential backoff reconnect
        setTimeout(connectSSE, reconnectDelay);
        reconnectDelay = Math.min(reconnectDelay * 1.5, maxReconnectDelay);
      };
    } catch (err) {
      setTimeout(connectSSE, reconnectDelay);
      reconnectDelay = Math.min(reconnectDelay * 1.5, maxReconnectDelay);
    }
  }

  // Auto-connect on page load
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', connectSSE);
  } else {
    connectSSE();
  }

  function closeSSE() {
    if (evtSource) {
      evtSource.close();
      evtSource = null;
    }
  }

  window.addEventListener('pagehide', closeSSE);
  window.addEventListener('beforeunload', closeSSE);

  window.AppEvents = {
    getConnectionStatus: function () {
      return evtSource && evtSource.readyState === EventSource.OPEN;
    },
    disconnect: closeSSE
  };
})();

