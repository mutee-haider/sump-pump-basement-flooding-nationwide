# floodedbasementsumppump.us — MH Restoration

Static HTML/CSS/JavaScript website scaffold. No Astro or build step.

## Scope
- One niche: flooded basement sump pump cleanup and related water damage restoration.
- **No sump pump repair, installation, replacement or plumbing.**
- Nationwide services hub and **20** separate service pages.
- Nationwide locations hub, **50** state folders, sample counties/cities/boroughs.
- No service-by-city, ZIP-code, neighborhood or metro-area pages.
- Clean nested URLs are implemented using folder `index.html` files.

## Launch safeguards
**Every generated page is currently `noindex,follow`** because the content, local coverage and business contact information have not been verified. The XML sitemap intentionally lists no draft URLs. Remove noindex only from individually reviewed and approved pages, then build a proper sitemap. Avoid fabricated credentials, addresses, service coverage, emergency availability, customer testimonials or local job photos.

## Deployment
Connect the repository root to Cloudflare Pages with **no framework preset**. Build command: leave blank. Build output directory: root `/` (or deploy repo content as static assets).

## Shared assets
`css/style.css` styles every page. `js/main.js` handles the mobile nav. `images/README.md` holds the image-library plan; no images have yet been created or uploaded.

## URLs
- `/services/`; `/services/<service-slug>/`
- `/locations/`; `/locations/<state>/`; `/locations/<state>/<city-or-county>/`
- `/locations/new-york/new-york-city/brooklyn/`

## Root page exception
The requested company/legal pages are named `about-us.html`, `contact.html`, etc. as specified. Later they may be converted to folder `index.html` paths for fully consistent trailing-slash URLs.
