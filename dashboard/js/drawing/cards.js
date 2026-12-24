// The pieces of HTML that several pages share.

import { escapeHtml } from "./dom.js";

// "Fuel level ...... 63%". note is a smaller line under the value.
export const detailRow = (label, value, note = "") =>
  `<div class="kv"><span>${label}</span><b class="num">${value}${note ? `<small>${escapeHtml(note)}</small>` : ""}</b></div>`;

export const alertRow = (alert, tag = "div", attributes = "", footer = "") =>
  `<${tag} class="arow ${alert.severity}"${attributes}><span class="tri"></span><span class="grow"><b>${escapeHtml(alert.title)}</b><p>${escapeHtml(alert.detail)}</p>${footer}</span></${tag}>`;

export const pill = (text, style = "") => `<span class="pill${style ? " " + style : ""}">${text}</span>`;

export const vehicleCardHeader = (row, pillHtml) =>
  `<div class="row"><span class="mk ${row.state.kind}"></span><h3 class="grow">${escapeHtml(row.id)}<small>${escapeHtml(row.modelName || row.state.text)}</small></h3>${pillHtml}</div>`;

export const noReadingsCard = (row) =>
  `<div class="vcard">${vehicleCardHeader(row, pill("No data", "dim"))}<p class="note" style="padding-bottom:10px">This vehicle hasn't sent a reading yet.</p></div>`;

export const openVehicleLink = (row) => `<div class="kv"><button class="link" data-id="${escapeHtml(row.id)}">Open vehicle</button></div>`;

export const emptyMessage = (text) => `<div class="empty">${text}</div>`;
