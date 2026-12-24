// Turns a VIN into make, model, year and body style, using NHTSA's free decoder. Remembered per VIN.

import { browserStorage } from "../config.js";

// The first 3 characters name the maker. Used until NHTSA answers.
const MAKES_BY_PREFIX = {
  W1K: "Mercedes-Benz",
  W1N: "Mercedes-Benz",
  WDD: "Mercedes-Benz",
  WDC: "Mercedes-Benz",
  "4JG": "Mercedes-Benz",
  "55S": "Mercedes-Benz",
  WBA: "BMW",
  WBS: "BMW",
  "5UX": "BMW",
  WAU: "Audi",
  WA1: "Audi",
  WP0: "Porsche",
  WP1: "Porsche",
  WVW: "Volkswagen",
  "3VW": "Volkswagen",
  "5YJ": "Tesla",
  "7SA": "Tesla",
  "1FA": "Ford",
  "1FT": "Ford",
  "1FM": "Ford",
  "1G1": "Chevrolet",
  "1GC": "Chevrolet",
  "2T1": "Toyota",
  "4T1": "Toyota",
  JTD: "Toyota",
  "5TD": "Toyota",
  "1HG": "Honda",
  "2HG": "Honda",
  "5FN": "Honda",
  JHM: "Honda",
  "1N4": "Nissan",
  JN1: "Nissan",
  KMH: "Hyundai",
  "5NP": "Hyundai",
  KNA: "Kia",
  "5XY": "Kia",
  JF1: "Subaru",
  "4S3": "Subaru",
  JM1: "Mazda",
  "1C4": "Jeep",
  "1C6": "Ram",
  "2C3": "Dodge",
  SAL: "Land Rover",
  ZFF: "Ferrari",
  ZHW: "Lamborghini",
  YV1: "Volvo",
  "19U": "Acura",
  JTH: "Lexus",
  "2T2": "Lexus",
};

const tidyMakeName = (name) =>
  (name || "")
    .toLowerCase()
    .replace(/\b[a-z]/g, (letter) => letter.toUpperCase())
    .replace(/\bBmw\b/, "BMW")
    .replace(/-benz/i, "-Benz");

export async function decodeVin(vin) {
  const remembered = browserStorage.get("car." + vin, null);
  if (remembered) return remembered;
  const car = { make: MAKES_BY_PREFIX[vin.slice(0, 3)] || "", model: "", family: "", series: "", year: "", body: "" };
  try {
    const response = await fetch(`https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/${vin}?format=json`);
    const decoded = (await response.json()).Results[0];
    car.make = tidyMakeName(decoded.Make) || car.make;
    car.year = decoded.ModelYear || "";
    car.family = decoded.Model || "";
    car.series = decoded.Series || "";
    car.model = car.series || car.family;
    car.body = (decoded.BodyClass || "").split(/[/(]/)[0].trim();
    if (car.model) browserStorage.set("car." + vin, car);
  } catch {}
  return car;
}
