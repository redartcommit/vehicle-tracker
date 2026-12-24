// Numbers and times, written the way people read them.

export const formatNumber = (value, decimals = 0) =>
  value == null || isNaN(value)
    ? "—"
    : Number(value).toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
export const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;
export const celsiusToFahrenheit = (celsius) => (celsius * 9) / 5 + 32;

export const ageInSeconds = (reading) => (Date.now() - new Date(reading.time).getTime()) / 1000;
export function timeAgo(seconds) {
  if (seconds < 60) return "just now";
  if (seconds < 3600) return Math.round(seconds / 60) + " min ago";
  if (seconds < 86400) return Math.round(seconds / 3600) + " hr ago";
  return Math.round(seconds / 86400) + " days ago";
}
export const dateAndTime = (time) =>
  new Date(time).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
export const timeOfDay = (time) => new Date(time).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
// As short as it can be: "2:51 PM" today, "Dec 19, 2:51 PM" before that.
export const shortTime = (time) => (new Date(time).toDateString() === new Date().toDateString() ? timeOfDay(time) : dateAndTime(time));
