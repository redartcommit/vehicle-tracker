# Dashboard

A live fleet dashboard for the vehicle tracker (SAMMY Telematics): a fleet view on a wide screen, a phone-style app on a phone. One page, plain files, no build step.

## Run it

    cd dashboard
    python3 -m http.server 8000

Open http://localhost:8000, tap the gear, enter the API URL and tap **Sign in**.

## Publish it

    cd dashboard
    npx surge .

`CNAME` holds the address it goes to, and `.surgeignore` leaves out the files the page doesn't need.

## How the code is laid out

`index.html` holds the page's structure, `css/app.css` its look, and `js/` its behavior as small modules the browser loads directly.

| Folder | What's in it |
|---|---|
| `js/main.js` | Where the page starts, and where news from the services reaches the pages |
| `js/config.js` | Settings kept in the browser, and the values every part shares |
| `js/pages/` | One file per page: `vehicle`, `overview`, `alerts`, `maintenance`, `fuel` and `admin`. `fleet` holds what the four fleet pages share, and `menu` is the menu, the pop-up sheets and Settings |
| `js/logic/` | What the readings mean: `readings`, `fault_codes`, `alerts` and `tracker_status`. Also `format` (numbers and times) and `model_match` (picks the closest 3D model). Nothing here touches the page or the network |
| `js/services/` | Talks to the outside: `api`, `sign_in`, `live_updates` (the stream from AWS IoT Core), `fleet` (every vehicle's latest reading), `last_known`, `vin_decoder` and `car_model` |
| `js/drawing/` | Puts things on the screen: `car3d` (the 3D car), `live_data` (the rings, gauge and bars), `vehicle_map`, `cards` and `dom` |

In the browser console, `sammy` holds the main parts, e.g. `sammy.showPage("fleet")`.

## Tests

A real browser against a pretend API, covering the paths that matter most: landing on your car, the admin's fleet,
switching cars, a link from Claude, an admin action, and an expired sign-in.

    pip install pytest playwright
    playwright install chromium
    pytest dashboard/tests

## Live updates

Signed in, the page opens one connection to AWS IoT Core (MQTT over WebSockets) and readings are pushed to it the moment
the car sends them. It connects with the same sign-in token the API takes; a gatekeeper Lambda on the AWS side checks it and
lets the page listen only to your own vehicles (`live/<vehicle>`), or to every vehicle for an admin. The menu shows "Live stream on".

Asking the API is the fallback. While the stream is up the page only checks in every 30 seconds. If the stream drops, it goes
back to asking: the open vehicle every 3 seconds (`/vehicles/{id}/status`), the rest of the fleet every 10. It keeps trying to
reconnect by itself. A link from Claude carries a ticket, not a sign-in, so that page always asks on a timer.
The latest trip is read every minute either way.

## Sign in

Sign-in uses Amazon Cognito with the OAuth authorization code flow and PKCE:

1. **Sign in** sends you to Cognito's sign-in page. Your password is typed there, never in this page.
2. Cognito sends you back with a one-time code, and the page trades it for tokens.
3. Every API call carries the access token. Owners see their own vehicles, admins see all of them.

The access token lasts an hour and lives only in memory. A refresh token in this browser's storage keeps you
signed in for 30 days. The Cognito address and client ID in `js/services/sign_in.js` are public values, not secrets.
Cognito only sends people back to the addresses on its app client: the Surge site and `http://localhost:8000/`.

## Open it from Claude

Ask Claude for the dashboard and the MCP tool `get_dashboard_link` answers with a link like

    https://<where this page is hosted>/#api=<API URL>&v=<vehicle>&t=<ticket>

The ticket is a pass for that one vehicle that the API signs and that stops working after 15 minutes.
The page reads it, wipes it from the address bar, and keeps it only for that browser tab. No keys are typed and none live in this page.
The Connection sheet (gear) is where you sign in.

## Layouts

One page, two layouts, switched by screen width:

- **Desktop** (1024 px and wider): laid out like a fleet platform. A menu on the left (Fleet Overview, Vehicle, Alerts,
  Maintenance, Fuel, Latest Trip), and the page beside it. It opens on Fleet Overview.
- **Phone** (under 1024 px wide): the phone-style app. The bottom bar has Fleet, Vehicle, Live, Alerts and More
  (Maintenance, Fuel, Latest trip, Settings). It opens on the vehicle.

The Fleet link shows only for admins and for people with more than one vehicle (the page asks the API's `/me` and `/vehicles`).
With one car, or a link from Claude (which covers one vehicle), the page opens on that vehicle in both layouts.

## Screens

- **Loading:** a 3D car spins on a turntable while the first reading and the car's own 3D model load. When the model is ready the
  built-in car turns into it, then it faces front and drives off down a road. It waits up to 45 seconds for a model. Tap to skip.
- **Fleet Overview:** counts (vehicles, driving, idling, flagged), a searchable vehicle list sorted with moving vehicles first,
  and one map with every vehicle. Markers match the list: green triangle = driving, yellow = idling, gray = parked, hollow = not reporting.
- **Vehicle:** the 3D car from the loading screen, standing on its road (drag sideways to look around it; while the car is driving,
  the road runs under it at the car's speed), its health, fuel, four live readings (tap Customize to choose them) and a map. On desktop the live gauge sits beside it.
- **Live** (phone): speed and RPM gauge, coolant, battery, fuel flow and a speed history.
- **Alerts:** everything that needs attention across the fleet, most serious first, each with what to do about it.
- **Maintenance:** per vehicle: fault codes explained, odometer, battery and engine temperature with a plain verdict, and codes seen earlier that aren't active now.
- **Fuel:** per vehicle: fuel level, fuel being used right now, the last 7 days (distance, driving time, idle time, fuel used, fuel burned idling, mpg)
  and the latest trip. The 7-day numbers come from the API's `/vehicles/{id}/usage` route.
- **Trip Data:** the overview and the latest trip for the open vehicle.
- **Admin** (admins only): invite people, and manage vehicles one at a time: search for a vehicle, set its owner and mileage, and put a tracker in it,
  or use Add to register a new one. Each action is one call to
  the admin API (`/admin/...`), which checks again that you're an admin. New trackers are still provisioned with `scripts/provision_device.py`.

## While the admin page loads

The admin page takes a couple of seconds to answer. The first time, gray bars stand in for the rows of each card. After that, what you saw
last time shows at once and is brought up to date behind the scenes. A small copy of the built-in car turns in the corner until the answer
is in. It is drawn by the same 3D renderer as the main car, so nothing extra is downloaded.

## Last known values

With the engine off, the car's computer stops answering, so a parked reading has a position but no fuel, battery or odometer.
The API fills those in with the last value the car gave and the time it was measured, and the page shows both ("As of 4:12 PM").
As a backstop, and for the VIN, the page also remembers the last value this browser saw.

## Mileage

Most cars from 2021 on report their own odometer, and many older ones don't. For those, an admin enters the number on the dash once,
on the Admin page, and the API adds the miles the tracker drives, measured by GPS. The page marks it as an estimate everywhere it shows.
Entering a new number corrects any drift. A car that reports its own odometer always uses that.

## Tracker status

The car and its tracker are separate: "Parked" is about the car, "Offline" is about the board. The Tracker card says which it is.
All of it is worked out in `js/logic/tracker_status.js`:

- **Not installed.** No tracker is assigned to this car. Its last readings stay, and so do alerts about the car, but not alerts about a tracker.
- **Connection lost, checking…** The engine was running and nothing has arrived for 15 seconds. The page notices this by itself.
- **Offline since …** AWS IoT Core confirmed it, about 45 seconds after the tracker's last contact. The last battery level hints at why.
- **Can't reach the car.** The tracker is fine, but the OBD adapter isn't answering. Location still updates.
- **Online, but not sending readings.** Connected, but probably without a GPS fix.
- **Online,** with the board's own battery: good, low (under 3.5 V) or nearly empty (under 3.3 V). "Plugged in" when it's on USB.

## Plain language

The dashboard says what a reading means, not only what it is. All of it lives in `js/logic/`, so every page agrees:

- **Fault codes:** common codes get a plain name, a severity and what to do ("Cylinder 1 is misfiring (P0301)").
  Codes not in the list fall back to their family ("Transmission problem").
- **Alerts** are worked out from the latest reading: a fault code, engine running hot (230 °F and up), battery not charging
  (under 13.0 V with the engine running), battery low (under 12.0 V with it off), low fuel (under 15%),
  tracker offline, tracker battery low, tracker can't reach the car, and not reporting (no reading for a day, when the API
  doesn't know the tracker's status). A car with no tracker gets none of these tracker alerts.

Nothing is stored for alerts: they describe the latest reading, so they clear by themselves when the reading does.

## Look

Warm charcoal, off-white and one hi-vis yellow (`#feae0f`) kept for the live data, with wide uppercase
headings and small monospace labels. The fonts are Archivo and JetBrains Mono, both open fonts, in `fonts/`.
The 3D scenes are drawn with three.js (loaded from cdnjs and jsDelivr). The map uses Leaflet and OpenStreetMap tiles.

## Loading screen

While the page loads, the car turns on a turntable in a dark photo studio: light panels reflect in the paint and the floor is a
soft mirror. When the first reading is in, the picture dips to black and cuts to a wet city road at night, with a skyline of lit
windows behind it, and the car drives off onto the vehicle page. Tap the screen to skip it.

Everything in both scenes is drawn in code, the skyline included, so the loading screen downloads no pictures or models of its own.

Which car you see: your own car's model when this browser already has it (see the next section). Otherwise the built-in car,
which is drawn in code, and your own model takes its place when it arrives. The built-in car is also the small car shown while
the Admin page loads.

## 3D model of the actual car

The page finds a 3D model of the car by itself. The Sketchfab token lives on the API (`SKETCHFAB_TOKEN`), and the page asks the API
for each download link, so the token never reaches the browser.

1. It reads the VIN from the latest reading and decodes make, model and year (NHTSA).
2. It searches Sketchfab's free downloadable models and scores them: the make must match, then the model counts most, then the closest year. Parts, logos, wrecks and race versions are pushed down.
3. It downloads the best match, keeps it in the browser's cache for that VIN, and shows it on the loading screen. Later visits make no Sketchfab calls.

Under the map, "Try another model" moves to the next best match and "Flip the car around" shows the car from its other end:
the car and its road turn together, so on the loading screen and on the page it still drives nose-first (flipped, it drives away from you).
Both reload the page and bring you back to the screen you were on.
The credit line there names the model, its author and its license, which Sketchfab's terms require.
Only the make, model and year go to Sketchfab, never the VIN. If the API has no token, or nothing matches, the built-in car is shown.
Where the browser can't draw 3D at all, an outline car is shown instead.
