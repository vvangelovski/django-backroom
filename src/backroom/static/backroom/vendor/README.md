# What others wrote

Backroom is under the MIT licence, and so are most of these. Each keeps its own licence, which
is in the file named here. All of them allow use in open source and in closed projects.

In this folder, unmodified from npm:

| Files | From | Licence |
| --- | --- | --- |
| `turbo.js` | `@hotwired/turbo` 8.0.23, `dist/turbo.es2017-umd.js` | MIT, `turbo.LICENSE` |
| `stimulus.js` | `@hotwired/stimulus` 3.2.2, `dist/stimulus.umd.js` | MIT, `stimulus.LICENSE` |
| `trix.js`, `trix.css` | `trix` 2.1.21, `dist/trix.umd.min.js` and `dist/trix.css` | MIT, `trix.LICENSE` |
| `leaflet.js`, `leaflet.css`, `images/` | `leaflet` 1.9.4, `dist/` | BSD-2-Clause, `leaflet.LICENSE` |

Only the source map comments of Trix and Leaflet are removed, because the maps aren't shipped.

Inside those files:

| Part | In | Licence |
| --- | --- | --- |
| DOMPurify 3.5.1 | `trix.js` | Apache-2.0 or MPL-2.0. We use it under Apache-2.0, `dompurify.LICENSE` |
| regenerator-runtime, from Babel | `trix.js` | MIT, `regenerator.LICENSE` |
| Idiomorph | `turbo.js` | 0BSD, `idiomorph.LICENSE` |

Elsewhere in the package:

| Files | From | Licence |
| --- | --- | --- |
| `../app.css` | Made with `tailwindcss` 4.3.5, and has its base styles | MIT, `tailwindcss.LICENSE` |
| `../fonts/` | Golos Text, from `@fontsource-variable/golos-text` | OFL-1.1, `../fonts/OFL.txt` |
| `../../../icons.json` | `lucide-static` 1.96.0, collected by `npm run icons` | ISC and MIT, `../../../icons.LICENSE` |
