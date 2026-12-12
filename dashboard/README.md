# Dashboard

A live, phone-style dashboard for the vehicle tracker (SAMMY Telematics). One page, no build step.

## Run it

    cd dashboard
    python3 -m http.server 8000

Open http://localhost:8000, tap the gear, enter the API URL and tap **Sign in**.
The page polls `/vehicles/{id}/status` every 3 seconds and `/vehicles/{id}/trips/latest` every minute.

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

- **Phone** (under 1024 px wide): the phone-style app with Home, Live and Trip tabs.
- **Desktop** (1024 px and wider): everything on one screen. A rail on the left, the car, cards and map in the middle,
  and the live gauge and readings on the right. Sheets open as a dialog in the middle.

## Screens

- **Loading:** a 3D car spins on a turntable while the first reading loads, then faces front and drives off down a road. Tap to skip.
- **Home:** the car, fault codes, fuel, four live readings (tap Customize to choose them) and a map.
- **Live:** speed and RPM gauge, coolant, battery, fuel flow and a speed history.
- **Trip Data:** tap the fuel card. Shows the overview and the latest trip.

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

Without an image, the home screen draws line art. To generate a picture of the actual car from its VIN:

    export OPENAI_API_KEY=...
    python3 make_car_image.py <VIN> --color "your paint color"

It saves `cars/<VIN>.png`, which the page picks up on reload. `cars/` is ignored by Git, because the file name is the full VIN.
