#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
python -m scripts.release build --output deploy/portal/public
python -m scripts.release verify --output deploy/portal/public
cp agentshield/site/inter.woff2 deploy/portal/public/
node_modules/.bin/esbuild deploy/portal/client.js --jsx=automatic --bundle --minify --outfile=deploy/portal/public/app.js
# A unique asset directory keeps the download and checksum on the same release.
python - <<'PY'
from pathlib import Path
import hashlib, shutil
portal = Path("deploy/portal")
source = portal / "public"
stage = portal / "dist"
files = ["AgentShield.zip", "AgentShield.zip.sha256", "app.js", "app.css", "style.css", "inter.woff2", "rocket.mp4", "rocket.webm", "rocket.jpg"]
version = hashlib.sha256(b"".join((source / f).read_bytes() for f in files)).hexdigest()[:16]
if stage.exists():
    shutil.rmtree(stage)
assets = stage / version
assets.mkdir(parents=True)
html = (source / "index.html").read_text()
for name in files:
    shutil.copyfile(source / name, assets / name)
    html = html.replace('"/' + name + '"', f'"/{version}/{name}"')
(assets / "style.css").write_text((source / "style.css").read_text().replace("url(/inter.woff2)", "url(inter.woff2)"))
(stage / "index.html").write_text(html)
(stage / "privacy.html").write_text((source / "privacy.html").read_text().replace('"/style.css"', f'"/{version}/style.css"'))
for name in ("_headers", "_routes.json"):
    shutil.copyfile(source / name, stage / name)
PY
python -m deploy.portal.landing
node --input-type=module -e 'import {url,key} from "./deploy/portal/config.js"; console.log(JSON.stringify({url,key}))' > deploy/portal/dist/auth-health.json
node_modules/.bin/esbuild src/magnetic.tsx --jsx=automatic --bundle --minify --outfile=deploy/portal/dist/magnetic.js
for name in magnetic magnetic-demo; do
  node_modules/.bin/tailwindcss -i "deploy/portal/$name.css" -o "deploy/portal/dist/$name.css" --minify
done
cp deploy/portal/magnetic-demo.html deploy/portal/dist/magnetic-demo.html
node deploy/portal/surface-preview/build.mjs
