// Les repères reçus sont déjà arrondis. Plusieurs missions peuvent donc
// partager un point, quel que soit le zoom.
window.aubeMissionLayer = function (ui) {
  const {map, el, data, labels, prefix, escape: esc} = ui;
  const wrap = el.closest('.map-wrap');
  const toolbar = wrap.querySelector('.map-switch');
  const publish = wrap.querySelector('#map-publish');
  const pilots = new maplibregl.LngLatBounds();
  const missions = new maplibregl.LngLatBounds();
  const groups = new Map();
  const byId = new Map();
  let layer = ui.focus === 'missions' ? 'missions' : 'all';
  let activePopup;
  data.pilots.forEach(p => pilots.extend([p.lng, p.lat]));
  data.missions.forEach(m => {
    const point = [m.lng, m.lat];
    const key = point.join(',');
    if (!groups.has(key)) groups.set(key, {point, items: []});
    groups.get(key).items.push(m);
    missions.extend(point);
    ui.allBounds.extend(point);
  });

  function bounds() {
    return layer === 'missions' ? missions : layer === 'pilots' ? pilots : ui.allBounds;
  }
  function fit() {
    const area = bounds();
    if (!area.isEmpty()) map.fitBounds(area, {padding: 56, maxZoom: 10, duration: ui.reduced ? 0 : 550});
  }
  function select(next, recenter) {
    if (activePopup) activePopup.remove();
    layer = next;
    wrap.dataset.layer = layer;
    const count = (layer === 'missions' ? 0 : data.pilots.length) +
                  (layer === 'pilots' ? 0 : data.missions.length);
    wrap.querySelector('#map-count').textContent = labels.points.replace('{n}', count);
    toolbar.querySelectorAll('button').forEach(btn => {
      btn.setAttribute('aria-pressed', String(layer === btn.dataset.layer));
    });
    if (recenter) {
      ui.stopSpin();
      map.stop();
      if (!ui.center) fit();
    }
  }
  toolbar.querySelectorAll('button').forEach(btn => {
    const key = btn.dataset.layer;
    if (key !== 'all') btn.querySelector('b').textContent = data[key].length;
    btn.addEventListener('click', () => select(key, true));
  });
  toolbar.hidden = false;
  select(layer, false);

  function popupFor(m) {
    const popup = new maplibregl.Popup({offset: 42, maxWidth: '270px'}).setHTML(ui.popup(m));
    ui.weather(popup, m.lat, m.lng);
    return popup;
  }
  function show(popup, point) {
    if (activePopup) activePopup.remove();
    activePopup = popup.setLngLat(point).addTo(map);
  }
  groups.forEach(group => {
    const {point, items} = group;
    const pin = ui.pin('mission', {size: 30});
    pin.classList.add('mission-pin');
    pin.tabIndex = 0;
    pin.setAttribute('role', 'button');
    const title = items.length === 1 ? items[0].title : labels.missions + ' · ' + items.length;
    pin.setAttribute('aria-label', title);
    pin.title = title;
    if (items.length > 1) {
      const badge = document.createElement('b');
      badge.textContent = items.length;
      pin._lift.appendChild(badge);
    }
    new maplibregl.Marker({element: pin, anchor: 'bottom'}).setLngLat(point).addTo(map);
    pin.addEventListener('mouseenter', () => ui.scale(pin, true));
    pin.addEventListener('mouseleave', () => ui.scale(pin, false));
    pin.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pin.click(); }
    });
    pin.addEventListener('click', () => {
      if (items.length === 1) return show(popupFor(items[0]), point);
      const list = items.map(m => '<li><a href="' + prefix + '/missions/' + m.id + '">' +
        (m.is_urgent ? '⚡ ' : '') + esc(m.title) + '</a></li>').join('');
      show(new maplibregl.Popup({offset: 42}).setHTML(ui.head('mission', items.length) +
        '<div class="aube-pop-body"><ul class="aube-pop-list">' + list + '</ul></div>'), point);
    });
    items.forEach(m => byId.set(String(m.id), {m, point, pin}));
  });

  document.querySelectorAll('[data-mission-map]').forEach(btn => {
    const entry = byId.get(btn.dataset.missionMap);
    if (!entry) return;
    btn.hidden = false;
    btn.addEventListener('click', () => {
      const {m, point} = entry;
      ui.stopSpin();
      if (layer === 'pilots') select('missions', false);
      el.scrollIntoView({block: 'center', behavior: ui.reduced ? 'instant' : 'smooth'});
      map.easeTo({center: point, zoom: 11, duration: ui.reduced ? 0 : 500});
      show(popupFor(m), point);
    });
  });

  // Un clic sur le fond ouvre les actions locales. Les boutons, les repères,
  // les aéronefs et la fermeture des fiches gardent leurs propres gestes.
  map.on('click', e => {
    if (e.originalEvent.target !== map.getCanvas() || el.querySelector('.maplibregl-popup')) return;
    if (map.getLayer('aube-adsb') && map.queryRenderedFeatures(e.point, {layers: ['aube-adsb']}).length) return;
    if (map.isPointOnSurface && !map.isPointOnSurface(e.point)) return;
    const point = e.lngLat.wrap();
    const lat = point.lat.toFixed(5), lng = point.lng.toFixed(5);
    const query = '?lat=' + lat + '&lng=' + lng + '&radius_km=50&near_only=1';
    const html = ui.head('area', '50 km') + '<div class="aube-pop-body">' +
      '<div class="aube-pop-muted" dir="ltr">' + lat + ', ' + lng + '</div>' +
      '<div class="map-nearby"><a href="' + prefix + '/pilotes' + query + '">' + esc(ui.pilots) +
      ' →</a><a href="' + prefix + '/missions' + query + '">' + esc(labels.missions) + ' →</a></div>' +
      '<a class="aube-pop-cta" href="' + publish.pathname + '#point=' + lat + ',' + lng +
      '">' + esc(ui.publish) + ' →</a></div>';
    show(new maplibregl.Popup({offset: 6, maxWidth: '270px'}).setHTML(html), point);
  });
  return {bounds, fit, showPilots() { if (layer === 'missions') select('pilots', false); }};
};
