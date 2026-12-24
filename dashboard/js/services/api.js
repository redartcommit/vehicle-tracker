// Talking to the tracker API.

import { session, settings } from "../config.js";
import { Account } from "./sign_in.js";

// Reading is a plain GET. The admin console also sends changes: change = { method, body }.
export async function callApi(path, change) {
  const token = session.ticket || (await Account.accessToken()); // a ticket from a link, or your sign-in
  const headers = token ? { Authorization: "Bearer " + token } : {};
  const options = change
    ? { method: change.method, headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(change.body) }
    : { headers };
  const response = await fetch(settings.apiUrl.replace(/\/+$/, "") + path, options);
  if (!response.ok) {
    const error = new Error("HTTP " + response.status);
    error.status = response.status;
    error.detail = await response.json().then(
      (answer) => answer.detail,
      () => null,
    );
    throw error;
  }
  return (await response.json()).data;
}
// The address of one vehicle's data: vehiclePath("my-car", "status") is /vehicles/my-car/status
export const vehiclePath = (vehicleId, what) => `/vehicles/${encodeURIComponent(vehicleId)}/${what}`;
