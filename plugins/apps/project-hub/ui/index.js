/**
 * 项目总控台 — QwenPaw PawApp frontend.
 *
 * Runtime-loaded, dependency-free module. React and the host API are supplied
 * by window.QwenPaw so the distributable plugin remains a small folder/ZIP.
 */
(function () {
  "use strict";

  // Branded desktop builds may expose the same host bridge under the product
  // name instead of `QwenPaw`. Keep one bundle compatible with both hosts.
  var QP = window.QwenPaw || window["新小蝶"] || window.XinXiaoDie;
  if (!QP || !QP.host || !QP.host.React || !QP.registerRoutes) {
    console.error("[project-hub] QwenPaw frontend host is unavailable");
    return;
  }

  var host = QP.host;
  var React = host.React;
  var h = React.createElement;
  var message = host.antd && host.antd.message;

  var STATUS_ORDER = ["进行中", "待启动", "阻塞", "暂停", "已完成"];
  var VIEW_ITEMS = [
    ["overview", "概览"],
    ["modules", "模块看板"],
    ["status", "状态看板"],
    ["list", "列表"],
    ["calendar", "日历"],
    ["timeline", "时间线"],
    ["todos", "待跟进"],
  ];
  var RISK_META = {
    overdue: { label: "已逾期", color: "#c2413b", bg: "#fff0ed" },
    blocked: { label: "阻塞", color: "#9f1239", bg: "#fff1f4" },
    urgent: { label: "紧急", color: "#b45309", bg: "#fff7e8" },
    slipping: { label: "进度风险", color: "#9a6700", bg: "#fff8d8" },
    soon: { label: "临近", color: "#1d4ed8", bg: "#eef4ff" },
    unscheduled: { label: "未排期", color: "#64748b", bg: "#f3f5f7" },
    normal: { label: "正常", color: "#1f7a55", bg: "#eaf8f1" },
    done: { label: "已完成", color: "#52606d", bg: "#f1f4f6" },
  };

  function installStyles() {
    if (document.getElementById("project-hub-styles")) return;
    var style = document.createElement("style");
    style.id = "project-hub-styles";
    style.textContent = [
      ".ph-root{--ph-bg:#f6f7f8;--ph-paper:#fff;--ph-ink:#17212b;--ph-sub:#64707d;--ph-line:#e6e9ec;--ph-soft:#f0f2f4;--ph-accent:#2563eb;--ph-accent-soft:#eaf1ff;--ph-shadow:0 18px 55px rgba(22,31,42,.13);width:100%;height:100%;min-height:680px;background:var(--ph-bg);color:var(--ph-ink);font-family:Inter,-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC',sans-serif;overflow:hidden;position:relative}",
      "@media(prefers-color-scheme:dark){.ph-root{--ph-bg:#101316;--ph-paper:#171b1f;--ph-ink:#edf1f5;--ph-sub:#9ba7b2;--ph-line:#2a3036;--ph-soft:#20262c;--ph-accent:#6b9cff;--ph-accent-soft:#1e3157;--ph-shadow:0 18px 55px rgba(0,0,0,.34)}}",
      ".ph-shell{height:100%;display:grid;grid-template-columns:224px minmax(0,1fr);animation:ph-rise .28s ease-out both}",
      ".ph-sidebar{background:var(--ph-paper);border-right:1px solid var(--ph-line);padding:22px 14px 18px;display:flex;flex-direction:column;min-height:0}",
      ".ph-brand{display:flex;align-items:center;gap:11px;padding:0 8px 22px}.ph-brand-mark{width:32px;height:32px;border-radius:10px;background:var(--ph-ink);color:var(--ph-paper);display:grid;place-items:center;font-size:17px}.ph-brand-title{font-size:15px;font-weight:720;letter-spacing:-.02em}.ph-brand-sub{font-size:10px;color:var(--ph-sub);margin-top:2px}",
      ".ph-side-label{font-size:10px;font-weight:700;letter-spacing:.12em;color:var(--ph-sub);padding:10px 10px 6px;text-transform:uppercase}",
      ".ph-side-item{width:100%;border:0;background:transparent;color:var(--ph-sub);display:flex;align-items:center;justify-content:space-between;padding:8px 10px;border-radius:8px;font-size:12px;cursor:pointer;text-align:left;transition:.16s ease}.ph-side-item:hover{background:var(--ph-soft);color:var(--ph-ink)}.ph-side-item.active{background:var(--ph-accent-soft);color:var(--ph-accent);font-weight:650}.ph-side-count{font-size:10px;min-width:20px;text-align:right;opacity:.8}",
      ".ph-side-spacer{flex:1}.ph-data-note{margin:12px 8px 0;padding-top:13px;border-top:1px solid var(--ph-line);font-size:10px;line-height:1.5;color:var(--ph-sub)}",
      ".ph-main{display:flex;flex-direction:column;min-width:0;min-height:0}.ph-top{height:72px;background:var(--ph-paper);border-bottom:1px solid var(--ph-line);display:flex;align-items:center;gap:14px;padding:0 24px}.ph-title-wrap{min-width:170px}.ph-title{font-size:19px;font-weight:740;letter-spacing:-.035em}.ph-scope{font-size:10px;color:var(--ph-sub);margin-top:2px}.ph-search{flex:1;max-width:440px;position:relative}.ph-search input{width:100%;box-sizing:border-box;border:1px solid var(--ph-line);border-radius:9px;background:var(--ph-bg);color:var(--ph-ink);height:34px;padding:0 12px 0 31px;outline:none;font-size:12px}.ph-search input:focus{border-color:var(--ph-accent);box-shadow:0 0 0 3px var(--ph-accent-soft)}.ph-search-icon{position:absolute;left:11px;top:8px;font-size:12px;color:var(--ph-sub)}",
      ".ph-button{border:1px solid var(--ph-line);background:var(--ph-paper);color:var(--ph-ink);border-radius:8px;height:34px;padding:0 12px;font-size:11px;font-weight:600;cursor:pointer;white-space:nowrap;transition:.16s ease}.ph-button:hover{border-color:#a9b2bb;transform:translateY(-1px)}.ph-button.primary{background:var(--ph-ink);border-color:var(--ph-ink);color:var(--ph-paper)}.ph-button.accent{background:var(--ph-accent);border-color:var(--ph-accent);color:white}.ph-button.danger{color:#b42318}.ph-button.small{height:28px;padding:0 9px;font-size:10px}.ph-button:disabled{opacity:.5;cursor:not-allowed;transform:none}",
      ".ph-ai{background:var(--ph-paper);border-bottom:1px solid var(--ph-line);padding:10px 24px;display:flex;gap:9px;align-items:center}.ph-ai-label{font-size:10px;font-weight:750;color:var(--ph-accent);letter-spacing:.08em}.ph-ai input{flex:1;border:0;background:transparent;color:var(--ph-ink);outline:none;font-size:12px}.ph-ai-source{font-size:10px;color:var(--ph-sub)}",
      ".ph-tabs{height:44px;background:var(--ph-paper);border-bottom:1px solid var(--ph-line);display:flex;align-items:flex-end;padding:0 24px;gap:22px;overflow-x:auto}.ph-tab{height:44px;border:0;background:transparent;color:var(--ph-sub);font-size:11px;font-weight:590;cursor:pointer;position:relative;white-space:nowrap}.ph-tab.active{color:var(--ph-ink);font-weight:700}.ph-tab.active:after{content:'';position:absolute;left:0;right:0;bottom:-1px;height:2px;background:var(--ph-accent);border-radius:2px 2px 0 0}",
      ".ph-content{flex:1;min-height:0;overflow:auto;padding:22px 24px 46px}.ph-content-inner{max-width:1460px;margin:0 auto;animation:ph-view .22s ease-out both}.ph-section-title{font-size:12px;font-weight:720;margin:0 0 12px;display:flex;align-items:center;justify-content:space-between}.ph-section-sub{font-size:10px;color:var(--ph-sub);font-weight:400;margin-left:7px}",
      ".ph-kpis{display:grid;grid-template-columns:repeat(6,minmax(90px,1fr));border:1px solid var(--ph-line);border-radius:12px;background:var(--ph-paper);overflow:hidden;margin-bottom:20px}.ph-kpi{padding:16px 16px;border-right:1px solid var(--ph-line)}.ph-kpi:last-child{border-right:0}.ph-kpi-value{font-size:24px;line-height:1;font-weight:710;letter-spacing:-.05em}.ph-kpi-label{font-size:10px;color:var(--ph-sub);margin-top:8px}",
      ".ph-overview-grid{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(300px,.9fr);gap:18px}.ph-panel{background:var(--ph-paper);border:1px solid var(--ph-line);border-radius:12px;padding:17px}.ph-panel.flat{padding:0;border-radius:0;border-width:1px 0 0;background:transparent}.ph-question{display:flex;gap:8px;margin-bottom:16px}.ph-question input{flex:1;height:34px;border:1px solid var(--ph-line);border-radius:8px;background:var(--ph-bg);color:var(--ph-ink);padding:0 10px;outline:none;font-size:11px}.ph-answer{white-space:pre-wrap;font-size:11px;line-height:1.65;color:var(--ph-sub);background:var(--ph-bg);border-radius:9px;padding:12px;margin-bottom:16px}",
      ".ph-bar-row{display:grid;grid-template-columns:74px 1fr 28px;gap:9px;align-items:center;margin:9px 0;font-size:10px;color:var(--ph-sub)}.ph-bar{height:6px;background:var(--ph-soft);border-radius:9px;overflow:hidden}.ph-bar>span{display:block;height:100%;border-radius:9px;transition:width .35s ease}.ph-action-list{display:flex;flex-direction:column}.ph-action-row{display:grid;grid-template-columns:8px minmax(0,1fr) auto;gap:10px;align-items:center;padding:10px 0;border-top:1px solid var(--ph-line);cursor:pointer}.ph-action-row:first-child{border-top:0}.ph-action-row:hover .ph-action-name{color:var(--ph-accent)}.ph-dot{width:7px;height:7px;border-radius:50%}.ph-action-name{font-size:11px;font-weight:640}.ph-action-meta{font-size:9px;color:var(--ph-sub);margin-top:3px}.ph-action-side{font-size:10px;color:var(--ph-sub)}",
      ".ph-risk{display:inline-flex;align-items:center;height:21px;padding:0 7px;border-radius:99px;font-size:9px;font-weight:680;white-space:nowrap}.ph-progress{height:5px;background:var(--ph-soft);border-radius:10px;overflow:hidden}.ph-progress>span{display:block;height:100%;background:var(--ph-accent);border-radius:10px}",
      ".ph-module-section{margin-bottom:22px}.ph-module-head{display:flex;align-items:baseline;gap:9px;padding-bottom:10px;border-bottom:1px solid var(--ph-line)}.ph-module-name{font-size:14px;font-weight:720}.ph-module-stats{font-size:10px;color:var(--ph-sub)}.ph-card-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(245px,1fr));gap:10px;padding-top:11px}.ph-project-card{background:var(--ph-paper);border:1px solid var(--ph-line);border-radius:10px;padding:14px;cursor:pointer;transition:.16s ease;min-width:0}.ph-project-card:hover{transform:translateY(-2px);border-color:#b9c1c9;box-shadow:0 8px 22px rgba(26,37,49,.07)}.ph-card-top{display:flex;justify-content:space-between;gap:10px}.ph-card-title{font-size:12px;font-weight:680;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.ph-card-summary{font-size:10px;line-height:1.5;color:var(--ph-sub);height:30px;overflow:hidden;margin:9px 0 13px}.ph-card-foot{display:flex;align-items:center;gap:9px}.ph-avatar{width:23px;height:23px;border-radius:50%;background:var(--ph-soft);display:grid;place-items:center;font-size:9px;font-weight:700}.ph-card-owner{font-size:9px;color:var(--ph-sub);flex:1}.ph-card-progress{font-size:10px;font-weight:700}",
      ".ph-kanban{display:grid;grid-template-columns:repeat(5,minmax(210px,1fr));gap:10px;min-width:1090px}.ph-kanban-col{border-top:2px solid var(--ph-line);padding-top:10px}.ph-kanban-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:9px;font-size:11px;font-weight:700}.ph-kanban-count{font-size:9px;color:var(--ph-sub)}.ph-kanban .ph-project-card{margin-bottom:8px}",
      ".ph-table{border:1px solid var(--ph-line);border-radius:11px;overflow:hidden;background:var(--ph-paper);min-width:760px}.ph-tr{display:grid;grid-template-columns:minmax(190px,1.7fr) 130px 92px 130px 150px 90px 100px;align-items:center;min-height:43px;border-top:1px solid var(--ph-line);font-size:10px;padding:0 13px;cursor:pointer}.ph-tr:first-child{border-top:0}.ph-tr.header{min-height:35px;background:var(--ph-bg);color:var(--ph-sub);font-size:9px;font-weight:700;cursor:default}.ph-tr:not(.header):hover{background:var(--ph-bg)}.ph-td-name{font-size:11px;font-weight:650;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
      ".ph-calendar-wrap{background:var(--ph-paper);border:1px solid var(--ph-line);border-radius:12px;overflow:hidden}.ph-calendar-head{height:48px;display:flex;align-items:center;justify-content:space-between;padding:0 14px;border-bottom:1px solid var(--ph-line)}.ph-calendar-title{font-size:13px;font-weight:720}.ph-weekdays,.ph-calendar{display:grid;grid-template-columns:repeat(7,1fr)}.ph-weekday{padding:8px 10px;font-size:9px;color:var(--ph-sub);border-right:1px solid var(--ph-line)}.ph-day{min-height:105px;padding:8px;border-top:1px solid var(--ph-line);border-right:1px solid var(--ph-line);background:var(--ph-paper)}.ph-day.muted{background:var(--ph-bg);opacity:.55}.ph-day.today .ph-day-num{background:var(--ph-ink);color:var(--ph-paper)}.ph-day-num{width:21px;height:21px;display:grid;place-items:center;border-radius:50%;font-size:9px;margin-bottom:5px}.ph-cal-item{font-size:9px;padding:4px 5px;margin-top:3px;border-left:2px solid;border-radius:3px;background:var(--ph-bg);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}.ph-cal-item:hover{background:var(--ph-accent-soft)}",
      ".ph-timeline{background:var(--ph-paper);border:1px solid var(--ph-line);border-radius:12px;overflow:hidden;min-width:800px}.ph-timeline-head,.ph-time-row{display:grid;grid-template-columns:190px minmax(550px,1fr)}.ph-timeline-head{height:36px;background:var(--ph-bg);font-size:9px;color:var(--ph-sub);align-items:center}.ph-time-label{padding:0 13px}.ph-time-scale{position:relative;height:100%}.ph-time-tick{position:absolute;top:0;bottom:0;border-left:1px solid var(--ph-line);padding:9px 0 0 5px}.ph-time-row{min-height:47px;border-top:1px solid var(--ph-line);align-items:center;cursor:pointer}.ph-time-row:hover{background:var(--ph-bg)}.ph-time-name{padding:0 13px;font-size:10px;font-weight:620;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.ph-time-track{height:20px;position:relative;background-image:linear-gradient(to right,var(--ph-line) 1px,transparent 1px);background-size:10% 100%}.ph-time-bar{position:absolute;top:4px;height:12px;border-radius:6px;min-width:4px;opacity:.88;transition:opacity .15s}.ph-time-row:hover .ph-time-bar{opacity:1}.ph-today-line{position:absolute;top:-14px;bottom:-14px;border-left:1px dashed var(--ph-accent);z-index:2}",
      ".ph-todo-group{margin-bottom:18px}.ph-todo-group-title{font-size:11px;font-weight:700;padding:0 0 8px;border-bottom:1px solid var(--ph-line)}.ph-todo-row{display:grid;grid-template-columns:24px minmax(0,1fr) 140px 100px;align-items:center;min-height:43px;border-bottom:1px solid var(--ph-line);font-size:10px}.ph-check{width:16px;height:16px;border:1px solid #aeb7c0;border-radius:5px;background:transparent;cursor:pointer}.ph-check:hover{border-color:var(--ph-accent);background:var(--ph-accent-soft)}.ph-todo-title{font-size:11px}.ph-todo-project,.ph-todo-due{color:var(--ph-sub);cursor:pointer}.ph-todo-project:hover{color:var(--ph-accent)}",
      ".ph-empty{height:100%;min-height:430px;display:grid;place-items:center}.ph-empty-inner{text-align:center;max-width:420px}.ph-empty-mark{width:58px;height:58px;margin:0 auto 17px;border-radius:18px;background:var(--ph-ink);color:var(--ph-paper);display:grid;place-items:center;font-size:26px;box-shadow:var(--ph-shadow)}.ph-empty-title{font-size:21px;font-weight:750;letter-spacing:-.04em}.ph-empty-text{font-size:11px;line-height:1.65;color:var(--ph-sub);margin:10px 0 19px}.ph-empty-actions{display:flex;justify-content:center;gap:8px}",
      ".ph-drawer-backdrop{position:absolute;inset:0;background:rgba(15,23,42,.18);z-index:20;animation:ph-fade .18s ease-out}.ph-drawer{position:absolute;top:0;right:0;bottom:0;width:min(480px,94vw);background:var(--ph-paper);box-shadow:var(--ph-shadow);z-index:21;display:flex;flex-direction:column;animation:ph-slide .24s cubic-bezier(.2,.8,.2,1)}.ph-drawer-head{padding:21px 22px 16px;border-bottom:1px solid var(--ph-line)}.ph-drawer-title-row{display:flex;align-items:flex-start;gap:10px}.ph-drawer-title{font-size:18px;font-weight:740;letter-spacing:-.03em;flex:1}.ph-icon-btn{border:0;background:transparent;color:var(--ph-sub);font-size:17px;cursor:pointer;padding:0 3px}.ph-drawer-actions{display:flex;gap:7px;margin-top:14px}.ph-drawer-body{padding:18px 22px 38px;overflow:auto}.ph-detail-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:18px}.ph-detail-label{font-size:9px;color:var(--ph-sub);margin-bottom:4px}.ph-detail-value{font-size:11px;font-weight:620}.ph-risk-box{border-left:3px solid;padding:11px 12px;background:var(--ph-bg);border-radius:0 8px 8px 0;margin-bottom:18px}.ph-risk-reason{font-size:10px;color:var(--ph-sub);margin-top:5px}.ph-detail-section{padding-top:16px;margin-top:16px;border-top:1px solid var(--ph-line)}.ph-detail-section-title{font-size:11px;font-weight:720;margin-bottom:10px}.ph-inline-form{display:flex;gap:7px;margin-bottom:10px}.ph-inline-form input,.ph-inline-form select{flex:1;min-width:0;height:31px;border:1px solid var(--ph-line);border-radius:7px;background:var(--ph-bg);color:var(--ph-ink);padding:0 8px;font-size:10px;outline:none}.ph-history{position:relative;padding-left:13px}.ph-history:before{content:'';position:absolute;left:3px;top:7px;bottom:7px;width:1px;background:var(--ph-line)}.ph-history-item{position:relative;padding:0 0 13px 10px}.ph-history-item:before{content:'';position:absolute;left:-13px;top:5px;width:7px;height:7px;border-radius:50%;background:var(--ph-accent);box-shadow:0 0 0 3px var(--ph-paper)}.ph-history-text{font-size:10px;line-height:1.55}.ph-history-meta{font-size:8px;color:var(--ph-sub);margin-top:3px}.ph-tags{display:flex;gap:5px;flex-wrap:wrap}.ph-tag{font-size:9px;padding:3px 6px;border-radius:5px;background:var(--ph-soft);color:var(--ph-sub)}",
      ".ph-modal-backdrop{position:absolute;inset:0;background:rgba(15,23,42,.28);z-index:30;display:grid;place-items:center;padding:20px;animation:ph-fade .16s ease-out}.ph-modal{width:min(610px,96vw);max-height:min(780px,92vh);background:var(--ph-paper);border:1px solid var(--ph-line);border-radius:14px;box-shadow:var(--ph-shadow);display:flex;flex-direction:column;animation:ph-pop .2s ease-out}.ph-modal-head{display:flex;align-items:center;padding:17px 19px;border-bottom:1px solid var(--ph-line)}.ph-modal-title{font-size:14px;font-weight:730;flex:1}.ph-modal-body{padding:18px 19px;overflow:auto}.ph-modal-foot{display:flex;justify-content:flex-end;gap:8px;padding:13px 19px;border-top:1px solid var(--ph-line)}.ph-form-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.ph-field{display:flex;flex-direction:column;gap:5px}.ph-field.full{grid-column:1/-1}.ph-field label{font-size:9px;font-weight:680;color:var(--ph-sub)}.ph-field input,.ph-field select,.ph-field textarea{border:1px solid var(--ph-line);border-radius:8px;background:var(--ph-bg);color:var(--ph-ink);padding:8px 9px;font-size:11px;outline:none;font-family:inherit}.ph-field input,.ph-field select{height:34px;box-sizing:border-box}.ph-field textarea{min-height:76px;resize:vertical}.ph-field input:focus,.ph-field textarea:focus,.ph-field select:focus{border-color:var(--ph-accent);box-shadow:0 0 0 3px var(--ph-accent-soft)}.ph-plan-item{padding:11px 0;border-top:1px solid var(--ph-line);font-size:11px;line-height:1.5}.ph-plan-item:first-child{border-top:0}.ph-plan-warning{font-size:10px;color:#b45309;padding:6px 0}.ph-pre{white-space:pre-wrap;font-size:11px;line-height:1.65;color:var(--ph-sub);background:var(--ph-bg);padding:14px;border-radius:9px;max-height:460px;overflow:auto}",
      ".ph-toast-undo{position:absolute;left:50%;bottom:18px;transform:translateX(-50%);z-index:25;background:var(--ph-ink);color:var(--ph-paper);border-radius:9px;padding:9px 11px 9px 14px;display:flex;align-items:center;gap:13px;box-shadow:var(--ph-shadow);font-size:10px;animation:ph-pop .2s ease-out}.ph-toast-undo button{border:0;background:transparent;color:#8bb1ff;font-size:10px;font-weight:700;cursor:pointer}",
      ".ph-loading{height:100%;display:grid;place-items:center;color:var(--ph-sub);font-size:11px}.ph-spinner{width:20px;height:20px;border:2px solid var(--ph-line);border-top-color:var(--ph-accent);border-radius:50%;animation:ph-spin .7s linear infinite;margin:0 auto 9px}.ph-error{margin:30px auto;max-width:560px;border-left:3px solid #c2413b;background:var(--ph-paper);padding:15px;font-size:11px;line-height:1.6}",
      "@keyframes ph-spin{to{transform:rotate(360deg)}}@keyframes ph-rise{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:none}}@keyframes ph-view{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}@keyframes ph-slide{from{transform:translateX(24px);opacity:.7}to{transform:none;opacity:1}}@keyframes ph-fade{from{opacity:0}to{opacity:1}}@keyframes ph-pop{from{opacity:0;transform:scale(.98)}to{opacity:1;transform:scale(1)}}",
      "@media(max-width:980px){.ph-shell{grid-template-columns:182px minmax(0,1fr)}.ph-kpis{grid-template-columns:repeat(3,1fr)}.ph-kpi:nth-child(3){border-right:0}.ph-kpi:nth-child(-n+3){border-bottom:1px solid var(--ph-line)}.ph-overview-grid{grid-template-columns:1fr}.ph-top{padding:0 16px}.ph-content{padding:18px 16px}.ph-ai,.ph-tabs{padding-left:16px;padding-right:16px}}",
      "@media(max-width:720px){.ph-shell{grid-template-columns:1fr}.ph-sidebar{display:none}.ph-title-wrap{min-width:auto}.ph-title{font-size:15px}.ph-top{height:auto;min-height:62px;flex-wrap:wrap;padding-top:10px;padding-bottom:10px}.ph-search{order:3;max-width:none;flex-basis:100%}.ph-ai-label,.ph-ai-source{display:none}.ph-kpis{grid-template-columns:repeat(2,1fr)}.ph-kpi:nth-child(2n){border-right:0}.ph-kpi:nth-child(-n+4){border-bottom:1px solid var(--ph-line)}.ph-kpi:nth-child(3){border-right:1px solid var(--ph-line)}.ph-form-grid{grid-template-columns:1fr}.ph-field.full{grid-column:auto}.ph-detail-grid{grid-template-columns:1fr 1fr}}",
      "@media(prefers-reduced-motion:reduce){.ph-root *{animation:none!important;transition:none!important}}",
    ].join("");
    document.head.appendChild(style);
  }

  installStyles();

  function apiFetch(path, options) {
    var opts = options || {};
    var apiPath = "/project-hub" + path;
    var token = host.getApiToken ? host.getApiToken() : "";
    var headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    if (token) headers.Authorization = "Bearer " + token;
    var request = {
      method: opts.method || "GET",
      headers: headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
    };
    // `host.fetch` is the preferred desktop bridge: it resolves the absolute
    // backend URL for the tauri:// origin and injects managed-runtime auth.
    var responsePromise = typeof host.fetch === "function"
      ? host.fetch(apiPath, request)
      : fetch(host.getApiUrl(apiPath), request);
    return responsePromise.then(function (response) {
      if (!response.ok) {
        return response.json().catch(function () { return {}; }).then(function (body) {
          var error = new Error(body.detail || "HTTP " + response.status);
          error.status = response.status;
          throw error;
        });
      }
      var type = response.headers.get("content-type") || "";
      return type.indexOf("application/json") >= 0 ? response.json() : response.text();
    });
  }

  function initials(name) {
    var value = String(name || "未").trim();
    return value.slice(0, 1).toUpperCase();
  }

  function dateLabel(value) {
    if (!value) return "未排期";
    return String(value).slice(5).replace("-", "/");
  }

  function relativeDate(value) {
    if (!value) return "未排期";
    var today = new Date();
    today.setHours(0, 0, 0, 0);
    var due = new Date(value + "T00:00:00");
    var days = Math.round((due - today) / 86400000);
    if (days < 0) return "逾期 " + Math.abs(days) + " 天";
    if (days === 0) return "今天";
    if (days === 1) return "明天";
    return days + " 天后";
  }

  function riskMeta(project) {
    return RISK_META[(project.risk && project.risk.primary) || "normal"] || RISK_META.normal;
  }

  function RiskBadge(props) {
    var meta = riskMeta(props.project);
    return h("span", { className: "ph-risk", style: { color: meta.color, background: meta.bg } }, meta.label);
  }

  function Progress(props) {
    return h("div", { className: "ph-progress", title: props.value + "%" }, h("span", { style: { width: Math.max(0, Math.min(100, props.value || 0)) + "%" } }));
  }

  function Button(props) {
    return h(
      "button",
      {
        type: props.type || "button",
        className: "ph-button" + (props.kind ? " " + props.kind : "") + (props.small ? " small" : ""),
        onClick: props.onClick,
        disabled: props.disabled,
        title: props.title,
      },
      props.children,
    );
  }

  function ProjectCard(props) {
    var project = props.project;
    return h(
      "article",
      { className: "ph-project-card", onClick: function () { props.onOpen(project.id); } },
      h("div", { className: "ph-card-top" }, h("div", { className: "ph-card-title" }, project.name), h(RiskBadge, { project: project })),
      h("div", { className: "ph-card-summary" }, project.summary || "暂无项目说明"),
      h(Progress, { value: project.progress }),
      h(
        "div",
        { className: "ph-card-foot", style: { marginTop: 10 } },
        h("span", { className: "ph-avatar" }, initials(project.owner)),
        h("span", { className: "ph-card-owner" }, project.owner || "未指定", " · ", dateLabel(project.due_date)),
        h("span", { className: "ph-card-progress" }, project.progress, "%"),
      ),
    );
  }

  function EmptyState(props) {
    return h(
      "div",
      { className: "ph-empty" },
      h(
        "div",
        { className: "ph-empty-inner" },
        h("div", { className: "ph-empty-mark" }, "⌁"),
        h("div", { className: "ph-empty-title" }, "建立你的项目视野"),
        h("div", { className: "ph-empty-text" }, "把正在推进的项目、关键进展和待跟进放到同一个工作台。数据保存在本机 SQLite，不会因为刷新或插件升级丢失。"),
        h("div", { className: "ph-empty-actions" }, h(Button, { kind: "primary", onClick: props.onCreate }, "新建项目"), h(Button, { onClick: props.onSeed }, "生成示例数据")),
      ),
    );
  }

  function Kpi(props) {
    return h("div", { className: "ph-kpi" }, h("div", { className: "ph-kpi-value" }, props.value), h("div", { className: "ph-kpi-label" }, props.label));
  }

  function ActionRows(props) {
    if (!props.items.length) return h("div", { style: { fontSize: 10, color: "var(--ph-sub)", padding: "12px 0" } }, "当前没有需要处理的项目");
    return h(
      "div",
      { className: "ph-action-list" },
      props.items.map(function (project) {
        var meta = riskMeta(project);
        return h(
          "div",
          { key: project.id, className: "ph-action-row", onClick: function () { props.onOpen(project.id); } },
          h("span", { className: "ph-dot", style: { background: meta.color } }),
          h("div", null, h("div", { className: "ph-action-name" }, project.name), h("div", { className: "ph-action-meta" }, project.module, " · ", project.owner || "未指定", " · ", project.open_todo_count, " 项待跟进")),
          h("div", { className: "ph-action-side" }, relativeDate(project.due_date)),
        );
      }),
    );
  }

  function Overview(props) {
    var data = props.data.summary;
    var projects = props.projects;
    var attention = projects.filter(function (project) { return ["overdue", "blocked", "urgent", "slipping"].indexOf(project.risk.primary) >= 0; }).slice(0, 8);
    var due = projects.filter(function (project) { return project.risk.days_left !== null && project.risk.days_left >= 0 && project.risk.days_left <= 7 && project.status !== "已完成"; }).slice(0, 7);
    var riskCounts = {};
    projects.forEach(function (project) { riskCounts[project.risk.primary] = (riskCounts[project.risk.primary] || 0) + 1; });
    var maxRisk = Math.max.apply(null, Object.keys(RISK_META).map(function (key) { return riskCounts[key] || 0; }).concat([1]));
    var queryState = React.useState("");
    var question = queryState[0];
    var setQuestion = queryState[1];
    var answerState = React.useState("");
    var answer = answerState[0];
    var setAnswer = answerState[1];
    var askingState = React.useState(false);
    var asking = askingState[0];
    var setAsking = askingState[1];

    function ask() {
      if (!question.trim()) return;
      setAsking(true);
      apiFetch("/query", { method: "POST", body: { question: question } })
        .then(function (result) { setAnswer(result.answer); })
        .catch(function (error) { setAnswer(error.message); })
        .finally(function () { setAsking(false); });
    }

    return h(
      "div",
      null,
      h("div", { className: "ph-kpis" },
        h(Kpi, { label: "项目总数", value: data.project_count }),
        h(Kpi, { label: "需要关注", value: data.attention_count }),
        h(Kpi, { label: "待跟进", value: data.open_todo_count }),
        h(Kpi, { label: "本周到期", value: data.due_this_week_count }),
        h(Kpi, { label: "平均进度", value: data.average_progress + "%" }),
        h(Kpi, { label: "未排期", value: data.unscheduled_count }),
      ),
      h(
        "div",
        { className: "ph-overview-grid" },
        h(
          "section",
          { className: "ph-panel" },
          h("div", { className: "ph-section-title" }, h("span", null, "需要马上处理", h("span", { className: "ph-section-sub" }, attention.length + " 项"))),
          h(ActionRows, { items: attention, onOpen: props.onOpen }),
        ),
        h(
          "section",
          { className: "ph-panel" },
          h("div", { className: "ph-section-title" }, "问一句"),
          h("div", { className: "ph-question" }, h("input", { value: question, onChange: function (event) { setQuestion(event.target.value); }, onKeyDown: function (event) { if (event.key === "Enter") ask(); }, placeholder: "哪些项目这周到期？" }), h(Button, { small: true, onClick: ask, disabled: asking }, asking ? "查询中" : "查询")),
          answer ? h("div", { className: "ph-answer" }, answer) : null,
          h("div", { className: "ph-section-title", style: { marginTop: 12 } }, "风险分布"),
          Object.keys(RISK_META).map(function (key) {
            if (!riskCounts[key]) return null;
            var meta = RISK_META[key];
            return h("div", { className: "ph-bar-row", key: key }, h("span", null, meta.label), h("div", { className: "ph-bar" }, h("span", { style: { width: Math.round(riskCounts[key] / maxRisk * 100) + "%", background: meta.color } })), h("b", null, riskCounts[key]));
          }),
        ),
        h(
          "section",
          { className: "ph-panel", style: { gridColumn: "1/-1" } },
          h("div", { className: "ph-section-title" }, h("span", null, "七天内到期", h("span", { className: "ph-section-sub" }, due.length + " 项"))),
          h(ActionRows, { items: due, onOpen: props.onOpen }),
        ),
      ),
    );
  }

  function ModuleBoard(props) {
    var groups = {};
    props.projects.forEach(function (project) { (groups[project.module] = groups[project.module] || []).push(project); });
    return h("div", null, Object.keys(groups).sort().map(function (moduleName) {
      var items = groups[moduleName];
      var attention = items.filter(function (project) { return project.risk.rank <= 3; }).length;
      var avg = items.length ? Math.round(items.reduce(function (sum, item) { return sum + item.progress; }, 0) / items.length) : 0;
      return h("section", { className: "ph-module-section", key: moduleName },
        h("div", { className: "ph-module-head" }, h("span", { className: "ph-module-name" }, moduleName), h("span", { className: "ph-module-stats" }, items.length, " 个项目 · ", attention, " 个需关注 · 平均进度 ", avg, "%")),
        h("div", { className: "ph-card-grid" }, items.map(function (project) { return h(ProjectCard, { key: project.id, project: project, onOpen: props.onOpen }); })),
      );
    }));
  }

  function StatusBoard(props) {
    return h("div", { style: { overflowX: "auto" } }, h("div", { className: "ph-kanban" }, STATUS_ORDER.map(function (status) {
      var items = props.projects.filter(function (project) { return project.status === status; });
      return h("section", { className: "ph-kanban-col", key: status }, h("div", { className: "ph-kanban-head" }, h("span", null, status), h("span", { className: "ph-kanban-count" }, items.length)), items.map(function (project) { return h(ProjectCard, { key: project.id, project: project, onOpen: props.onOpen }); }));
    })));
  }

  function ListView(props) {
    return h("div", { style: { overflowX: "auto" } }, h("div", { className: "ph-table" },
      h("div", { className: "ph-tr header" }, h("span", null, "项目"), h("span", null, "模块"), h("span", null, "状态"), h("span", null, "进度"), h("span", null, "截止"), h("span", null, "风险"), h("span", null, "待跟进")),
      props.projects.map(function (project) {
        return h("div", { className: "ph-tr", key: project.id, onClick: function () { props.onOpen(project.id); } },
          h("span", { className: "ph-td-name" }, project.name),
          h("span", null, project.module),
          h("span", null, project.status),
          h("span", null, h("div", { style: { display: "grid", gridTemplateColumns: "1fr 30px", gap: 7, alignItems: "center" } }, h(Progress, { value: project.progress }), h("b", null, project.progress + "%"))),
          h("span", null, project.due_date || "未排期", " · ", relativeDate(project.due_date)),
          h("span", null, h(RiskBadge, { project: project })),
          h("span", null, project.open_todo_count, " 项"),
        );
      }),
    ));
  }

  function isoLocal(day) {
    var year = day.getFullYear();
    var month = String(day.getMonth() + 1).padStart(2, "0");
    var date = String(day.getDate()).padStart(2, "0");
    return year + "-" + month + "-" + date;
  }

  function CalendarView(props) {
    var initial = new Date();
    var monthState = React.useState(new Date(initial.getFullYear(), initial.getMonth(), 1));
    var month = monthState[0];
    var setMonth = monthState[1];
    var start = new Date(month.getFullYear(), month.getMonth(), 1);
    var mondayOffset = (start.getDay() + 6) % 7;
    var gridStart = new Date(start);
    gridStart.setDate(gridStart.getDate() - mondayOffset);
    var days = [];
    for (var i = 0; i < 42; i += 1) {
      var day = new Date(gridStart);
      day.setDate(gridStart.getDate() + i);
      days.push(day);
    }
    var today = isoLocal(new Date());
    return h("div", { className: "ph-calendar-wrap" },
      h("div", { className: "ph-calendar-head" },
        h("div", null, h(Button, { small: true, onClick: function () { setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1)); } }, "←"), " ", h(Button, { small: true, onClick: function () { setMonth(new Date()); } }, "今天")),
        h("div", { className: "ph-calendar-title" }, month.getFullYear(), " 年 ", month.getMonth() + 1, " 月"),
        h(Button, { small: true, onClick: function () { setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1)); } }, "→"),
      ),
      h("div", { className: "ph-weekdays" }, ["周一", "周二", "周三", "周四", "周五", "周六", "周日"].map(function (label) { return h("div", { className: "ph-weekday", key: label }, label); })),
      h("div", { className: "ph-calendar" }, days.map(function (day) {
        var key = isoLocal(day);
        var items = props.projects.filter(function (project) { return project.due_date === key; });
        props.projects.forEach(function (project) {
          project.todos.forEach(function (todo) {
            if (!todo.done && todo.due_date === key) items.push({ id: project.id + ":" + todo.id, projectId: project.id, name: "↳ " + todo.title, risk: project.risk });
          });
        });
        var className = "ph-day" + (day.getMonth() !== month.getMonth() ? " muted" : "") + (key === today ? " today" : "");
        return h("div", { className: className, key: key }, h("div", { className: "ph-day-num" }, day.getDate()), items.slice(0, 4).map(function (item) {
          var meta = riskMeta(item);
          return h("div", { className: "ph-cal-item", key: item.id, style: { borderColor: meta.color }, onClick: function () { props.onOpen(item.projectId || item.id); } }, item.name);
        }), items.length > 4 ? h("div", { style: { fontSize: 8, color: "var(--ph-sub)", marginTop: 3 } }, "+", items.length - 4, " 项") : null);
      })),
    );
  }

  function TimelineView(props) {
    var now = new Date();
    now.setHours(0, 0, 0, 0);
    var start = new Date(now);
    start.setDate(start.getDate() - 21);
    var end = new Date(now);
    end.setDate(end.getDate() + 69);
    var total = Math.max(1, Math.round((end - start) / 86400000));
    function pct(value) { return Math.max(0, Math.min(100, (new Date(value + "T00:00:00") - start) / 86400000 / total * 100)); }
    var ticks = [];
    for (var i = 0; i <= 9; i += 1) {
      var tick = new Date(start);
      tick.setDate(start.getDate() + Math.round(total * i / 9));
      ticks.push({ left: i / 9 * 100, label: (tick.getMonth() + 1) + "/" + tick.getDate() });
    }
    var todayPct = (now - start) / 86400000 / total * 100;
    return h("div", { style: { overflowX: "auto" } }, h("div", { className: "ph-timeline" },
      h("div", { className: "ph-timeline-head" }, h("div", { className: "ph-time-label" }, "项目 / 90 天窗口"), h("div", { className: "ph-time-scale" }, ticks.map(function (tick, index) { return h("span", { className: "ph-time-tick", key: index, style: { left: tick.left + "%" } }, tick.label); }))),
      props.projects.map(function (project) {
        var from = project.started_on || project.due_date;
        var to = project.due_date || project.started_on;
        var left = from ? pct(from) : 0;
        var right = to ? pct(to) : left + 2;
        var meta = riskMeta(project);
        return h("div", { className: "ph-time-row", key: project.id, onClick: function () { props.onOpen(project.id); } }, h("div", { className: "ph-time-name" }, project.name), h("div", { className: "ph-time-track" }, h("span", { className: "ph-today-line", style: { left: todayPct + "%" } }), h("span", { className: "ph-time-bar", style: { left: left + "%", width: Math.max(1.5, right - left) + "%", background: meta.color }, title: (from || "未排期") + " → " + (to || "未排期") })));
      }),
    ));
  }

  function TodosView(props) {
    var today = isoLocal(new Date());
    var now = new Date(today + "T00:00:00");
    var week = new Date(now);
    week.setDate(week.getDate() + 7);
    var groups = { overdue: [], today: [], week: [], later: [], unscheduled: [] };
    props.projects.forEach(function (project) {
      project.todos.forEach(function (todo) {
        if (todo.done) return;
        var item = Object.assign({}, todo, { project: project });
        if (!todo.due_date) groups.unscheduled.push(item);
        else if (todo.due_date < today) groups.overdue.push(item);
        else if (todo.due_date === today) groups.today.push(item);
        else if (new Date(todo.due_date + "T00:00:00") <= week) groups.week.push(item);
        else groups.later.push(item);
      });
    });
    var labels = { overdue: "已逾期", today: "今天到期", week: "未来七天", later: "更晚", unscheduled: "未排期" };
    var keys = ["overdue", "today", "week", "later", "unscheduled"];
    if (!keys.some(function (key) { return groups[key].length; })) return h("div", { className: "ph-empty", style: { minHeight: 360 } }, h("div", { className: "ph-empty-inner" }, h("div", { className: "ph-empty-title", style: { fontSize: 17 } }, "待跟进已清空"), h("div", { className: "ph-empty-text" }, "当前筛选范围内没有未完成事项。")));
    return h("div", null, keys.map(function (key) {
      if (!groups[key].length) return null;
      return h("section", { className: "ph-todo-group", key: key }, h("div", { className: "ph-todo-group-title" }, labels[key], " · ", groups[key].length), groups[key].map(function (todo) {
        return h("div", { className: "ph-todo-row", key: todo.id },
          h("button", { className: "ph-check", title: "标记完成", onClick: function () { props.onComplete(todo); } }),
          h("div", { className: "ph-todo-title" }, todo.title),
          h("div", { className: "ph-todo-project", onClick: function () { props.onOpen(todo.project.id); } }, todo.project.name),
          h("div", { className: "ph-todo-due" }, todo.due_date || "未排期"),
        );
      }));
    }));
  }

  function Modal(props) {
    return h("div", { className: "ph-modal-backdrop", onMouseDown: function (event) { if (event.target === event.currentTarget && props.onClose) props.onClose(); } }, h("div", { className: "ph-modal" },
      h("div", { className: "ph-modal-head" }, h("div", { className: "ph-modal-title" }, props.title), h("button", { className: "ph-icon-btn", onClick: props.onClose }, "×")),
      h("div", { className: "ph-modal-body" }, props.children),
      props.footer === false ? null : h("div", { className: "ph-modal-foot" }, props.footer),
    ));
  }

  function Field(props) {
    return h("div", { className: "ph-field" + (props.full ? " full" : "") }, h("label", null, props.label), props.children);
  }

  function ProjectModal(props) {
    var project = props.project;
    var formState = React.useState(function () { return project ? {
      name: project.name, module: project.module, status: project.status, owner: project.owner,
      started_on: project.started_on, due_date: project.due_date, progress: project.progress,
      link: project.link, summary: project.summary, tags: (project.tags || []).join("，"),
    } : { name: "", module: props.defaultModule || "公司项目", status: "进行中", owner: "", started_on: "", due_date: "", progress: 0, link: "", summary: "", tags: "" }; });
    var form = formState[0];
    var setForm = formState[1];
    var savingState = React.useState(false);
    var saving = savingState[0];
    var setSaving = savingState[1];
    function set(name, value) { setForm(function (previous) { var next = Object.assign({}, previous); next[name] = value; return next; }); }
    function submit() {
      if (!form.name.trim()) { if (message) message.warning("请填写项目名称"); return; }
      setSaving(true);
      props.onSave(Object.assign({}, form, { progress: Number(form.progress), tags: form.tags.split(/[，,]/).map(function (item) { return item.trim(); }).filter(Boolean) })).finally(function () { setSaving(false); });
    }
    var moduleOptions = Array.from(new Set((props.modules || []).concat([form.module || "其他项目"])));
    return h(Modal, { title: project ? "编辑项目" : "新建项目", onClose: props.onClose, footer: [h(Button, { key: "cancel", onClick: props.onClose }, "取消"), h(Button, { key: "save", kind: "primary", onClick: submit, disabled: saving }, saving ? "保存中…" : "保存")] },
      h("div", { className: "ph-form-grid" },
        h(Field, { label: "项目名称", full: true }, h("input", { value: form.name, onChange: function (e) { set("name", e.target.value); }, autoFocus: true })),
        h(Field, { label: "模块" }, h("input", { value: form.module, list: "ph-modules", onChange: function (e) { set("module", e.target.value); } }), h("datalist", { id: "ph-modules" }, moduleOptions.map(function (item) { return h("option", { value: item, key: item }); }))),
        h(Field, { label: "状态" }, h("select", { value: form.status, onChange: function (e) { set("status", e.target.value); } }, STATUS_ORDER.map(function (item) { return h("option", { value: item, key: item }, item); }))),
        h(Field, { label: "负责人" }, h("input", { value: form.owner, onChange: function (e) { set("owner", e.target.value); } })),
        h(Field, { label: "进度（%）" }, h("input", { type: "number", min: 0, max: 100, value: form.progress, onChange: function (e) { set("progress", e.target.value); } })),
        h(Field, { label: "开始日期" }, h("input", { type: "date", value: form.started_on, onChange: function (e) { set("started_on", e.target.value); } })),
        h(Field, { label: "截止日期" }, h("input", { type: "date", value: form.due_date, onChange: function (e) { set("due_date", e.target.value); } })),
        h(Field, { label: "标签（逗号分隔）", full: true }, h("input", { value: form.tags, onChange: function (e) { set("tags", e.target.value); } })),
        h(Field, { label: "相关链接", full: true }, h("input", { value: form.link, placeholder: "https://…", onChange: function (e) { set("link", e.target.value); } })),
        h(Field, { label: "项目说明", full: true }, h("textarea", { value: form.summary, onChange: function (e) { set("summary", e.target.value); } })),
      ),
    );
  }

  function ProjectDrawer(props) {
    var project = props.project;
    var updateState = React.useState("");
    var updateText = updateState[0];
    var setUpdateText = updateState[1];
    var todoState = React.useState("");
    var todoText = todoState[0];
    var setTodoText = todoState[1];
    var meta = riskMeta(project);
    function addUpdate() { if (!updateText.trim()) return; props.onAddUpdate(project.id, updateText).then(function () { setUpdateText(""); }); }
    function addTodo() { if (!todoText.trim()) return; props.onAddTodo(project.id, todoText).then(function () { setTodoText(""); }); }
    return h(React.Fragment, null,
      h("div", { className: "ph-drawer-backdrop", onClick: props.onClose }),
      h("aside", { className: "ph-drawer" },
        h("div", { className: "ph-drawer-head" },
          h("div", { className: "ph-drawer-title-row" }, h("div", { className: "ph-drawer-title" }, project.name), h("button", { className: "ph-icon-btn", onClick: props.onClose }, "×")),
          h("div", { className: "ph-drawer-actions" }, h(Button, { small: true, onClick: props.onEdit }, "编辑"), h(Button, { small: true, onClick: function () { props.onReport("status", project.id); } }, "状态汇报"), h(Button, { small: true, kind: "danger", onClick: props.onDelete }, "删除")),
        ),
        h("div", { className: "ph-drawer-body" },
          h("div", { className: "ph-detail-grid" },
            [["模块", project.module], ["状态", project.status], ["负责人", project.owner || "未指定"], ["进度", project.progress + "%"], ["开始", project.started_on || "未填写"], ["截止", project.due_date || "未排期"]].map(function (pair) { return h("div", { key: pair[0] }, h("div", { className: "ph-detail-label" }, pair[0]), h("div", { className: "ph-detail-value" }, pair[1])); }),
          ),
          h("div", { className: "ph-risk-box", style: { borderColor: meta.color } }, h(RiskBadge, { project: project }), h("div", { className: "ph-risk-reason" }, project.risk.reason, project.risk.signals.length > 1 ? "；同时存在「" + project.risk.signals.slice(1).map(function (key) { return RISK_META[key].label; }).join("、") + "」" : "")),
          project.summary ? h("div", { style: { fontSize: 11, lineHeight: 1.7, color: "var(--ph-sub)" } }, project.summary) : null,
          project.tags && project.tags.length ? h("div", { className: "ph-tags", style: { marginTop: 11 } }, project.tags.map(function (tag) { return h("span", { className: "ph-tag", key: tag }, tag); })) : null,
          h("section", { className: "ph-detail-section" },
            h("div", { className: "ph-detail-section-title" }, "待跟进 · ", project.open_todo_count),
            h("div", { className: "ph-inline-form" }, h("input", { value: todoText, onChange: function (e) { setTodoText(e.target.value); }, onKeyDown: function (e) { if (e.key === "Enter") addTodo(); }, placeholder: "新增待跟进事项" }), h(Button, { small: true, onClick: addTodo }, "添加")),
            project.todos.map(function (todo) { return h("div", { className: "ph-todo-row", style: { gridTemplateColumns: "24px minmax(0,1fr) 75px" }, key: todo.id }, h("button", { className: "ph-check", style: todo.done ? { background: "var(--ph-accent)", borderColor: "var(--ph-accent)" } : {}, onClick: function () { props.onToggleTodo(todo); } }), h("div", { className: "ph-todo-title", style: todo.done ? { textDecoration: "line-through", color: "var(--ph-sub)" } : {} }, todo.title), h("div", { className: "ph-todo-due" }, todo.due_date || "未排期")); }),
          ),
          h("section", { className: "ph-detail-section" },
            h("div", { className: "ph-detail-section-title" }, "进展记录"),
            h("div", { className: "ph-inline-form" }, h("input", { value: updateText, onChange: function (e) { setUpdateText(e.target.value); }, onKeyDown: function (e) { if (e.key === "Enter") addUpdate(); }, placeholder: "记录今天的关键进展" }), h(Button, { small: true, onClick: addUpdate }, "记录")),
            h("div", { className: "ph-history" }, project.updates.length ? project.updates.map(function (update) { return h("div", { className: "ph-history-item", key: update.id }, h("div", { className: "ph-history-text" }, update.text), h("div", { className: "ph-history-meta" }, update.kind, " · ", String(update.created_at).replace("T", " ").slice(0, 16))); }) : h("div", { style: { fontSize: 10, color: "var(--ph-sub)" } }, "还没有进展记录。")),
          ),
        ),
      ),
    );
  }

  function PlanModal(props) {
    var plan = props.result.plan;
    var operations = plan.operations || [];
    return h(Modal, { title: plan.intent === "query" ? "查询结果" : "确认 AI 变更计划", onClose: props.onClose, footer: plan.intent === "query" ? [h(Button, { key: "close", kind: "primary", onClick: props.onClose }, "知道了")] : [h(Button, { key: "cancel", onClick: props.onClose }, "取消"), h(Button, { key: "apply", kind: "accent", onClick: props.onApply, disabled: !operations.length || props.applying }, props.applying ? "执行中…" : "确认执行 " + operations.length + " 项")] },
      h("div", { style: { fontSize: 10, color: "var(--ph-sub)", marginBottom: 9 } }, "解析来源：", props.result.source === "llm" ? "宿主模型" : "本地规则", " · 数据修订 ", props.result.revision),
      plan.reply ? h("div", { className: "ph-answer" }, plan.reply) : null,
      operations.map(function (operation, index) { return h("div", { className: "ph-plan-item", key: index }, h("b", null, index + 1, ". "), operation.preview); }),
      (plan.warnings || []).map(function (warning, index) { return h("div", { className: "ph-plan-warning", key: index }, "注意：", warning); }),
      !operations.length && plan.intent !== "query" ? h("div", { className: "ph-answer" }, "没有可安全执行的变更。请补充项目名称或操作内容后重试。") : null,
    );
  }

  function ReportModal(props) {
    return h(Modal, { title: props.title, onClose: props.onClose, footer: [h(Button, { key: "copy", onClick: function () { navigator.clipboard.writeText(props.text); if (message) message.success("已复制 Markdown"); } }, "复制"), h(Button, { key: "download", kind: "primary", onClick: props.onDownload }, "下载 .md")] }, h("div", { className: "ph-pre" }, props.text));
  }

  function ReportPicker(props) {
    var choices = [
      ["weekly", "项目周报", "汇总活跃项目、最新进展和下一步行动"],
      ["risks", "风险清单", "只列出逾期、阻塞、紧急和进度风险"],
      ["meeting", "会议纪要骨架", "为每个项目预留结论、确认事项和行动项"],
      ["status", "状态汇报", "按项目输出进度、排期、风险和待跟进"],
    ];
    return h(Modal, { title: "生成项目文档", onClose: props.onClose, footer: false },
      h("div", { className: "ph-action-list" }, choices.map(function (choice) {
        return h("div", { className: "ph-action-row", key: choice[0], onClick: function () { props.onChoose(choice[0]); } },
          h("span", { className: "ph-dot", style: { background: "var(--ph-accent)" } }),
          h("div", null, h("div", { className: "ph-action-name" }, choice[1]), h("div", { className: "ph-action-meta" }, choice[2])),
          h("span", { className: "ph-action-side" }, "生成 →"),
        );
      })),
    );
  }

  function App() {
    var state = React.useState(null), data = state[0], setData = state[1];
    var loadingState = React.useState(true), loading = loadingState[0], setLoading = loadingState[1];
    var errorState = React.useState(""), error = errorState[0], setError = errorState[1];
    var viewState = React.useState("overview"), view = viewState[0], setView = viewState[1];
    var moduleState = React.useState("all"), moduleFilter = moduleState[0], setModuleFilter = moduleState[1];
    var smartState = React.useState("all"), smart = smartState[0], setSmart = smartState[1];
    var searchState = React.useState(""), search = searchState[0], setSearch = searchState[1];
    var selectedState = React.useState(""), selectedId = selectedState[0], setSelectedId = selectedState[1];
    var editState = React.useState(null), editProject = editState[0], setEditProject = editState[1];
    var aiTextState = React.useState(""), aiText = aiTextState[0], setAiText = aiTextState[1];
    var aiBusyState = React.useState(false), aiBusy = aiBusyState[0], setAiBusy = aiBusyState[1];
    var planState = React.useState(null), planResult = planState[0], setPlanResult = planState[1];
    var applyingState = React.useState(false), applying = applyingState[0], setApplying = applyingState[1];
    var undoState = React.useState(null), undoInfo = undoState[0], setUndoInfo = undoState[1];
    var reportState = React.useState(null), report = reportState[0], setReport = reportState[1];

    var load = React.useCallback(function (quiet) {
      if (!quiet) setLoading(true);
      return apiFetch("/state").then(function (result) { setData(result); setError(""); return result; }).catch(function (err) { setError(err.message); throw err; }).finally(function () { setLoading(false); });
    }, []);

    React.useEffect(function () { load(false); }, [load]);

    function handleError(err) {
      if (err.status === 409) {
        if (message) message.warning("数据已在其他窗口更新，已重新加载");
        load(true);
      } else if (message) message.error(err.message);
    }

    function mutate(path, options) {
      return apiFetch(path, options).then(function (result) {
        if (result.operation_id) setUndoInfo({ operationId: result.operation_id, revision: result.revision });
        return load(true).then(function () { return result; });
      }).catch(function (err) { handleError(err); throw err; });
    }

    function createOrUpdate(fields) {
      var existing = editProject && editProject.id;
      return mutate(existing ? "/projects/" + encodeURIComponent(existing) : "/projects", { method: existing ? "PATCH" : "POST", body: Object.assign({ revision: data.revision }, fields) }).then(function () { setEditProject(null); });
    }

    function seed() { return mutate("/seed", { method: "POST", body: { revision: data.revision, force: true } }); }
    function clearAll() {
      if (!window.confirm("确定清空项目总控台的全部项目、进展和待跟进吗？清空后可立即撤销。")) return;
      mutate("/clear", { method: "POST", body: { revision: data.revision } }).then(function () { setSelectedId(""); });
    }
    function addUpdate(projectId, text) { return mutate("/projects/" + encodeURIComponent(projectId) + "/updates", { method: "POST", body: { revision: data.revision, kind: "progress", text: text } }); }
    function addTodo(projectId, title) { return mutate("/projects/" + encodeURIComponent(projectId) + "/todos", { method: "POST", body: { revision: data.revision, title: title } }); }
    function toggleTodo(todo) { return mutate("/todos/" + encodeURIComponent(todo.id), { method: "PATCH", body: { revision: data.revision, done: !todo.done } }); }
    function deleteProject(project) {
      if (!window.confirm("确定删除项目「" + project.name + "」及其进展、待跟进吗？")) return;
      mutate("/projects/" + encodeURIComponent(project.id) + "?revision=" + data.revision, { method: "DELETE" }).then(function () { setSelectedId(""); });
    }
    function completeTodo(todo) { toggleTodo(todo); }

    function plan() {
      if (!aiText.trim() || !data) return;
      setAiBusy(true);
      apiFetch("/ai/plan", { method: "POST", body: { instruction: aiText, revision: data.revision } }).then(function (result) { setPlanResult(result); }).catch(handleError).finally(function () { setAiBusy(false); });
    }
    function applyPlan() {
      setApplying(true);
      apiFetch("/ai/apply", { method: "POST", body: { plan_id: planResult.plan_id, revision: data.revision } }).then(function (result) {
        setPlanResult(null); setAiText("");
        if (result.operation_id) setUndoInfo({ operationId: result.operation_id, revision: result.revision });
        return load(true);
      }).catch(handleError).finally(function () { setApplying(false); });
    }
    function undo() {
      if (!undoInfo) return;
      apiFetch("/undo", { method: "POST", body: { operation_id: undoInfo.operationId, revision: data.revision } }).then(function () { setUndoInfo(null); return load(true); }).catch(handleError);
    }

    function openReport(kind, projectId) {
      var titles = { weekly: "项目周报", risks: "项目风险清单", meeting: "会议纪要骨架", status: "项目状态汇报" };
      apiFetch("/reports/" + kind + (projectId ? "?project_id=" + encodeURIComponent(projectId) : "")).then(function (text) { setReport({ kind: kind, title: titles[kind], text: text }); }).catch(handleError);
    }
    function downloadText(text, name) {
      var url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
      var anchor = document.createElement("a"); anchor.href = url; anchor.download = name; anchor.click(); URL.revokeObjectURL(url);
    }
    function exportAll() { apiFetch("/export").then(function (text) { downloadText(text, "project-hub.md"); }).catch(handleError); }

    if (loading && !data) return h("div", { className: "ph-root" }, h("div", { className: "ph-loading" }, h("div", null, h("div", { className: "ph-spinner" }), "正在打开项目总控台…")));
    if (error && !data) return h("div", { className: "ph-root" }, h("div", { className: "ph-error" }, h("b", null, "无法读取项目数据"), h("div", null, error), h(Button, { onClick: function () { load(false); }, small: true }, "重试")));

    var projects = data ? data.projects : [];
    var q = search.trim().toLowerCase();
    var filtered = projects.filter(function (project) {
      if (moduleFilter !== "all" && project.module !== moduleFilter) return false;
      if (smart === "attention" && project.risk.rank > 3) return false;
      if (smart === "overdue" && project.risk.signals.indexOf("overdue") < 0) return false;
      if (smart === "week" && !(project.risk.days_left !== null && project.risk.days_left >= 0 && project.risk.days_left <= 7)) return false;
      if (smart === "todos" && !project.open_todo_count) return false;
      if (smart === "done" && project.status !== "已完成") return false;
      if (!q) return true;
      var haystack = [project.name, project.module, project.owner, project.summary].concat(project.tags || []).concat(project.todos.map(function (todo) { return todo.title; })).concat(project.updates.map(function (update) { return update.text; })).join(" ").toLowerCase();
      return haystack.indexOf(q) >= 0;
    });
    var selected = projects.find(function (project) { return project.id === selectedId; });
    var moduleCounts = {};
    projects.forEach(function (project) { moduleCounts[project.module] = (moduleCounts[project.module] || 0) + 1; });

    var content;
    if (!projects.length) content = h(EmptyState, { onCreate: function () { setEditProject({}); }, onSeed: seed });
    else if (view === "overview") content = h(Overview, { data: data, projects: filtered, onOpen: setSelectedId });
    else if (view === "modules") content = h(ModuleBoard, { projects: filtered, onOpen: setSelectedId });
    else if (view === "status") content = h(StatusBoard, { projects: filtered, onOpen: setSelectedId });
    else if (view === "list") content = h(ListView, { projects: filtered, onOpen: setSelectedId });
    else if (view === "calendar") content = h(CalendarView, { projects: filtered, onOpen: setSelectedId });
    else if (view === "timeline") content = h(TimelineView, { projects: filtered, onOpen: setSelectedId });
    else content = h(TodosView, { projects: filtered, onOpen: setSelectedId, onComplete: completeTodo });

    return h("div", { className: "ph-root" },
      h("div", { className: "ph-shell" },
        h("aside", { className: "ph-sidebar" },
          h("div", { className: "ph-brand" }, h("div", { className: "ph-brand-mark" }, "⌁"), h("div", null, h("div", { className: "ph-brand-title" }, "项目总控台"), h("div", { className: "ph-brand-sub" }, "PROJECT HUB"))),
          h("div", { className: "ph-side-label" }, "模块"),
          h("button", { className: "ph-side-item" + (moduleFilter === "all" ? " active" : ""), onClick: function () { setModuleFilter("all"); } }, h("span", null, "全部项目"), h("span", { className: "ph-side-count" }, projects.length)),
          Object.keys(moduleCounts).sort().map(function (name) { return h("button", { className: "ph-side-item" + (moduleFilter === name ? " active" : ""), key: name, onClick: function () { setModuleFilter(name); } }, h("span", null, name), h("span", { className: "ph-side-count" }, moduleCounts[name])); }),
          h("div", { className: "ph-side-label" }, "智能视图"),
          [["all", "所有状态"], ["attention", "需要关注"], ["overdue", "已经逾期"], ["week", "七天内到期"], ["todos", "有待跟进"], ["done", "已完成"]].map(function (item) { var count = item[0] === "all" ? projects.length : projects.filter(function (project) { if (item[0] === "attention") return project.risk.rank <= 3; if (item[0] === "overdue") return project.risk.signals.indexOf("overdue") >= 0; if (item[0] === "week") return project.risk.days_left !== null && project.risk.days_left >= 0 && project.risk.days_left <= 7; if (item[0] === "todos") return project.open_todo_count > 0; return project.status === "已完成"; }).length; return h("button", { className: "ph-side-item" + (smart === item[0] ? " active" : ""), key: item[0], onClick: function () { setSmart(item[0]); } }, h("span", null, item[1]), h("span", { className: "ph-side-count" }, count)); }),
          h("div", { className: "ph-side-spacer" }),
          h("div", { className: "ph-data-note" }, "SQLite 本地数据库", h("br"), "修订 ", data.revision, " · ", projects.length, " 个项目", h("div", { style: { display: "flex", gap: 6, marginTop: 9 } }, h(Button, { small: true, onClick: seed }, "示例"), h(Button, { small: true, kind: "danger", onClick: clearAll, disabled: !projects.length }, "清空"))),
        ),
        h("main", { className: "ph-main" },
          h("header", { className: "ph-top" },
            h("div", { className: "ph-title-wrap" }, h("div", { className: "ph-title" }, VIEW_ITEMS.find(function (item) { return item[0] === view; })[1]), h("div", { className: "ph-scope" }, moduleFilter === "all" ? "全部模块" : moduleFilter, " · ", filtered.length, " 个项目")),
            h("div", { className: "ph-search" }, h("span", { className: "ph-search-icon" }, "⌕"), h("input", { value: search, onChange: function (event) { setSearch(event.target.value); }, placeholder: "搜索项目、负责人、标签或进展" })),
            h(Button, { onClick: exportAll, title: "导出全部项目 Markdown" }, "导出"),
            h(Button, { onClick: function () { setReport({ picker: true }); } }, "生成报告"),
            h(Button, { kind: "primary", onClick: function () { setEditProject({}); } }, "+ 新建项目"),
          ),
          h("div", { className: "ph-ai" }, h("span", { className: "ph-ai-label" }, "AI 填充"), h("input", { value: aiText, onChange: function (event) { setAiText(event.target.value); }, onKeyDown: function (event) { if (event.key === "Enter") plan(); }, placeholder: "例如：把订单结算服务重构的进度调到 80%，截止改到 2026-12-05" }), h("span", { className: "ph-ai-source" }, "先预览，确认后写入"), h(Button, { small: true, kind: "accent", onClick: plan, disabled: aiBusy || !aiText.trim() }, aiBusy ? "解析中…" : "解析")),
          h("nav", { className: "ph-tabs" }, VIEW_ITEMS.map(function (item) { return h("button", { className: "ph-tab" + (view === item[0] ? " active" : ""), key: item[0], onClick: function () { setView(item[0]); } }, item[1]); })),
          h("div", { className: "ph-content" }, h("div", { className: "ph-content-inner", key: view + moduleFilter + smart }, content)),
        ),
      ),
      selected ? h(ProjectDrawer, { project: selected, onClose: function () { setSelectedId(""); }, onEdit: function () { setEditProject(selected); }, onDelete: function () { deleteProject(selected); }, onAddUpdate: addUpdate, onAddTodo: addTodo, onToggleTodo: toggleTodo, onReport: openReport }) : null,
      editProject ? h(ProjectModal, { project: editProject.id ? editProject : null, modules: data.modules, defaultModule: moduleFilter === "all" ? "公司项目" : moduleFilter, onClose: function () { setEditProject(null); }, onSave: createOrUpdate }) : null,
      planResult ? h(PlanModal, { result: planResult, applying: applying, onApply: applyPlan, onClose: function () { setPlanResult(null); } }) : null,
      report ? (report.picker ? h(ReportPicker, { onClose: function () { setReport(null); }, onChoose: function (kind) { setReport(null); openReport(kind, ""); } }) : h(ReportModal, { title: report.title, text: report.text, onClose: function () { setReport(null); }, onDownload: function () { downloadText(report.text, "project-hub-" + report.kind + ".md"); } })) : null,
      undoInfo ? h("div", { className: "ph-toast-undo" }, h("span", null, "修改已保存 · 修订 ", data.revision), h("button", { onClick: undo }, "撤销"), h("button", { onClick: function () { setUndoInfo(null); }, style: { color: "inherit", opacity: .7 } }, "×")) : null,
    );
  }

  if (window.__PROJECT_HUB_TEST__) {
    window.__PROJECT_HUB_TEST__ = { dateLabel: dateLabel, relativeDate: relativeDate, isoLocal: isoLocal, riskMeta: riskMeta };
  }

  try {
    QP.registerRoutes("project-hub", [{ path: "/apps/project-hub", component: App, label: "项目总控台", icon: "🧭" }]);
  } catch (error) {
    console.error("[project-hub] route registration failed", error);
  }
})();
