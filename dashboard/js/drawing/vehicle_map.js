// The map on the vehicle page, with one pin for the open vehicle.

import { $ } from "./dom.js";

const GLIDE_MS = 2500;
const STREET_ZOOM = 15;

let map, pin;
let latestGlide = 0;

function buildMap(position) {
  map = L.map("map", {
    zoomControl: false,
    dragging: false,
    scrollWheelZoom: false,
    doubleClickZoom: false,
    touchZoom: false,
    keyboard: false,
  }).setView(position, STREET_ZOOM);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap" }).addTo(map);
  pin = L.marker(position, {
    icon: L.divIcon({ className: "", html: '<div class="pin"></div>', iconSize: [16, 16], iconAnchor: [8, 8] }),
  }).addTo(map);
}

// Slide the pin from its old spot to the new one, with the map following, so the car moves instead of jumping.
function glide(from, to) {
  const thisGlide = ++latestGlide;
  const startedAt = performance.now();
  const step = (now) => {
    if (thisGlide !== latestGlide) return; // a newer position arrived: that glide takes over
    const progress = Math.min(1, (now - startedAt) / GLIDE_MS);
    const eased = progress * (2 - progress);
    const position = L.latLng(from.lat + (to.lat - from.lat) * eased, from.lng + (to.lng - from.lng) * eased);
    pin.setLatLng(position);
    map.setView(position, map.getZoom(), { animate: false });
    if (progress < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function jumpTo(position) {
  latestGlide++;
  pin.setLatLng(position);
  map.setView(position, map.getZoom(), { animate: false });
}

export function showOnMap(latitude, longitude) {
  if (latitude == null || longitude == null) return;
  const isDifferentVehicle = $("map").classList.contains("nowhere");
  $("map").classList.remove("nowhere");
  const onApple = /iPhone|iPad|Macintosh/.test(navigator.userAgent);
  $("mapLink").href = onApple
    ? `https://maps.apple.com/?q=${latitude},${longitude}`
    : `https://www.google.com/maps?q=${latitude},${longitude}`;
  if (!window.L) return;
  if (!map) buildMap([latitude, longitude]);
  else if (isDifferentVehicle) jumpTo([latitude, longitude]);
  else glide(pin.getLatLng(), L.latLng(latitude, longitude));
}
// No pin until the vehicle that was just opened reports where it is.
export function clearMap() {
  $("map").classList.add("nowhere");
  $("mapLink").removeAttribute("href");
}
// Its box changed size, or came back on screen.
export function resizeMap() {
  if (map) map.invalidateSize();
}
