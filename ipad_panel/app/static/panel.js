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

  function render(states) {
    renderHeader(states._header);
    for (var i = 0; i < tiles.length; i++) {
      var tile = tiles[i];
      var state = states[tile.getAttribute('data-entity')];
      if (!state) { continue; }
      tile.querySelector('.name').textContent = state.name;
      tile.querySelector('.state').textContent = state.text;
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

  for (var i = 0; i < tiles.length; i++) { tiles[i].addEventListener('click', onTap, false); }
  tick();
  setInterval(tick, 5000);
  poll();
}());
