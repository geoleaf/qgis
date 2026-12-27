// SPDX-License-Identifier: GPL-2.0-or-later
/**
 * Compares what the plugin and the studio of GeoLeaf-JS make of the same profiles: the documents
 * written out, the bundle byte for byte, the verdict, and each finding no schema gives. On every
 * demo profile, whole then damaged.
 *
 * Usage: node tools/parity_profiles.mjs <geoleaf-js checkout, its libraries built>
 */
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const source = path.resolve(process.argv[2] ?? "../geoleaf-js");
const kit = await import(pathToFileURL(path.join(source, "packages/libs/profile-kit/dist/index.js")));
const descriptor = await kit.loadDescriptor();
const validators = await kit.loadValidators();
const DAMAGED = 60;

let seed = 20261227;
const random = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff);
const pick = (list) => list[Math.floor(random() * list.length)];
const JUNK = [null, true, 0, -1, 1.5, 1e21, 1e-7, "", "x", "../a", "é\u2028", "nul", [], {}, { 2: "b", 1: "a" },
    "https://t.example.org/{z}/{x}/{y}.png?api_key=abc", "http://a.example.org/x?token=abc&l=1",
    "java\tscript:alert(1)", "https://t.example.org/key/0a1b2c3d4e5f6a7b8c/x.png", "properties.zzz",
    { type: "FeatureCollection", features: [{ geometry: { type: "Point", coordinates: [6e5, 6e6] } }] }];

function slots(node, out = []) {
    if (node && typeof node === "object")
        for (const key of Object.keys(node)) {
            out.push([node, key]);
            slots(node[key], out);
        }
    return out;
}
function damage(profile) {
    const copy = structuredClone(profile);
    for (let n = 1 + Math.floor(random() * 3); n > 0; n--) {
        const how = random();
        const names = Object.keys(copy.files).filter((p) => p !== "profile.json");
        if (how < 0.15) delete copy.files[pick(names)];
        else if (how < 0.25 && copy.assets.length) copy.assets.splice(Math.floor(random() * copy.assets.length), 1);
        else {
            // The files that name others are few: draw them as often as the styles.
            const shared = names.filter((p) => p.startsWith("config/") || p.endsWith("_config.json"));
            const all = slots(copy.files[pick(random() < 0.6 ? [...shared, "profile.json"] : names)]);
            if (!all.length) continue;
            const [parent, key] = pick(all);
            if (how < 0.4) Array.isArray(parent) ? parent.splice(Number(key), 1) : delete parent[key];
            else if (how < 0.6) parent[key] = structuredClone(parent[pick(Object.keys(parent))]);
            else parent[key] = structuredClone(pick(JUNK));
        }
    }
    return copy;
}

/** Faults chance does not make: each provokes a finding of its own. */
const FAULTS = {
    "duplicate-id": (p) => p.files["config/core/layers.json"].layers.push(p.files["config/core/layers.json"].layers[0]),
    "two-sources": (p) => { config(p).data = { file: "a.geojson", dataUrl: "https://a.org/x", ogcApi: {} }; },
    "root-path": (p) => { config(p).data = { file: "/a.geojson" }; },
    "projected": (p) => { data(p).summary.bbox = [651999.6, 6861999, 652100, 6862100]; },
    "projected (named)": (p) => { Object.assign(data(p).summary, { bbox: [0, 95, 1, 96], crs: "EPSG:2154" }); },
    "heavy-file": (p) => { data(p).size = 11 * 1024 * 1024; },
    "heavy-profile": (p) => p.assets.forEach((a) => { a.size = 49 * 1024 * 1024; }),
    "start-view": (p) => { p.files["profile.json"].map = { bounds: [[-80, 170], [-79, 171]] }; },
    "enum": (p) => { p.files["config/plugins/cluster.json"] = { clusterStrategy: "zzz", clustering: "x" }; },
    "missing (fgb)": (p) => { config(p).plugin = "flatgeobuf"; config(p).data = { url: "layers/x/data/x.fgb" }; },
    "joined fields": (p) => { config(p).join = { fields: { zzz: {} } }; },
    "counted fields": (p) => { p.files["config/plugins/spatial-join.json"] = { joins: [{ contours: "zzz", aggregates: [{ as: "n" }] }] }; },
};
const config = (p) => p.files[Object.keys(p.files).find((f) => f.endsWith("_config.json"))];
const data = (p) => p.assets.find((a) => a.summary?.bbox);
function faulty(profile, name) {
    const copy = structuredClone(profile);
    FAULTS[name](copy);
    return copy;
}

function read(id) {
    const root = path.join(source, "profiles", id);
    const profile = { id, files: {}, assets: [] };
    for (const rel of fs.readdirSync(root, { recursive: true }).sort()) {
        const full = path.join(root, rel);
        if (!fs.statSync(full).isFile()) continue;
        const kind = kit.profileFileKind(rel);
        if (kind === "json") profile.files[rel] = kit.sanitizeJson(JSON.parse(fs.readFileSync(full, "utf8")));
        else if (kind === "data" || kind === "companion") {
            const bytes = fs.readFileSync(full);
            const collection = rel.endsWith("json") ? kit.readCollection(bytes) : null;
            const summary = collection ? kit.summarize(collection)
                : rel.endsWith(".fgb") ? kit.summarizeFlatGeobuf(bytes) : null;
            profile.assets.push({ path: rel, size: bytes.length, ...(summary ? { summary } : {}) });
        }
    }
    return profile;
}

