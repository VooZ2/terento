# App screenshots

Screenshots of the released app, used by the website and the repository README. The shared
image query version is in `scripts/normalize-public-shell.py`.

| Master in `masters/` | Used in |
| --- | --- |
| `install-maps.png` | Home |
| `installing-maps.png` | Home and Download structured data |
| `your-garmin.png` | Download, Guide, repository README |
| `map-selected.png` | Guide, repository README, share image |
| `maps-done.png` | Guide, repository README |
| `manage-maps.png` | Repository README |
| `map-styles-compare.png`, `web-installer-connect.png` | Repository README, 1600 px wide |

Window masters are 2358 × 1575 pixels, sRGB, with transparent rounded corners. Do not edit
their content.

To replace a screenshot:

1. Save the new master with the same name and size.
2. Run `node scripts/optimize-app-images.mjs <file>`. It writes the files that the pages use
   to `optimized/`.
3. If `map-selected.png` changed, run `scripts/build-social-image.py`.
4. Raise the image query version and regenerate the pages.
5. Check the alt texts on the pages and in the README.
