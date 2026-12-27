// SPDX-License-Identifier: GPL-2.0-or-later
/**
 * Compares the verdicts of the plugin's schema checker with those of AJV, the checker of
 * GeoLeaf-JS, on every document of its demo profiles, whole then damaged.
 *
 * Usage: node tools/parity.mjs <geoleaf-js checkout>
 */
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const source = path.resolve(process.argv[2] ?? "../geoleaf-js");
const Ajv = createRequire(path.join(source, "package.json"))("ajv");
const schemas = path.join(here, "../geoleaf_studio/contract/schemas");
const ajv = new Ajv({ allErrors: true, allowUnionTypes: true, strict: true });
const judges = {};
for (const f of fs.readdirSync(schemas))
    judges[f.replace(".schema.json", "")] = ajv.compile(
        JSON.parse(fs.readFileSync(path.join(schemas, f), "utf8"))
    );

// A fixed seed: a disagreement found once is found again.
let seed = 20261227;
const random = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff);
const pick = (list) => list[Math.floor(random() * list.length)];

function slots(node, out = []) {
    if (node && typeof node === "object")
        for (const key of Object.keys(node)) {
            out.push([node, key]);
            slots(node[key], out);
        }
    return out;
}
const JUNK = [null, true, false, 0, 1, -1, 1.5, 1e9, "", "x", "#fff", "#12345678", "../a", "a\n",
    "/abs", "https://a.b/c", "é", [], [1], [[1, 2], [3, 4]], {}, { x: 1 }, { enabled: true }];
function damage(doc) {
    const copy = structuredClone(doc);
    for (let n = 1 + Math.floor(random() * 2); n > 0; n--) {
        const all = slots(copy);
        if (!all.length) return copy;
        const [parent, key] = pick(all);
        const how = random();
        if (how < 0.25) Array.isArray(parent) ? parent.splice(Number(key), 1) : delete parent[key];
        else if (how < 0.45 && !Array.isArray(parent)) parent[pick(["zzz", "_comment", "id", "type"])] = pick(JUNK);
        else if (how < 0.6) parent[key] = parent[pick(Object.keys(parent))];
        else parent[key] = structuredClone(pick(JUNK));
    }
    return copy;
}

function schemaOf(rel) {
    if (rel === "profile.json") return "profile";
    const core = /^config\/core\/(\w+)\.json$/.exec(rel);
    if (core) return core[1];
    if (/^layers\/[^/]+\/[^/]+_config\.json$/.test(rel)) return "layer-config";
    return /^layers\/[^/]+\/styles\/[^/]+\.json$/.test(rel) ? "style" : null;
}
const cases = [];
const profiles = path.join(source, "profiles");
for (const id of fs.readdirSync(profiles)) {
    if (!fs.existsSync(path.join(profiles, id, "profile.json"))) continue;
    for (const rel of fs.readdirSync(path.join(profiles, id), { recursive: true })) {
        const schema = schemaOf(rel);
        if (!schema || !judges[schema]) continue;
        const doc = JSON.parse(fs.readFileSync(path.join(profiles, id, rel), "utf8"));
        cases.push({ schema, value: doc, from: `${id}/${rel}` });
        for (let i = 0; i < 40; i++) cases.push({ schema, value: damage(doc), from: `${id}/${rel}` });
    }
}
const run = spawnSync("uv", ["run", "python", "tools/judge.py"], {
    cwd: path.join(here, ".."),
    input: JSON.stringify(cases),
    maxBuffer: 1 << 28,
    encoding: "utf8",
});
if (run.status !== 0) throw new Error(run.stderr);
const mine = JSON.parse(run.stdout);
const theirs = cases.map((c) => judges[c.schema](c.value));
const split = cases.filter((_, i) => mine[i] !== theirs[i]);
const refused = theirs.filter((v) => !v).length;
console.log(`${cases.length} documents, dont ${refused} refusés par AJV ; désaccords : ${split.length}`);
for (const c of split.slice(0, 5)) {
    judges[c.schema](c.value);
    console.log(c.schema, c.from, JSON.stringify(judges[c.schema].errors?.slice(0, 2)));
}
if (mine.length !== cases.length || refused < 1000 || split.length) process.exit(1);
