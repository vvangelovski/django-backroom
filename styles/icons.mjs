// Copies the icons below from Lucide into the package, as one file.
// To add one, put its name in the list and run `npm run icons`.
import { copyFileSync, readFileSync, writeFileSync } from "node:fs";

const OURS = `
  chevron-right circle-alert circle-check eye history info menu pencil plus search trash-2
  triangle-alert external-link
`;
// For projects to choose from, and what we guess for a model. See icons.py.
const FOR_MODELS = `
  banknote bed bell book box boxes briefcase bug building-2 calendar calendar-clock
  camera car chart-column circle-help clipboard-list clock copy cpu credit-card database
  download dumbbell factory file-text flag folder gift globe graduation-cap handshake hash
  heart house image key-round landmark languages layers library link list lock mail map
  map-pin megaphone message-square music newspaper notebook-pen package palette paw-print
  percent phone pill plane plug puzzle receipt receipt-text recycle rss school server
  settings shapes ship shopping-cart smartphone sprout star stethoscope store sun table-2 tag tags
  ticket toggle-right trophy truck upload user users users-round utensils video wallet warehouse wrench
  zap
`;

const icons = {};
for (const name of `${OURS} ${FOR_MODELS}`.trim().split(/\s+/).sort()) {
  const svg = readFileSync(`node_modules/lucide-static/icons/${name}.svg`, "utf8");
  const [, shapes] = svg.match(/<svg[^>]*>([\s\S]*)<\/svg>/);
  icons[name] = shapes.replace(/\s*\n\s*/g, "").replaceAll(" />", "/>");
}
writeFileSync("src/backroom/icons.json", JSON.stringify(icons, null, 1) + "\n");
copyFileSync("node_modules/lucide-static/LICENSE", "src/backroom/icons.LICENSE");