function judge({ id, files, assets }) {
    const described = assets.map((a) => ({ key: "0".repeat(64), mediaType: "", ...a }));
    const draft = kit.draftFromFiles(id, new Map(Object.entries(files)), described);
    const sources = kit.writeOut(draft, (p) => {
        const entry = kit.entryFor(descriptor, p);
        return entry ? kit.defaultsOf(entry.params) : () => undefined;
    });
    const held = (at, pointer) => kit.getAt(sources.get(at), kit.parsePointer(pointer));
    const said = ({ key, path: at, pointer, detail }) =>
        // An identifier that is no text: the plugin says nothing, the studio its JavaScript form.
        key === "studio.check.invalid-id" && typeof held(at, pointer) !== "string" ? "" : (detail ?? "");
    const { errors, warnings } = kit.validate(draft, sources, validators, descriptor);
    return { draft, sources, errors, checks: [...errors, ...warnings]
        .filter((f) => !f.key.startsWith("studio.schema."))
        .map((f) => [f.severity, f.key.replace("studio.check.", ""), f.path, f.pointer ?? "", said(f)])
        .sort((a, b) => (JSON.stringify(a) < JSON.stringify(b) ? -1 : 1)) };
}

const sha = async (bytes) => createHash("sha256").update(bytes).digest("hex");
const cases = fs.readdirSync(path.join(source, "profiles"))
    .filter((id) => fs.existsSync(path.join(source, "profiles", id, "profile.json")) && kit.isIdentifier(id))
    .flatMap((id) => {
        const whole = read(id);
        return [whole, ...Object.keys(FAULTS).map((name) => faulty(whole, name)), ...Array.from({ length: DAMAGED }, () => damage(whole))];
    });
const run = spawnSync("uv", ["run", "--frozen", "python", "tools/judge_profiles.py"], {
    cwd: path.join(here, ".."), input: JSON.stringify(cases), maxBuffer: 1 << 30, encoding: "utf8",
});
if (run.status !== 0) throw new Error(run.stderr);
const mine = JSON.parse(run.stdout);
const splits = [];
let refused = 0;
const seen = new Set();
for (const [i, c] of cases.entries()) {
    const theirs = judge(c);
    const bundle = await kit.bundleSources(theirs.draft.id, theirs.sources, sha);
    const texts = Object.fromEntries([...theirs.sources].map(([p, d]) => [p, kit.sourceText(d)]));
    if (theirs.errors.length) refused++;
    theirs.checks.forEach((f) => seen.add(f[1]));
    // What the plugin alone checks, found worth it by a review: the studio lets these through.
    mine[i].checks = mine[i].checks.filter((f) => !["credentials", "default-style", "unsafe-id"].includes(f[1]));
    // The plugin also names the values an enumeration admits: the studio leaves that out.
    const sorted = mine[i].checks.map((f) => (f[1] === "enum" ? [...f.slice(0, 4), ""] : f)).sort((a, b) => (JSON.stringify(a) < JSON.stringify(b) ? -1 : 1));
    const same = {
        documents: Object.entries(texts).every(([p, t]) => mine[i].sources[p] === t)
            && Object.keys(texts).join() === Object.keys(mine[i].sources).join(),
        bundle: theirs.errors.length > 0 // a refused profile has none
            || mine[i].bundle[0] === bundle.bundleFile && mine[i].bundle[1] === bundle.bundleText,
        verdict: mine[i].refused === theirs.errors.length > 0,
        checks: JSON.stringify(sorted) === JSON.stringify(theirs.checks),
    };
    for (const [what, ok] of Object.entries(same))
        if (!ok) splits.push({ what, id: c.id, rank: i, theirs: theirs.checks, mine: sorted });
}
console.log(`${cases.length} profils, dont ${refused} refusés par le studio ; désaccords : ${splits.length}`);
console.log(`constats rencontrés : ${[...seen].sort().join(", ")}`);
for (const { what, id, rank, theirs, mine: ours } of splits.slice(0, 6)) {
    const key = (f) => JSON.stringify(f);
    const [a, b] = [new Set(theirs.map(key)), new Set(ours.map(key))];
    console.log(what, id, rank, "| studio seul :", [...a].filter((f) => !b.has(f)).slice(0, 3).join(" "),
        "| plugin seul :", [...b].filter((f) => !a.has(f)).slice(0, 3).join(" "));
}
const unseen = Object.keys(FAULTS).filter((name) => !name.endsWith("fields") && !seen.has(name.split(" ")[0]));
if (unseen.length) console.log(`constats jamais provoqués : ${unseen.join(", ")}`);
if (refused < 50 || splits.length || unseen.length) process.exit(1);
