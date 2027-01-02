# Doorstep

A property comparison web app built for iPhone and GitHub Pages. Plain HTML, CSS and JavaScript: no build step, no server and no account.

## Publish it

1. Merge this folder into `main`.
2. In the repository, open **Settings > Pages**, choose **Deploy from a branch**, then `main` and `/ (root)`.
3. Open `https://<your-username>.github.io/<repository-name>/doorstep/` in Safari.
4. Tap **Share > Add to Home Screen**.

To run it locally: `python3 -m http.server` in this folder, then open `http://localhost:8000`. Location needs `https` or `localhost`.

## What is real and what is not

| Part | Source |
| --- | --- |
| Homes marked **Sample** | Made up, so the app can be tried. Hide them in Search or More. |
| Your homes | Added by you from a listing, poster or viewing |
| Live listings | Links that open each site's own search. The sites have no public listings feed and restrict scraping, so the app cannot import listings or watch their prices. |
| Postcodes and towns | postcodes.io |
| Nearby places | OpenStreetMap (Overpass API, or Photon when it is busy) |
| Sold prices | HM Land Registry Price Paid Data, England and Wales |
| Map and directions on each home | Google Maps, no key needed |
| Price-pin map | OpenStreetMap, or Google Maps if you add a Maps JavaScript API key in More |
| Poster reading | Tesseract and jsQR, run on the phone |

Energy, council tax and mortgage figures are estimates. Their assumptions are in `trueCost` in `js/logic.js`. Deposit limits and deadlines follow the rules for England.

## Code

| File | Job |
| --- | --- |
| `js/logic.js` | Costs, match score, filters, deposit rules, poster parsing |
| `js/data.js` | Features, steps, documents, sample homes |
| `js/live.js` | Outside data and links to listing sites |
| `js/views.js`, `js/app.js` | Screens, and what happens when you tap |
| `js/store.js` | Saving to this device (IndexedDB), backup and restore |
| `js/map.js`, `js/scan.js` | Pin map, poster reader |

Run the tests with `npm test`.

Libraries in `vendor/`: Leaflet (BSD-2-Clause), Tesseract.js and its English data (Apache-2.0), jsQR (Apache-2.0).
