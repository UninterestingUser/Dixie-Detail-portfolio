// An npm override in package.json forces a version its askers don't want yet.
// Each is temporary (decision 0195): data/maintenance.yaml records which
// packages ask for the overridden one and the range each asks for, and this
// test fails when that changes, so an override can't outlive its reason
// unnoticed. It compares with package-lock.json only: no network, no dates.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parse } from "yaml";

const read = (file) => readFileSync(new URL(`../../${file}`, import.meta.url), "utf8");

// { asker: range } for every installed package that asks for `name`.
function askers(lock, name) {
  const found = {};
  for (const [where, info] of Object.entries(lock.packages)) {
    const range = info.dependencies?.[name] ?? info.optionalDependencies?.[name] ?? info.peerDependencies?.[name];
    if (where && range) found[where.split("node_modules/").pop()] = range;
  }
  return found;
}

function problems(overrides, components, lock) {
  const records = new Map(components.filter((item) => item.override).map((item) => [item.override.package, item.override.asked_by]));
  const found = [];
  for (const name of Object.keys(overrides)) {
    const recorded = records.get(name);
    if (!recorded) {
      found.push(`${name}: this override has no entry in data/maintenance.yaml saying which packages ask for it`);
      continue;
    }
    const now = askers(lock, name);
    if (!Object.keys(now).length) {
      found.push(`${name}: nothing installed asks for it any more. Remove the override and its entry in data/maintenance.yaml`);
      continue;
    }
    for (const asker of new Set([...Object.keys(recorded), ...Object.keys(now)])) {
      if (recorded[asker] === now[asker]) continue;
      found.push(
        `${name}: ${asker} asked for ${recorded[asker] ?? "nothing"} when the override was made and now asks for ${now[asker] ?? "nothing"}. ` +
          "Remove the override, run npm install and npm audit; if the alert comes back, keep it and update asked_by in data/maintenance.yaml",
      );
    }
  }
  for (const name of records.keys()) {
    if (!(name in overrides)) found.push(`${name}: data/maintenance.yaml has an entry for an override that package.json no longer has. Remove the entry`);
  }
  return found;
}

test("every npm override is still needed, for the reason recorded", () => {
  const { overrides = {} } = JSON.parse(read("package.json"));
  const { components } = parse(read("../data/maintenance.yaml"));
  assert.deepEqual(problems(overrides, components, JSON.parse(read("package-lock.json"))), []);
});

test("an override that is out of date, unused or unrecorded is reported", () => {
  const record = [{ name: "Made-up", override: { package: "inner", asked_by: { outer: "^1.0.0" } } }];
  const lock = (range) => ({ packages: { "": {}, "node_modules/outer": range ? { dependencies: { inner: range } } : {} } });
  const overrides = { inner: "2.0.0" };
  assert.deepEqual(problems(overrides, record, lock("^1.0.0")), []);
  assert.match(problems(overrides, record, lock("^2.0.0")).join(), /outer asked for \^1\.0\.0 .* now asks for \^2\.0\.0\. Remove the override/);
  assert.match(problems(overrides, record, lock()).join(), /nothing installed asks for it/);
  assert.match(problems(overrides, [], lock("^1.0.0")).join(), /no entry in data\/maintenance\.yaml/);
  assert.match(problems({}, record, lock("^1.0.0")).join(), /no longer has/);
});
