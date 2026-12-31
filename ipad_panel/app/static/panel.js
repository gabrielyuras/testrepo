/* ES5 only: this must run on very old iOS Safari versions. */
(function () {
  'use strict';
  var POLL_MS = 4000;
  var tiles = document.querySelectorAll('.tile');
  var errorBox = document.getElementById('error');
  var sequence = 0; // drops poll responses that an action has made stale

  function send(method, url, body, done) {
    var xhr = new XMLHttpRequest();
    var finished = false;
    var timer;
    function finish(data) {
      if (finished) { return; }
      finished = true;
      clearTimeout(timer);
      errorBox.style.display = data ? 'none' : 'block';
      done(data);
    }
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) { return; }
      var data = null;
      if (xhr.status === 200) {
        try { data = JSON.parse(xhr.responseText); } catch (e) { data = null; }
      }
      finish(data);
    };
    xhr.open(method, url, true);
    xhr.setRequestHeader('X-Panel', '1');
    if (body) { xhr.setRequestHeader('Content-Type', 'application/json'); }
    timer = setTimeout(function () { finish(null); xhr.abort(); }, 20000);
    xhr.send(body ? JSON.stringify(body) : null);
  }

  function setText(id, text) {
    var node = document.getElementById(id);
    if (node) { node.textContent = text || ''; }
  }

  function div(className, text) {
    var node = document.createElement('div');
    node.className = className;
    if (text) { node.textContent = text; }
    return node;
  }

  function renderHeader(info) {
    if (!info) { return; }
    setText('date', info.date);
    var weather = info.weather;
    if (weather) {
      setText('w-icon', weather.icon);
      setText('w-temp', weather.temperature);
      setText('w-cond', weather.condition);
      setText('w-details', weather.details);
    }
    if (info.sunrise || info.sunset) {
      setText('w-sun', LABELS.sun + ' ↑ ' + (info.sunrise || '–') + '  ↓ ' + (info.sunset || '–'));
    }
    var box = document.getElementById('forecast');
    if (!box || !info.forecast) { return; }
    while (box.firstChild) { box.removeChild(box.firstChild); }
    for (var i = 0; i < info.forecast.length; i++) {
      var f = info.forecast[i];
      var day = div('fday');
      day.appendChild(div('d', f.day));
      day.appendChild(div('i', f.icon));
      var temps = div('t', f.high + ' ');
      var low = document.createElement('span');
      low.textContent = f.low;
      temps.appendChild(low);
      day.appendChild(temps);
      day.appendChild(div('r', f.rain ? '💧 ' + f.rain : ''));
      box.appendChild(day);
    }
  }

  // Each aircraft is a link to its Flightradar24 page; the tile itself opens the map
  function renderFlights(tile, state) {
    tile.setAttribute('data-map', state.map || '');
    var box = tile.querySelector('.planes');
    var key = '';
    for (var k = 0; k < state.flights.length; k++) { key += state.flights[k].callsign + state.flights[k].time; }
    if (box.getAttribute('data-key') === key) { return; }
    box.setAttribute('data-key', key);
    while (box.firstChild) { box.removeChild(box.firstChild); }
    for (var i = 0; i < state.flights.length; i++) {
      var f = state.flights[i];
      var link = document.createElement('a');
      link.className = 'plane';
      link.href = f.url;
      link.target = '_blank';
      link.appendChild(div('cs', '✈ ' + f.callsign));
      link.appendChild(div('meta', f.time + (f.height ? ' · ' + f.height : '')));
      box.appendChild(link);
    }
  }

  function span(className, text) {
    var node = document.createElement('span');
    node.className = className;
    node.textContent = text;
    return node;
  }

  // "20,6 °C – 53 %" with small units, or plain text
  function setState(box, state) {
    var parts = state.parts;
    var key = parts ? parts.value + parts.unit + parts.humidity : state.text;
    if (box.getAttribute('data-key') === key) { return; }
    box.setAttribute('data-key', key);
    while (box.firstChild) { box.removeChild(box.firstChild); }
    if (!parts) { box.textContent = state.text; return; }
    box.appendChild(span('v', parts.value));
    box.appendChild(span('u', parts.unit));
    if (parts.humidity) {
      box.appendChild(span('sep', ' – '));
      box.appendChild(span('h', parts.humidity));
      box.appendChild(span('u', '%'));
    }
  }

  function renderExtras(states) {
    if (states._quote) {
      setText('quote-text', '„' + states._quote.text + '“');
      var quoteBox = document.getElementById('quote-text');
      if (quoteBox) { quoteBox.className = states._quote.text.length > 100 ? 'long' : ''; }
      setText('quote-author', states._quote.author ? '– ' + states._quote.author : '');
      var quoteTile = document.getElementById('quote-text').parentNode;
      quoteTile.className = 'tile short quote' + (states._quote.special ? ' special' : '');
    }
    var cells = document.querySelectorAll('.airing-cell');
    for (var i = 0; i < cells.length; i++) {
      var advice = states['_airing_' + cells[i].id.replace('airing-', '')];
      if (!advice) { continue; }
      cells[i].style.visibility = advice.show ? 'visible' : 'hidden';
      if (advice.show) {
        cells[i].querySelector('.a-title').textContent = advice.title;
        cells[i].querySelector('.a-rooms').textContent = advice.rooms;
        cells[i].querySelector('.a-note').textContent = advice.note;
      }
    }
  }

  function render(states) {
    // The app was updated or restarted: load the new page and files
    if (states._build && states._build !== BUILD) { window.location.reload(true); return; }
    renderHeader(states._header);
    renderExtras(states);
    for (var i = 0; i < tiles.length; i++) {
      var tile = tiles[i];
      var state = states[tile.getAttribute('data-entity')];
      if (!state) { continue; }
      tile.querySelector('.name').textContent = state.name;
      setState(tile.querySelector('.state'), state);
      tile.querySelector('.sub').textContent = state.sub || '';
      if (state.flights) { renderFlights(tile, state); }
      tile.className = tile.getAttribute('data-base') + (state.on ? ' on' : '') + (state.heat ? ' heat' : '') +
        (state.available ? '' : ' off-line');
    }
  }

  function poll() {
    var current = sequence;
    send('GET', '/api/state?t=' + new Date().getTime(), null, function (data) {
      if (data && current === sequence) { render(data); }
      setTimeout(poll, POLL_MS);
    });
  }

  function onTap(event) {
    var node = event.target;
    while (node && node !== this && !node.getAttribute('data-action')) { node = node.parentNode; }
    var action = node && node.getAttribute('data-action');
    var tile = this;
    if (action === 'map') {
      // A tap on an aircraft follows its own link; anywhere else opens the map
      var target = event.target;
      while (target && target !== tile) {
        if (target.tagName === 'A') { return; }
        target = target.parentNode;
      }
      if (tile.getAttribute('data-map')) { window.open(tile.getAttribute('data-map'), '_blank'); }
      return;
    }
    if (!action || tile.className.indexOf('busy') !== -1) { return; }
    var current = ++sequence;
    tile.className += ' busy';
    send('POST', '/api/action', { entity: tile.getAttribute('data-entity'), action: action }, function (data) {
      tile.className = tile.className.replace(' busy', '');
      if (data && current === sequence) { render(data); }
    });
  }

  function tick() {
    var now = new Date();
    var minutes = now.getMinutes();
    setText('clock', now.getHours() + ':' + (minutes < 10 ? '0' : '') + minutes);
  }

  // Rest mode: after DIM.after seconds without a touch everything but the clock and
  // the current weather fades. The first touch only wakes the panel, it presses nothing.
  var dimmer = document.getElementById('dimmer');
  var lastTouch = new Date().getTime();
  var dimmed = '';

  function isNight(now) {
    if (DIM.night_start === null || DIM.night_end === null) { return false; }
    var minutes = now.getHours() * 60 + now.getMinutes();
    if (DIM.night_start <= DIM.night_end) { return minutes >= DIM.night_start && minutes < DIM.night_end; }
    return minutes >= DIM.night_start || minutes < DIM.night_end;
  }

  function setDim(mode) {
    if (mode === dimmed) { return; }
    dimmed = mode;
    var body = document.body;
    body.className = body.className.replace(/ ?dim-(day|night)/g, '') + (mode ? ' dim-' + mode : '');
    var level = mode === 'night' ? DIM.night_level : DIM.level;
    var rest = mode ? String(Math.max(0.05, 1 - level)) : '';
    var parts = document.querySelectorAll('.part, #forecast, #error');
    for (var p = 0; p < parts.length; p++) { parts[p].style.opacity = rest; }
    // At night the clock and weather dim a little too
    var header = document.getElementById('header');
    if (header) { header.style.opacity = mode === 'night' ? String(Math.max(0.3, 1 - level / 2)) : ''; }
    dimmer.style.display = mode ? 'block' : 'none';
  }

  function checkDim() {
    if (!DIM.after) { return; }
    var now = new Date();
    if (now.getTime() - lastTouch >= DIM.after * 1000) { setDim(isNight(now) ? 'night' : 'day'); }
  }

  function wake(event) {
    lastTouch = new Date().getTime();
    if (dimmed) {
      setDim('');
      if (event && event.target === dimmer) { event.preventDefault(); event.stopPropagation(); }
    }
  }

  dimmer.addEventListener('touchstart', wake, false);
  dimmer.addEventListener('click', wake, false);
  document.addEventListener('touchstart', function () { lastTouch = new Date().getTime(); }, false);
  document.addEventListener('click', function () { lastTouch = new Date().getTime(); }, false);
  setInterval(checkDim, 5000);

  for (var i = 0; i < tiles.length; i++) { tiles[i].addEventListener('click', onTap, false); }
  tick();
  setInterval(tick, 5000);
  poll();
}());
