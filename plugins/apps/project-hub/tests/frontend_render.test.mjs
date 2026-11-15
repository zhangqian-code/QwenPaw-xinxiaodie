import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const repository = path.resolve(here, "../../../..");
const requireFromConsole = createRequire(path.join(repository, "console", "package.json"));
const { JSDOM } = requireFromConsole("jsdom");

const sampleState = {
  schema_version: 1,
  revision: 7,
  seeded_at: "2026-11-11T00:00:00Z",
  modules: ["公司项目"],
  summary: {
    project_count: 1,
    active_count: 1,
    attention_count: 1,
    overdue_count: 1,
    open_todo_count: 1,
    due_this_week_count: 0,
    average_progress: 55,
    unscheduled_count: 0,
  },
  projects: [
    {
      id: "p1",
      name: "订单结算服务重构",
      module: "公司项目",
      status: "进行中",
      owner: "小蝶",
      started_on: "2026-10-01",
      due_date: "2026-11-10",
      progress: 55,
      link: "",
      summary: "统一结算链路并完成灰度验证。",
      tags: ["后端"],
      created_at: "2026-10-01T00:00:00Z",
      updated_at: "2026-11-11T00:00:00Z",
      open_todo_count: 1,
      risk: {
        primary: "overdue",
        label: "已逾期",
        signals: ["overdue"],
        days_left: -1,
        reason: "截止日期已过去 1 天",
        rank: 0,
      },
      todos: [
        {
          id: "t1",
          title: "完成灰度验证",
          owner: "小蝶",
          due_date: "2026-11-12",
          done: false,
          done_at: "",
          created_at: "2026-11-01T00:00:00Z",
        },
      ],
      updates: [
        {
          id: "u1",
          kind: "progress",
          text: "核心链路已完成联调。",
          created_at: "2026-11-10T00:00:00Z",
        },
      ],
    },
  ],
};

function waitForRender() {
  return new Promise((resolve) => setTimeout(resolve, 50));
}

test("renders the operational workspace and opens a project inspector", async () => {
  const dom = new JSDOM("<!doctype html><html><head></head><body><div id='root'></div></body></html>", {
    url: "http://localhost/apps/project-hub",
    pretendToBeVisual: true,
  });
  globalThis.window = dom.window;
  globalThis.document = dom.window.document;
  Object.defineProperty(globalThis, "navigator", {
    value: dom.window.navigator,
    configurable: true,
  });
  globalThis.Blob = dom.window.Blob;
  globalThis.URL = dom.window.URL;
  globalThis.HTMLElement = dom.window.HTMLElement;
  globalThis.Node = dom.window.Node;
  globalThis.IS_REACT_ACT_ENVIRONMENT = false;

  const React = requireFromConsole("react");
  const { createRoot } = requireFromConsole("react-dom/client");
  let App;
  let bridgedPath = "";
  window["新小蝶"] = {
    host: {
      React,
      antd: { message: { warning() {}, error() {}, success() {} } },
      fetch(value) {
        bridgedPath = value;
        return fetchMock(`/api${value}`);
      },
      getApiUrl(value) {
        return `/api${value}`;
      },
      getApiToken() {
        return "test";
      },
    },
    registerRoutes(_owner, routes) {
      App = routes[0].component;
    },
  };
  const fetchMock = async (url) => {
    assert.match(String(url), /^\/api\/project-hub\//);
    return {
      ok: true,
      headers: { get: () => "application/json" },
      json: async () => structuredClone(sampleState),
      text: async () => "",
    };
  };
  globalThis.fetch = fetchMock;
  window.fetch = fetchMock;

  const source = fs.readFileSync(path.join(here, "..", "ui", "index.js"), "utf8");
  vm.runInThisContext(source, { filename: "project-hub-ui.js" });
  assert.equal(typeof App, "function");

  const root = createRoot(document.getElementById("root"));
  root.render(React.createElement(App));
  await waitForRender();

  assert.equal(bridgedPath, "/project-hub/state");
  assert.match(document.body.textContent, /项目总控台/);
  assert.match(document.body.textContent, /需要马上处理/);
  assert.match(document.body.textContent, /订单结算服务重构/);
  assert.match(document.body.textContent, /AI 填充/);

  const moduleTab = [...document.querySelectorAll("button")].find(
    (button) => button.textContent === "模块看板",
  );
  moduleTab.dispatchEvent(new dom.window.MouseEvent("click", { bubbles: true }));
  await waitForRender();
  assert.match(document.body.textContent, /平均进度 55%/);

  const projectCard = [...document.querySelectorAll(".ph-project-card")].find(
    (node) => node.textContent.includes("订单结算服务重构"),
  );
  projectCard.dispatchEvent(new dom.window.MouseEvent("click", { bubbles: true }));
  await waitForRender();
  assert.ok(document.querySelector(".ph-drawer"));
  assert.match(document.querySelector(".ph-drawer").textContent, /完成灰度验证/);
  assert.match(document.querySelector(".ph-drawer").textContent, /核心链路已完成联调/);

  root.unmount();
  dom.window.close();
});
