import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const sharp = require("sharp");

const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const mastersDir = path.join(projectRoot, "site", "assets", "app", "masters");
const optimizedDir = path.join(projectRoot, "site", "assets", "app", "optimized");
const widths = [640, 960, 1280, 1600];
const formatOptions = {
  avif: { quality: 78, effort: 6 },
  webp: { quality: 88, effort: 6 },
  png: { compressionLevel: 9, adaptiveFiltering: true },
};
// Only the files that the pages use.
const responsive = widths.flatMap((width) => [[width, "avif"], [width, "webp"]]);
const largestPNG = [1600, "png"];
const outputs = {
  "your-garmin.png": [...responsive, largestPNG],
  "install-maps.png": [...responsive, largestPNG],
  "map-selected.png": responsive,
  "maps-done.png": responsive,
  "installing-maps.png": [largestPNG],
};

await fs.mkdir(optimizedDir, { recursive: true });

const requested = process.argv.slice(2);
if (requested.some((name) => !(name in outputs))) throw new Error("Unknown screenshot master");
const selected = requested.length ? requested : Object.keys(outputs);
for (const sourceName of selected) {
  const baseName = path.basename(sourceName, path.extname(sourceName));
  for (const [width, format] of outputs[sourceName]) {
    const resized = sharp(path.join(mastersDir, sourceName)).resize({
      width,
      fit: "inside",
      withoutEnlargement: true,
    });
    await resized.toFormat(format, formatOptions[format]).toFile(path.join(optimizedDir, `${baseName}-${width}.${format}`));
  }
}

console.log(`Optimized ${selected.length} screenshots`);
