// Copies the single source of truth docs/ANNOTATION_GUIDELINES.md into web/public/docs/ (served statically).
// Wired as `prebuild`; a vitest (src/lib/guidelines-sync.test.ts) fails if the two files differ.
import { copyFileSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const source = resolve(here, "../../docs/ANNOTATION_GUIDELINES.md");
const target = resolve(here, "../public/docs/ANNOTATION_GUIDELINES.md");
mkdirSync(dirname(target), { recursive: true });
copyFileSync(source, target);
console.log(`synced ${source} -> ${target}`);
