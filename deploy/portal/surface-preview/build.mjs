// Apply the reference button palette to the freshly compiled Tailwind files.
import { appendFileSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";


const portal = fileURLToPath(new URL("../", import.meta.url));
const output = process.argv[2] ?? join(portal, "dist");

const reference = readFileSync(join(portal, "surface-preview/index.html"), "utf8");
const surface = reference.split(".sp-e1::before {")[1].split("}")[0];
const property = name => surface.split(name + ": ")[1].split(";")[0];
const gradient = property("background-image");
const source = readFileSync(join(portal, "magnetic.css"), "utf8");
const primary = source.slice(source.indexOf("html body :is(site-nav"), source.indexOf(" {\n  @apply"));
if (!primary || !gradient) throw new Error("Missing reference surface or primary button selector");
const palette = `
:root {
  --color-blue-400: #7ba8ff;
  --color-blue-500: rgb(58, 123, 255);
  --color-blue-600: #306ffe;
  --color-blue-700: color(srgb 0.166588 0.413882 0.958157);
  --surface-blue: ${gradient};
}
`;
for (const name of ["magnetic", "magnetic-demo"]) {
  const path = join(output, name + ".css");
  const selector = name === "magnetic" ? primary : "#magnetic-demo button";
  const accents = name === "magnetic" ? `
html body :is(#home, #content) :is(h1,h2) em,
#home .story-steps button::before, site-nav .nav-line,
#home #send-demo .send-options::before {
  background-image: var(--surface-blue);
}
` : "";
  writeFileSync(path, readFileSync(path, "utf8") + palette + accents + `
${selector} {
  background-image:var(--surface-blue);
  background-clip:${property("background-clip")};
  background-origin:${property("background-origin")};
  border:1px solid transparent;
  box-shadow:${property("box-shadow")};
}
`);
}
appendFileSync(join(output, "magnetic.css"), readFileSync(new URL("blue-text.css", import.meta.url)));
console.log(output);
