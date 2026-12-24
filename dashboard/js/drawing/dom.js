// Small helpers for changing the page.

import { formatNumber } from "../logic/format.js";

export const $ = (id) => document.getElementById(id);
// Names come from the API: never trust them as HTML.
export const escapeHtml = (text) =>
  String(text ?? "").replace(
    /[&<>"']/g,
    (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character],
  );

// Count a number up or down to its new value.
const COUNTING_MS = 700;
const shownNumbers = new WeakMap();
export function countTo(element, target, decimals = 0) {
  if (target == null || isNaN(target)) {
    element.textContent = "—";
    shownNumbers.delete(element);
    return;
  }
  const start = shownNumbers.get(element) ?? target;
  const startedAt = performance.now();
  shownNumbers.set(element, target);
  if (start === target) {
    element.textContent = formatNumber(target, decimals);
    return;
  }
  const step = (now) => {
    const progress = Math.min(1, (now - startedAt) / COUNTING_MS);
    const eased = 1 - Math.pow(1 - progress, 3);
    element.textContent = formatNumber(start + (target - start) * eased, decimals);
    const stillWanted = shownNumbers.get(element) === target;
    if (progress < 1 && stillWanted) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

const TOAST_MS = 2600;
let toastTimer;
export function showToast(message) {
  $("toast").textContent = message;
  $("toast").classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("on"), TOAST_MS);
}

// Reload the page and come back to the screen you were on. Without the note, a fleet account would land on Fleet Overview.
export function reloadOnThisScreen() {
  try {
    sessionStorage.setItem("vt.back", $("phone").dataset.view || "home");
  } catch {}
  location.reload();
}

// The outline car. It stands in wherever the 3D car can't be drawn.
export const OUTLINE_CAR = `<svg viewBox="0 0 400 150" fill="none" stroke-linecap="round" stroke-linejoin="round">
  <defs><filter id="soft"><feGaussianBlur stdDeviation="3"/></filter></defs>
  <g stroke="#f5f4f1" stroke-width="2.4">
    <path d="M18 104c0-13 8-20 30-24l56-11c26-22 52-31 88-31h46c30 0 56 10 80 31l40 8c18 4 26 10 26 23v6h-32a27 27 0 0 0-54 0H120a27 27 0 0 0-54 0H18z" fill="#221f1b"/>
    <path d="M122 70c20-17 42-24 70-24h44c22 0 42 7 60 23z" fill="#171513" stroke="#9c9890"/><path d="M206 46v24" stroke="#9c9890"/>
    <circle cx="93" cy="110" r="21" fill="#171513"/><circle cx="93" cy="110" r="9" stroke="#feae0f"/><circle cx="325" cy="110" r="21" fill="#171513"/><circle cx="325" cy="110" r="9" stroke="#feae0f"/>
    <path d="M134 92h132" stroke="#716f67"/>
  </g>
  <path d="M356 84l24 4" stroke="#feae0f" stroke-width="9" filter="url(#soft)" opacity=".8"/><path d="M356 84l24 4" stroke="#fff" stroke-width="3"/>
  <path d="M20 96l14-3" stroke="#ee2b35" stroke-width="9" filter="url(#soft)" opacity=".7"/><path d="M20 96l14-3" stroke="#ee2b35" stroke-width="3"/>
</svg>`;
