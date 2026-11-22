/**
 * aarvi_intro_audio.js - Sound design and voice for the AARVI brand intro.
 *
 * Every sound is synthesised with the Web Audio API (no audio files, no
 * network). The spoken tagline uses the browser's speechSynthesis.
 * Browsers only allow audio after a user gesture, so aarvi_intro.js calls
 * enable() either when the page already has user activation (Replay intro)
 * or when the viewer presses the intro's "Turn sound on" button.
 *
 * Cues are fired by the intro's animation timeline, so sound stays in sync
 * even if frames stall.
 */
(function () {
  'use strict';

  var VOICE_TEXT = 'Aarvi. A smarter way to see the world.';

  function create(opts) {
    var volume = Math.max(0, Math.min(1, opts && typeof opts.volume === 'number' ? opts.volume : 0.7));
    var voiceAllowed = !!(opts && opts.voice) && 'speechSynthesis' in window &&
      typeof window.SpeechSynthesisUtterance !== 'undefined';

    var ctx = null, master = null, wet = null, noiseBuf = null;
    var on = false, closed = false, spoke = false, lastTick = 0;

    function build() {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return false;
      ctx = new AC();
      master = ctx.createGain();
      master.gain.value = 0;
      var comp = ctx.createDynamicsCompressor();
      comp.threshold.value = -18;
      comp.ratio.value = 4;
      master.connect(comp);
      comp.connect(ctx.destination);

      // Soft echo send for shimmer and bells.
      var delay = ctx.createDelay(1);
      delay.delayTime.value = 0.23;
      var fb = ctx.createGain();
      fb.gain.value = 0.32;
      var lp = ctx.createBiquadFilter();
      lp.type = 'lowpass';
      lp.frequency.value = 2600;
      wet = ctx.createGain();
      wet.gain.value = 0.35;
      wet.connect(delay);
      delay.connect(lp);
      lp.connect(fb);
      fb.connect(delay);
      lp.connect(master);

      noiseBuf = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
      var data = noiseBuf.getChannelData(0);
      for (var i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
      return true;
    }

    function env(g, start, attack, dur, peak) {
      g.gain.setValueAtTime(0.0001, start);
      g.gain.linearRampToValueAtTime(peak, start + attack);
      g.gain.exponentialRampToValueAtTime(0.0001, start + dur);
    }

    function tone(freq, delay, dur, peak, o) {
      o = o || {};
      var t = ctx.currentTime + delay;
      var osc = ctx.createOscillator();
      osc.type = o.type || 'sine';
      osc.frequency.setValueAtTime(freq, t);
      if (o.to) osc.frequency.exponentialRampToValueAtTime(o.to, t + dur * 0.9);
      if (o.detune) osc.detune.value = o.detune;
      var g = ctx.createGain();
      env(g, t, o.attack || 0.01, dur, peak);
      osc.connect(g);
      g.connect(master);
      if (o.wet) g.connect(wet);
      osc.start(t);
      osc.stop(t + dur + 0.05);
      return g;
    }

    function noise(delay, dur, peak, o) {
      var t = ctx.currentTime + delay;
      var src = ctx.createBufferSource();
      src.buffer = noiseBuf;
      src.loop = true;
      var f = ctx.createBiquadFilter();
      f.type = o.filter || 'bandpass';
      f.Q.value = o.q || 1;
      f.frequency.setValueAtTime(o.from, t);
      if (o.to) f.frequency.exponentialRampToValueAtTime(o.to, t + dur);
      var g = ctx.createGain();
      env(g, t, o.attack || 0.05, dur, peak);
      src.connect(f);
      f.connect(g);
      g.connect(master);
      src.start(t);
      src.stop(t + dur + 0.05);
    }

    function pad(dur) {
      var t = ctx.currentTime;
      var lp = ctx.createBiquadFilter();
      lp.type = 'lowpass';
      lp.frequency.setValueAtTime(300, t);
      lp.frequency.exponentialRampToValueAtTime(1600, t + Math.min(1.4, dur));
      var g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, t);
      g.gain.linearRampToValueAtTime(0.05, t + Math.min(1, dur * 0.4));
      g.gain.setValueAtTime(0.05, t + Math.max(0.1, dur - 0.8));
      g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      lp.connect(g);
      g.connect(master);
      [110, 164.81, 220, 277.18].forEach(function (f, i) {
        var osc = ctx.createOscillator();
        osc.type = 'triangle';
        osc.frequency.value = f;
        osc.detune.value = i % 2 ? 5 : -5;
        osc.connect(lp);
        osc.start(t);
        osc.stop(t + dur + 0.05);
      });
    }

    var CUES = {
      awaken: function () {
        tone(55, 0, 2.0, 0.22, { attack: 0.5 });
        tone(1318.5, 0.02, 1.6, 0.06, { wet: true, attack: 0.005 });
        tone(2637, 0.02, 0.9, 0.018, { wet: true, attack: 0.005 });
      },
      pulse: function () {
        noise(0, 0.8, 0.08, { from: 180, to: 900, q: 0.8, attack: 0.05 });
      },
      form: function () {
        pad(2.8 + 0.8);
        for (var i = 0; i < 12; i++) {
          var f = 2000 + ((i * 7919) % 1800);
          tone(f, 0.1 + i * 0.11, 0.25, 0.012, { wet: true, attack: 0.005 });
        }
      },
      scan: function () {
        noise(0, 1.35, 0.035, { from: 2600, to: 900, q: 6, attack: 0.15 });
        tone(660, 0, 1.35, 0.018, { to: 520, attack: 0.15 });
      },
      dissolve: function () {
        noise(0, 1.05, 0.07, { from: 500, to: 5000, q: 1.5, attack: 0.9 });
        tone(220, 0, 1.0, 0.025, { to: 880, attack: 0.8 });
      },
      reveal: function () {
        tone(55, 0, 1.2, 0.24, { attack: 0.01 });
        [440, 554.37, 659.25, 880, 1318.5].forEach(function (f, i) {
          tone(f, i * 0.015, 2.6, 0.032, { wet: true, attack: 0.008 });
        });
      },
      voice: speak
    };

    function speak() {
      if (!voiceAllowed || spoke) return;
      spoke = true;
      try {
        var synth = window.speechSynthesis;
        synth.cancel();
        var u = new SpeechSynthesisUtterance(VOICE_TEXT);
        u.lang = 'en-US';
        u.rate = 0.92;
        u.pitch = 1.0;
        u.volume = Math.max(0.2, volume);
        synth.speak(u);
      } catch (e) { /* speech unavailable */ }
    }

    // Must run inside a user gesture, or when the page already has activation.
    function enable() {
      if (closed) return false;
      if (!ctx && !build()) return false;
      if (ctx.state === 'suspended' && ctx.resume) ctx.resume();
      on = true;
      master.gain.cancelScheduledValues(ctx.currentTime);
      master.gain.setTargetAtTime(volume, ctx.currentTime, 0.05);
      return true;
    }

    function disable() {
      on = false;
      if (ctx) {
        master.gain.cancelScheduledValues(ctx.currentTime);
        master.gain.setTargetAtTime(0, ctx.currentTime, 0.04);
      }
      if (spoke) { try { window.speechSynthesis.cancel(); } catch (e) { /* ignore */ } }
    }

    function cue(name) {
      if (!on || !ctx || !CUES[name]) return;
      try { CUES[name](); } catch (e) { /* never break the intro over audio */ }
    }

    // Sound switched on mid-sequence: bring in the bed that should be playing.
    function catchUp(t) {
      if (!on || !ctx) return;
      if (t > 0.8 && t < 3.2) { try { pad(3.6 - t + 0.8); } catch (e) { /* ignore */ } }
    }

    function tick() {
      if (!on || !ctx) return;
      var now = ctx.currentTime;
      if (now - lastTick < 0.07) return;
      lastTick = now;
      tone(1760, 0, 0.07, 0.022, { wet: true, attack: 0.004 });
    }

    // fast: user skipped, so silence everything now. Otherwise let tails and voice finish.
    function stop(fast) {
      if (closed) return;
      closed = true;
      if (fast) disable();
      if (ctx) {
        var c = ctx;
        setTimeout(function () { try { c.close(); } catch (e) { /* ignore */ } }, fast ? 300 : 3200);
      }
    }

    return {
      enable: enable,
      disable: disable,
      cue: cue,
      catchUp: catchUp,
      tick: tick,
      stop: stop,
      isOn: function () { return on; }
    };
  }

  window.AarviIntroAudio = { create: create };
})();
