import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const source = fs.readFileSync(path.join(here, "..", "ui", "index.js"), "utf8");

function loadFrontend(hostGlobal = "QwenPaw") {
  const registrations = [];
  const styles = [];
  const document = {
    getElementById() {
      return null;
    },
    createElement(tag) {
      if (tag === "style") {
        return { id: "", textContent: "" };
      }
      return { click() {}, style: {}, set href(_value) {}, set download(_value) {} };
    },
    head: {
      appendChild(node) {
        styles.push(node);
      },
    },
  };
  const window = {
    __PROJECT_HUB_TEST__: {},
  };
  window[hostGlobal] = {
      host: {
        React: {
          createElement() {
            return {};
          },
        },
        antd: {},
        getApiUrl(value) {
          return `/api${value}`;
        },
      },
      registerRoutes(owner, routes) {
        registrations.push({ owner, routes });
      },
  };
  vm.runInNewContext(source, {
    window,
    document,
    console,
    fetch() {
      throw new Error("fetch must not run during registration");
    },
    URL,
    Blob,
    navigator: {},
    setTimeout,
    clearTimeout,
    Date,
    Math,
    Object,
    Array,
    String,
  });
  return { registrations, styles, helpers: window.__PROJECT_HUB_TEST__ };
}

test("registers one native PawApp route and installs its design system", () => {
  const loaded = loadFrontend();
  assert.equal(loaded.registrations.length, 1);
  assert.equal(loaded.registrations[0].owner, "project-hub");
  assert.equal(loaded.registrations[0].routes[0].path, "/apps/project-hub");
  assert.equal(loaded.registrations[0].routes[0].label, "项目总控台");
  assert.equal(typeof loaded.registrations[0].routes[0].component, "function");
  assert.equal(loaded.styles.length, 1);
  assert.match(loaded.styles[0].textContent, /prefers-color-scheme:dark/);
  assert.match(loaded.styles[0].textContent, /prefers-reduced-motion:reduce/);
});

test("registers in the branded 新小蝶 desktop host", () => {
  const loaded = loadFrontend("新小蝶");
  assert.equal(loaded.registrations.length, 1);
  assert.equal(loaded.registrations[0].owner, "project-hub");
  assert.equal(loaded.registrations[0].routes[0].path, "/apps/project-hub");
});

test("exposes deterministic date and risk helpers for offline QA", () => {
  const { helpers } = loadFrontend();
  assert.equal(helpers.dateLabel("2026-11-30"), "11/30");
  assert.equal(helpers.dateLabel(""), "未排期");
  assert.equal(helpers.riskMeta({ risk: { primary: "overdue" } }).label, "已逾期");
  assert.match(helpers.isoLocal(new Date(2026, 10, 11)), /^2026-11-11$/);
});
