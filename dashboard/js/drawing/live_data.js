// The vehicle page's instruments: the four rings, the big gauge, the bars, the speed history and the moving road.

import { METRICS, metricFraction } from "../logic/readings.js";
import { $, countTo } from "./dom.js";

// ---------- The four rings under "Live Data" ----------
const RING_LENGTH = 2 * Math.PI * 42;
const RING_ARC = RING_LENGTH * 0.75; // they show 270 degrees

export function buildTiles(metricNames) {
  $("tiles").innerHTML = metricNames
    .map(
      (name) => `<div class="tile" data-k="${name}"><div class="ring">
    <svg viewBox="0 0 100 100"><circle class="track" cx="50" cy="50" r="42" stroke-dasharray="${RING_ARC} ${RING_LENGTH}"/>
    <circle class="val" cx="50" cy="50" r="42" stroke-dasharray="${RING_ARC} ${RING_LENGTH}" stroke-dashoffset="${RING_ARC}"/></svg>
    <div class="n num">—</div></div><small>${METRICS[name].label}<em>${METRICS[name].unit}</em></small></div>`,
    )
    .join("");
}
// valueOf gives each metric's value, or null to show a dash.
export function showTiles(valueOf) {
  document.querySelectorAll("#tiles .tile").forEach((tile) => {
    const name = tile.dataset.k;
    const value = valueOf(name);
    tile.querySelector(".val").style.strokeDashoffset = RING_ARC * (1 - metricFraction(name, value));
    countTo(tile.querySelector(".n"), value, METRICS[name].decimals);
  });
}

// ---------- The big gauge: speed outside, rpm inside ----------
const CENTER = 150;
const GAUGE_START = -125; // degrees, 0 = up
const GAUGE_END = 125;
const SPEED_RADIUS = 128;
const RPM_RADIUS = 108;
const REDLINE_DEGREES = 36;
const arcLength = (radius) => 2 * Math.PI * radius * ((GAUGE_END - GAUGE_START) / 360);

const toRadians = (degrees) => (degrees * Math.PI) / 180;

function arcPath(radius, startDegrees, endDegrees) {
  const pointAt = (degrees) => [CENTER + radius * Math.sin(toRadians(degrees)), CENTER - radius * Math.cos(toRadians(degrees))];
  const [startX, startY] = pointAt(startDegrees);
  const [endX, endY] = pointAt(endDegrees);
  const isLargeArc = endDegrees - startDegrees > 180 ? 1 : 0;
  return `M${startX} ${startY}A${radius} ${radius} 0 ${isLargeArc} 1 ${endX} ${endY}`;
}

function gaugeTicks() {
  let ticks = "";
  for (let i = 0; i <= 24; i++) {
    const angle = toRadians(GAUGE_START + ((GAUGE_END - GAUGE_START) * i) / 24);
    const isBig = i % 4 === 0;
    const inner = isBig ? 140 : 143;
    const outer = 148;
    ticks += `<line x1="${CENTER + inner * Math.sin(angle)}" y1="${CENTER - inner * Math.cos(angle)}" x2="${CENTER + outer * Math.sin(angle)}" y2="${CENTER - outer * Math.cos(angle)}" stroke="${isBig ? "#9c9890" : "#403d37"}" stroke-width="${isBig ? 2 : 1.5}"/>`;
    if (isBig)
      ticks += `<text x="${CENTER + 160 * Math.sin(angle)}" y="${CENTER + 4 - 160 * Math.cos(angle)}" fill="#9c9890" font-size="9.5" font-family="JetBrains Mono, ui-monospace, monospace" text-anchor="middle">${i * 5}</text>`;
  }
  return ticks;
}

export function buildGauge() {
  const speedArc = arcPath(SPEED_RADIUS, GAUGE_START, GAUGE_END);
  const rpmArc = arcPath(RPM_RADIUS, GAUGE_START, GAUGE_END);
  const redline = arcPath(RPM_RADIUS, GAUGE_END - REDLINE_DEGREES, GAUGE_END);
  const speedLength = arcLength(SPEED_RADIUS);
  const rpmLength = arcLength(RPM_RADIUS);
  $("gaugeSvg").innerHTML = `${gaugeTicks()}
    <path d="${speedArc}" stroke="#403d37" stroke-width="14" fill="none"/>
    <path id="arcSpeed" d="${speedArc}" stroke="#feae0f" stroke-width="14" fill="none" stroke-dasharray="${speedLength}" stroke-dashoffset="${speedLength}"/>
    <path d="${rpmArc}" stroke="#2b2723" stroke-width="5" fill="none"/>
    <path d="${redline}" stroke="#ee2b35" stroke-width="5" fill="none" opacity=".7"/>
    <path id="arcRpm" d="${rpmArc}" stroke="#f5f4f1" stroke-width="5" fill="none" stroke-dasharray="${rpmLength}" stroke-dashoffset="${rpmLength}"/>`;
}
export function showGauge(speed, rpm) {
  countTo($("gSpeed"), speed, 0);
  countTo($("gRpm"), rpm, 0);
  $("arcSpeed").style.strokeDashoffset = arcLength(SPEED_RADIUS) * (1 - metricFraction("speed", speed));
  $("arcRpm").style.strokeDashoffset = arcLength(RPM_RADIUS) * (1 - metricFraction("rpm", rpm));
}

// ---------- The bars under the gauge ----------
export function buildStats() {
  $("stats").innerHTML = ["coolant", "battery", "fuelRate", "fuel"]
    .map(
      (name) =>
        `<div class="stat" data-k="${name}"><small>${METRICS[name].label}</small><b><span class="num v">—</span><em>${METRICS[name].unit}</em></b><i class="lvl"></i></div>`,
    )
    .join("");
}
export function showStats(valueOf) {
  document.querySelectorAll("#stats .stat").forEach((stat) => {
    const name = stat.dataset.k;
    const value = valueOf(name);
    countTo(stat.querySelector(".v"), value, METRICS[name].decimals);
    stat.querySelector(".lvl").style.width = metricFraction(name, value) * 100 + "%";
  });
}

// ---------- Speed, recent readings ----------
export function drawSpeedHistory(speeds) {
  const count = speeds.length;
  $("sparkNote").textContent = count + (count === 1 ? " reading" : " readings");
  if (count < 2) {
    $("spark").innerHTML = `<text x="150" y="36" fill="#9c9890" font-size="11" text-anchor="middle">Fills in as new readings arrive</text>`;
    return;
  }
  const topSpeed = Math.max(20, ...speeds);
  const points = speeds.map((speed, i) => [(i / (count - 1)) * 300, 60 - (speed / topSpeed) * 54]);
  const line = points.map(([x, y], i) => (i ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1)).join("");
  $("spark").innerHTML =
    `<path d="${line}L300 64L0 64Z" fill="#feae0f" opacity=".14"/><path d="${line}" fill="none" stroke="#feae0f" stroke-width="2.5" stroke-linejoin="round"/>`;
}

// ---------- The road under the car ----------
export function buildRoad() {
  $("road").innerHTML = Array.from(
    { length: 9 },
    (_, i) => `<i style="top:${8 + i * 16}px;animation-delay:${-(i * 0.37) % 3}s;width:${30 + ((i * 17) % 34)}%"></i>`,
  ).join("");
}
