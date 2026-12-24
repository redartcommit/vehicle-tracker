// Fault codes are the car's own codes, like P0301. Each gets a plain name, how serious it is, and what to do.

const KNOWN_CODES = {
  P0300: ["Engine is misfiring", "high", "Avoid hard driving and have it checked soon. A misfire can damage the catalytic converter."],
  P0171: [
    "Engine is running lean (too much air, not enough fuel)",
    "med",
    "Often a vacuum leak or a dirty air-flow sensor. Have it checked at the next service.",
  ],
  P0172: [
    "Engine is running rich (too much fuel)",
    "med",
    "Often a leaking injector or a bad sensor. Have it checked at the next service.",
  ],
  P0174: ["Engine is running lean on one side", "med", "Often a vacuum leak. Have it checked at the next service."],
  P0101: ["Air-flow sensor reading is off", "med", "The sensor may be dirty or failing. Have it cleaned or replaced."],
  P0113: ["Intake air temperature sensor fault", "med", "A sensor or wiring problem. Safe to drive; have it checked."],
  P0128: ["Engine isn't warming up properly", "med", "Usually a thermostat stuck open. Fuel economy suffers until it's replaced."],
  P0131: ["Oxygen sensor reading low", "med", "A worn sensor or an exhaust leak. Have it checked."],
  P0135: ["Oxygen sensor heater fault", "med", "The sensor needs replacing. Fuel economy may drop."],
  P0217: ["Engine overheated", "high", "Stop when it's safe and let it cool. Don't drive it until the cooling system is checked."],
  P0325: ["Knock sensor fault", "med", "Have the sensor and wiring checked."],
  P0335: ["Crankshaft position sensor fault", "high", "The engine may stall or not start. Have it checked before relying on the car."],
  P0340: ["Camshaft position sensor fault", "high", "The engine may stall or be hard to start. Have it checked soon."],
  P0401: ["Exhaust gas recirculation flow is low", "med", "Often a clogged EGR valve. Have it cleaned or replaced."],
  P0420: [
    "Catalytic converter isn't cleaning the exhaust well enough",
    "med",
    "Safe to drive for now. Have it inspected; it may fail an emissions test.",
  ],
  P0430: [
    "Catalytic converter isn't cleaning the exhaust well enough (second side)",
    "med",
    "Safe to drive for now. Have it inspected; it may fail an emissions test.",
  ],
  P0440: ["Fuel vapor system fault", "med", "Check that the gas cap is tight. If the code returns, have the system tested."],
  P0442: ["Small fuel vapor leak", "med", "Check that the gas cap clicks shut. If the code returns, have the system tested."],
  P0455: ["Large fuel vapor leak", "med", "Most often a loose or missing gas cap. Tighten it and see if the code clears."],
  P0456: ["Very small fuel vapor leak", "med", "Check the gas cap seal. If the code returns, have the system tested."],
  P0500: ["Vehicle speed sensor fault", "med", "The speedometer or shifting may act up. Have it checked."],
  P0507: ["Idle speed is higher than expected", "med", "Often a vacuum leak or a dirty throttle body. Have it checked."],
  P0562: ["System voltage is low", "med", "The battery or alternator may be failing. Have the charging system tested."],
  P0700: ["Transmission control fault", "high", "The transmission computer logged a problem. Have it read by a shop before long trips."],
};
const CODE_FAMILIES = [
  [/^P0[0-2]/, "Fuel or air system problem"],
  [/^P03/, "Ignition problem or misfire"],
  [/^P04/, "Emissions system problem"],
  [/^P05/, "Speed or idle control problem"],
  [/^P06/, "Engine computer problem"],
  [/^P0[7-9]/, "Transmission problem"],
  [/^P/, "Engine or transmission problem (maker-specific code)"],
  [/^B/, "Body system problem"],
  [/^C/, "Chassis or brake system problem"],
  [/^U/, "Communication problem between the car's computers"],
];
const MISFIRE_ADVICE = KNOWN_CODES.P0300[2];

export function explainFaultCode(code) {
  const cylinderMisfire = /^P030([1-9])$/.exec(code); // P0301 to P0309: the last digit is the cylinder
  if (cylinderMisfire) return { title: `Cylinder ${cylinderMisfire[1]} is misfiring`, severity: "high", advice: MISFIRE_ADVICE };
  if (KNOWN_CODES[code]) {
    const [title, severity, advice] = KNOWN_CODES[code];
    return { title, severity, advice };
  }
  const family = CODE_FAMILIES.find(([pattern]) => pattern.test(code));
  return {
    title: family ? family[1] : "Fault code stored",
    severity: "med",
    advice: "The car's computer stored this code. Have a shop read it and inspect the car.",
  };
}
