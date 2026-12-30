import { cpSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const source = process.argv[2] ?? fileURLToPath(new URL("../dist", import.meta.url));
const preview = mkdtempSync(join(tmpdir(), "agentshield-blue-text-"));
cpSync(source, preview, { recursive: true });
console.log(preview);
