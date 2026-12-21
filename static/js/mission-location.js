// Le point appartient au chantier. La zone de recherche du navigateur
// et le lieu du compte n'interviennent jamais dans ce formulaire.
(function () {
  const form = document.getElementById('mission-form');
  const fields = form.elements;
  const box = form.querySelector('.mission-location');
  const info = box.querySelector('output');
  const find = document.getElementById('mission-find');
  const remove = document.getElementById('mission-remove');
  const map = window.AubeMap && window.AubeMap.map;
  let marker, lookup, fromCity = false;
  function cancelLookup() {
    if (lookup) lookup.abort();
    find.disabled = false;
  }
  function reset() {
    cancelLookup();
    if (marker) marker.remove();
    fields.lat.value = fields.lng.value = info.textContent = '';
    remove.hidden = true;
    fromCity = false;
  }
  function place(lat, lng, label = '', focus = true) {
    if (!Number.isFinite(lat) || !Number.isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) return;
    cancelLookup();
    fields.lat.value = lat.toFixed(5);
    fields.lng.value = lng.toFixed(5);
    info.textContent = (label ? label + ' · ' : '') + fields.lat.value + ', ' + fields.lng.value;
    remove.hidden = false;
    fromCity = !!label;
    if (!map) return;
    if (!marker) {
      marker = new maplibregl.Marker({color: '#c35d0c', draggable: true});
      marker.on('dragend', () => {
        const p = marker.getLngLat().wrap();
        place(p.lat, p.lng, '', false);
      });
    }
    marker.setLngLat([lng, lat]).addTo(map);
    if (focus) map.jumpTo({center: [lng, lat], zoom: label ? 11 : 14});
  }

  remove.addEventListener('click', reset);
  fields.lat.addEventListener('change', () => place(+fields.lat.value, +fields.lng.value));
  ['country', 'city', 'region'].forEach(key => fields[key].addEventListener('input', () => {
    cancelLookup();
    if (fromCity) reset();
  }));
  find.addEventListener('click', async () => {
    const city = fields.city.value.trim();
    if (!city) { fields.city.focus(); return; }
    const q = [city, fields.region.value.trim()].filter(Boolean).join(', ');
    const query = new URLSearchParams({q, country: fields.country.value});
    cancelLookup();
    lookup = new AbortController();
    const signal = lookup.signal;
    find.disabled = true;
    info.textContent = '…';
    try {
      const response = await fetch('/api/geocode?' + query, {signal});
      const data = await response.json();
      if (signal.aborted) return;
      if (!data.found) throw new Error();
      place(data.lat, data.lng, data.label || city);
    } catch (error) {
      if (!signal.aborted) {
        reset();
        info.textContent = box.dataset.error;
      }
    } finally {
      if (!signal.aborted) find.disabled = false;
    }
  });
  if (map) {
    map.getCanvas().style.cursor = 'crosshair';
    map.on('click', event => {
      if (event.originalEvent.target !== map.getCanvas()) return;
      const point = event.lngLat.wrap();
      place(point.lat, point.lng, '', false);
    });
  }
  const point = /^#point=(-?\d+\.\d+),(-?\d+\.\d+)$/.exec(location.hash);
  if (fields.lat.value && fields.lng.value) place(+fields.lat.value, +fields.lng.value);
  else if (point) place(+point[1], +point[2]);
  if (point) history.replaceState(null, '', location.pathname + location.search);
})();
