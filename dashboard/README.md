# Dashboard

A live fleet dashboard for the vehicle tracker (SAMMY Telematics): a fleet view on a wide screen, a phone-style app on a phone. One page, no build step.

## Run it

    cd dashboard
    python3 -m http.server 8000

Open http://localhost:8000, tap the gear, enter the API URL and tap **Sign in**.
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
signed in for 30 days. The Cognito address and client ID in `index.html` are public values, not secrets.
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

- **Loading:** a 3D car spins on a turntable while the first reading loads, then faces front and drives off down a road. Tap to skip.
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

## Plain language

The dashboard says what a reading means, not only what it is. All of it lives in one place in `index.html`
("Plain words for what the car reports"), so every page agrees:

- **Fault codes:** common codes get a plain name, a severity and what to do ("Cylinder 1 is misfiring (P0301)").
  Codes not in the list fall back to their family ("Transmission problem").
- **Alerts** are worked out from the latest reading: a fault code, engine running hot (230 °F and up), battery not charging
  (under 13.0 V with the engine running), battery low (under 12.0 V with it off), low fuel (under 15%),
  tracker unplugged, and not reporting (no reading for a day).

Nothing is stored for alerts: they describe the latest reading, so they clear by themselves when the reading does.

## Look

Warm charcoal, off-white and one hi-vis yellow (`#feae0f`) kept for the live data, with wide uppercase
headings and small monospace labels. The fonts are Archivo and JetBrains Mono, both open fonts, in `fonts/`.
The built-in 3D car is drawn in code with three.js (loaded from cdnjs and jsDelivr). The map uses Leaflet and OpenStreetMap tiles.

## 3D model of the actual car

The page finds a 3D model of the car by itself. The Sketchfab token lives on the API (`SKETCHFAB_TOKEN`), and the page asks the API
for each download link, so the token never reaches the browser.

1. It reads the VIN from the latest reading and decodes make, model and year (NHTSA).
2. It searches Sketchfab's free downloadable models and scores them: the make must match, then the model counts most, then the closest year. Parts, logos, wrecks and race versions are pushed down.
3. It downloads the best match, keeps it in the browser's cache for that VIN, and shows it on the loading screen. Later visits make no Sketchfab calls.

Under the map, "Try another model" moves to the next best match and "Flip the car around" fixes a model that faces backward.
The credit line there names the model, its author and its license, which Sketchfab's terms require.
Only the make, model and year go to Sketchfab, never the VIN. If the API has no token, or nothing matches, the built-in sedan is shown.

## Car image

The vehicle page shows the 3D car. Where 3D isn't available (no WebGL), it draws line art, or this picture if you make one. To generate a picture of the actual car from its VIN:

    export OPENAI_API_KEY=...
    python3 make_car_image.py <VIN> --color "your paint color"

It saves `cars/<VIN>.png`, which the page picks up on reload. `cars/` is ignored by Git, because the file name is the full VIN.
