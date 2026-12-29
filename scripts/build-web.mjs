import { build } from "esbuild";
await build({
  entryPoints: ["src/pages/Competition.tsx"],
  bundle: true,
  minify: true,
  jsx: "automatic",
  legalComments: "inline",
  outfile: "agentshield/web/app.js",
  plugins: [
    {
      name: "use-local-inter",
      setup(builder) {
        // Orchid uses the dashboard's existing local Inter font.
        builder.onResolve(
          { filter: /^@astryxdesign\/theme-neutral\/fonts\.css$/ },
          () => ({ path: "fonts", namespace: "local" }),
        );
        builder.onLoad({ filter: /.*/, namespace: "local" }, () => ({
          contents: "",
          loader: "css",
        }));
      },
    },
  ],
});

import { copyFile } from "node:fs/promises";
await copyFile("agentshield/site/inter.woff2", "agentshield/web/inter.woff2");
await copyFile("src/index.html", "agentshield/web/index.html");
import { appendFile, readFile } from "node:fs/promises";
for (const path of [
  "src/themes/orchid/orchid.css",
  "src/themes/orchid/workspace.css",
])
  await appendFile("agentshield/web/app.css", await readFile(path));
