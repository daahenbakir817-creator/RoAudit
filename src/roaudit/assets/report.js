"use strict";

(() => {
  const $ = id => document.getElementById(id);
  const report = JSON.parse($("data").textContent);
  const { findings, resolved, files, errors, rules, edges, compared } = report;
  const number = value => value.toLocaleString("en-US");
  const count = (n, term) => number(n) + " " + term + (n === 1 ? "" : "s");
  const title = text => text[0].toUpperCase() + text.slice(1);
  const filename = path => path.split("/").pop();
  const includes = (query, ...values) => values.some(value => value.toLowerCase().includes(query));

  // Text and paths in a scan may contain markup. Only create nodes through the DOM.
  function el(tag, cls, ...children) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    node.append(...children);
    return node;
  }

  function button(cls, click, ...children) {
    const node = el("button", cls, ...children);
    node.addEventListener("click", click);
    return node;
  }

  const paths = {
    lock: "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3",
    sun: "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0 M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1M18 18l1 1M5 19l1-1M18 6l1-1",
    moon: "M20.8 14.5A9 9 0 0 1 9.5 3.2a9 9 0 1 0 11.3 11.3Z",
    search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0 M15 15l6 6",
    bolt: "M14 2 4 14h7l-1 8 10-12h-7Z",
    findings: "M3 6l2 2 4-5M3 14l2 2 4-5M13 6h8m-8 8h8M3 21h18",
    files: "M3 6h7l2 3h9v12H3z M6 3h6l2 3h6",
    dependencies: "M8 3h8v6H8z M3 15h6v6H3z M15 15h6v6h-6z M12 9v3M6 15v-3h12v3",
    arrow: "M9 5l7 7-7 7",
    error: "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 0 1 19 0 M9 9l6 6M15 9l-6 6",
    warning: "M10.2 4a2 2 0 0 1 3.6 0l8 14a2 2 0 0 1-1.8 3H4a2 2 0 0 1-1.8-3Z M12 9v5m0 3v.1",
    info: "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 0 1 19 0 M12 8v.1m0 3.5V16",
    plus: "M5 12h14M12 5v14",
    check: "M4 13l5 5L20 6",
  };

  function icon(key) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    const path = document.createElementNS(ns, "path");
    svg.setAttribute("class", "icon");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    path.setAttribute("d", paths[key]);
    svg.append(path);
    return svg;
  }

  for (const placeholder of document.querySelectorAll("[data-icon]")) {
    placeholder.replaceWith(icon(placeholder.dataset.icon));
  }
  $("theme").onclick = () => {
    const root = document.documentElement;
    const dark = root.dataset.theme !== "dark";
    root.dataset.theme = dark ? "dark" : "light";
    $("theme").replaceChildren(icon(dark ? "sun" : "moon"), dark ? "Light" : "Dark");
    $("theme").setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
  };

  const severityOrder = ["error", "warning", "info"];
  const confidenceOrder = ["high", "medium", "low"];
  const effortOrder = ["small", "medium", "large"];
  const compareText = (a, b) => a < b ? -1 : a > b ? 1 : 0;
  function priority(a, b) {
    const x = rules[a.rule], y = rules[b.rule];
    return severityOrder.indexOf(x.severity) - severityOrder.indexOf(y.severity)
      || confidenceOrder.indexOf(x.confidence) - confidenceOrder.indexOf(y.confidence)
      || effortOrder.indexOf(x.effort) - effortOrder.indexOf(y.effort)
      || compareText(a.path, b.path) || a.line - b.line || a.column - b.column;
  }
  findings.sort(priority);
  resolved.sort(priority);

  const summary = new Map(files.map(f => [f.path, {
    ...f, issues: 0, peak: f.complexities.reduce((a, b) => Math.max(a, b), 0)
  }]));
  const totals = { error: 0, warning: 0, info: 0 };
  for (const f of findings) {
    if (summary.has(f.path)) summary.get(f.path).issues++;
    totals[rules[f.rule].severity]++;
  }
  const ranked = [...summary.values()].sort((a, b) =>
    b.issues - a.issues || b.peak - a.peak || compareText(a.path, b.path)
  );
  const modules = new Map();
  for (const edge of edges) {
    if (!modules.has(edge.source)) modules.set(edge.source, []);
    modules.get(edge.source).push(edge);
  }
  const links = [...modules.entries()].sort((a, b) =>
    b[1].length - a[1].length || compareText(a[0], b[0])
  );

  const pageSize = 40;
  const state = { view: "findings", page: 0, quick: false, path: null };
  const views = { findings: findings.length, files: files.length, dependencies: edges.length };
  for (const [view, amount] of Object.entries(views)) {
    const tab = button("tab", () => select(view), icon(view), title(view), el("span", "", number(amount)));
    tab.id = "view-" + view;
    $("views").append(tab);
  }
  const controls = ["severity", "confidence", "change", "search"];

  function overview() {
    const problems = totals.error + totals.warning;
    $("total").textContent = number(problems);
    $("totalLabel").textContent = problems === 1 ? "Problem" : "Problems";
    $("suggestions").onclick = () => select("findings", { severity: "info" }, true);
    if (findings.length >= 10000) $("total").style.fontSize = "1.25rem";
    let at = 0;
    const stops = [];
    for (const severity of severityOrder) {
      const n = totals[severity];
      if (n) {
        const to = at + 100 * n / findings.length;
        stops.push("var(--" + severity + ") " + at + "% " + to + "%");
        at = to;
      }
      const label = { error: "Errors", warning: "Warnings", info: "Suggestions" }[severity];
      const jump = button(severity, () => select("findings", { severity }, true),
                          icon(severity), label, el("strong", "", number(n)));
      jump.disabled = !n;
      $("severities").append(jump);
    }
    if (stops.length) document.querySelector(".ring").style.background =
      "conic-gradient(" + stops.join(",") + ")";
    const parsed = files.filter(f => f.parsed).length;
    $("parsed").textContent = number(parsed);
    $("fileCount").textContent = "of " + count(files.length, "file") + " parsed";
    $("coverageBar").style.width = (100 * parsed / (files.length || 1)) + "%";
    const lines = files.reduce((n, f) => n + f.lines, 0);
    const functions = files.reduce((n, f) => n + f.complexities.length, 0);
    $("size").textContent = count(lines, "line") + "  ·  " + count(functions, "function");
    $("config").textContent = "Complexity limit " + report.max_complexity
      + " · Disabled rules " + (report.disabled.join(", ") || "none");

    for (const file of ranked.slice(0, 3)) {
      if (!file.issues) break;
      const fill = el("span");
      fill.style.width = (file.issues / ranked[0].issues * 100) + "%";
      const jump = button("hot", () => select("findings", { path: file.path }, true),
                          el("span", "truncate", file.instance ? filename(file.path).replace(/(\.(client|server|plugin))?\.luau$/, "") : filename(file.path)), el("span", "track", fill),
                          el("strong", "", number(file.issues)));
      jump.title = shown(file.path);
      jump.setAttribute("aria-label", file.path + ", " + count(file.issues, "issue"));
      $("most").append(jump);
    }
    if (!$("most").children.length) $("most").textContent = "No current findings.";
    if (errors.length) {
      $("errors").hidden = false;
      $("errorTitle").textContent = "Review scan coverage · " + count(errors.length, "diagnostic");
      for (const e of errors) {
        $("errorList").append(el("li", "", el("code", "", e.path + ":" + e.line + ":" + e.column),
          " — " + e.message));
      }
    }
    if (compared) {
      $("delta").hidden = false;
      $("delta").append(el("strong", "", "Since baseline"));
      for (const [change, symbol, n] of [
        ["new", "plus", findings.filter(f => f.status === "new").length],
        ["unchanged", "info", findings.filter(f => f.status === "unchanged").length],
        ["resolved", "check", resolved.length],
      ]) {
        $("delta").append(button(change, () => select("findings", { change }, true),
          icon(symbol), number(n) + " " + change));
      }
      if (report.unverified) {
        $("delta").append(el("span", "caution",
          count(report.unverified, "previous finding") + " could not be compared"));
      }
    }
    $("version").textContent = "RoAudit " + report.version + "  ·  " + number(report.suppressed) + " suppressed";
  }

  function select(view, filters = {}, jump = false) {
    state.view = view;
    state.quick = false;
    state.path = filters.path ?? null;
    const isFinding = view === "findings";
    for (const id of controls) $(id).value = filters[id] ?? "";
    for (const id of ["severity", "confidence", "quick"]) $(id).hidden = !isFinding;
    $("change").hidden = !isFinding || !compared;
    $("order").hidden = $("complexity").hidden = view !== "files";
    $("order").value = "issues";
    for (const key of Object.keys(views)) {
      const tab = $("view-" + key);
      if (key === view) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    }
    $("search").placeholder = {
      findings: "Search rules, categories or files",
      files: "Search by file path",
      dependencies: "Search either end of a dependency"
    }[view];
    render();
    if (jump) $("results").focus();
  }

  function rowHeader(labels) {
    return el("div", "labels grid", ...labels.map(label => el("span", "", label)));
  }

  // Scripts from a place file have a Studio path such as Workspace.Door.Script.
  const instances = new Map(files.filter(f => f.instance).map(f => [f.path, f.instance]));
  const shown = path => instances.get(path) ?? path;

  // Long paths may wrap after a separator, not in the middle of a name.
  function breakable(path) {
    const node = el("bdi");
    for (const part of path.split(/(?<=[/.])/)) node.append(part, document.createElement("wbr"));
    return node;
  }

  function excerpt(f) {
    const lines = report.excerpts[f.path]?.[f.line];
    if (!lines) return "";
    return el("div", "excerpt", el("h3", "", "Your code"), el("pre", "", ...lines.map(([number, text]) =>
      el("span", number === f.line ? "here" : "", String(number).padStart(5) + "  " + text + "\n"))));
  }

  function ignore(f) {
    const comment = "-- roaudit-ignore-next-line " + f.rule + " -- reason";
    const copy = button("button", async () => {
      try {
        await navigator.clipboard.writeText(comment);
      } catch {
        const area = el("textarea");
        area.value = comment;
        document.body.append(area);
        area.select();
        document.execCommand("copy");
        area.remove();
      }
      copy.textContent = "Copied. Put it above the line and write your reason.";
    }, "Copy ignore comment");
    return el("div", "ignore", copy);
  }

  function location(f) {
    // Bidirectional isolation keeps file names from reordering the line number.
    const place = el("span", "location", breakable(shown(f.path)),
      el("strong", "", ":" + f.line + ":" + f.column));
    if (f.others.length) place.append(el("small", "more", "+" + f.others.length + " more"));
    return place;
  }

  // One habit in one file is one thing to review.
  function group(entries) {
    const groups = new Map();
    for (const f of entries) {
      const key = JSON.stringify([f.rule, f.path, f.status, f.target ?? "", f.scope ?? 0]);
      if (groups.has(key)) groups.get(key).others.push(f);
      else groups.set(key, { ...f, others: [] });
    }
    return [...groups.values()];
  }

  function allLocations(f) {
    const all = [f, ...f.others];
    const list = el("p", "lines", el("strong", "", count(all.length, "place") + ": "),
      all.slice(0, 60).map(x => "line " + x.line).join(", ") + (all.length > 60 ? " …" : ""));
    return el("div", "every", list);
  }

  function example(label, value) {
    return el("div", "example", el("strong", "", label), el("pre", "", el("code", "", value)));
  }

  function guidance(rule) {
    return el("div", "guidance",
      el("div", "reason",
        el("h3", "", "Why it matters"), el("p", "", rule.explanation),
        el("h3", "", "What to try"), el("p", "", rule.fix),
        el("h3", "", "Check the context"), el("p", "", rule.limitation)),
      el("div", "examples", example("Before", rule.before), example("Suggested approach", rule.after))
    );
  }

  function findingRow(f) {
    const rule = rules[f.rule];
    const label = el("span", "issueName", rule.name);
    const info = el("span", "rule", el("code", "", f.rule), " · " + rule.category);
    if (f.score) info.append(" · Score " + f.score + " · Limit " + report.max_complexity);
    if (f.subject) info.append(" · " + f.subject);
    if (f.target) info.append(" → ", el("bdi", "", shown(f.target) + (f.target_line ? ":" + f.target_line : "")));
    if (f.status === "new" || f.status === "resolved") info.append(el("small", f.status, title(f.status)));
    const badge = el("span", "badge " + rule.severity, icon(rule.severity),
      rule.severity === "info" ? "Suggestion" : title(rule.severity));
    const details = el("details", "issue",
      el("summary", "grid",
        el("span", "chevron", icon("arrow")), badge,
        el("span", "issueLabel", label, info), location(f),
        el("span", "confidence", title(rule.confidence), el("span", "sr", " confidence")),
        el("span", "effort", title(rule.effort), el("span", "sr", " effort"))
      )
    );
    details.addEventListener("toggle", () => {
      if (!details.open || details.children.length > 1) return;
      if (f.others.length) details.append(allLocations(f));
      details.append(excerpt(f), guidance(rule), ignore(f));
    });
    return details;
  }

  function fileRow(file) {
    const countLabel = number(file.issues);
    const findingsLink = file.issues
      ? button("jump", () => select("findings", { path: file.path }, true),
               countLabel, icon("arrow"))
      : el("span", "", file.parsed ? "0" : "—");
    findingsLink.setAttribute("aria-label", file.path + ", " + count(file.issues, "finding"));
    const metric = (label, text) => el("span", "metric", el("span", "sr", label + " "), text);
    return el("div", "file grid",
      el("bdi", "location", shown(file.path)),
      metric("Lines", number(file.lines)),
      metric("Functions", file.parsed ? number(file.complexities.length) : "—"),
      metric("Peak complexity", file.parsed ? file.peak || "—" : "Skipped"),
      findingsLink
    );
  }

  function distribution(rows) {
    const bins = [0, 0, 0, 0];
    for (const file of rows) {
      for (const score of file.complexities) bins[Math.min(3, Math.floor((score - 1) / 5))]++;
    }
    const peak = Math.max(1, ...bins);
    const labels = ["1–5", "6–10", "11–15", "16+"];
    const panel = $("complexity");
    panel.replaceChildren(el("strong", "", "Functions by complexity"));
    bins.forEach((value, i) => {
      const bar = el("span");
      bar.style.width = (value / peak * 100) + "%";
      panel.append(el("span", "bin", labels[i], el("span", "track", bar),
                      el("strong", "", number(value))));
    });
  }

  function dependencyRow([source, targets]) {
    const links = el("ul", "targets");
    const row = el("details", "module", el("summary", "",
      el("span", "chevron", icon("arrow")), el("bdi", "location", source),
      el("span", "metric", count(targets.length, "link"))
    ), links);
    row.addEventListener("toggle", () => {
      if (row.open && !links.children.length) {
        for (const t of targets) links.append(el("li", "", icon("arrow"),
          el("span", "line", "L" + t.line), el("bdi", "location", t.target),
          el("span", "timing", t.eager ? "Top-level" : "Other")));
      }
    });
    return row;
  }

  function render(page = 0) {
    state.page = page;
    const query = $("search").value.trim().toLowerCase();
    const [severity, confidence, change] = controls.map(id => $(id).value);
    const list = $("list");
    list.className = state.view;
    list.replaceChildren();
    $("quick").setAttribute("aria-pressed", String(state.quick));
    $("reset").hidden = !(query || severity || confidence || change || state.quick || state.path);
    let data, row, noun, hint;
    if (state.view === "findings") {
      const pool = change === "resolved" ? resolved : findings;
      data = pool.filter(f => {
        const r = rules[f.rule];
        return (!state.path || f.path === state.path)
          && (!change || f.status === change)
          && (severity ? severity === "all" || r.severity === severity
            : r.severity !== "info" || query || state.path || change)
          && (!confidence || r.confidence === confidence)
          && (!state.quick || (r.severity !== "info" && r.confidence === "high" && r.effort === "small"))
          && (!query || includes(query, f.path, shown(f.path), f.target ?? "", f.subject ?? "", f.rule, r.name, r.category, r.description));
      });
      const total = data.length;
      const hiddenCount = !severity && !query && !state.path && !change && !state.quick ? totals.info : 0;
      $("suggestions").hidden = !hiddenCount;
      $("suggestions").textContent = "Show " + count(hiddenCount, "suggestion");
      data = group(data);
      row = findingRow;
      noun = change === "resolved" ? "resolved issue" : "issue";
      hint = (total > data.length ? "in " + count(total, "place") + "  ·  " : "")
        + (hiddenCount ? count(hiddenCount, "suggestion") + " hidden  ·  " : "")
        + (state.quick ? "High confidence, small effort" : "Highest severity first");
      if (state.path) hint += " · " + shown(state.path);
      if (data.length) list.append(rowHeader(["", "Severity", "Finding", "Location", "Confidence", "Effort"]));
    } else if (state.view === "files") {
      data = ranked.filter(f => includes(query, f.path, shown(f.path)));
      const key = $("order").value;
      if (key !== "issues") data.sort((a, b) =>
        (key === "path" ? 0 : b[key] - a[key]) || compareText(a.path, b.path));
      distribution(data);
      row = fileRow;
      noun = "file";
      hint = "Peak is the highest function score in each file · Configured limit " + report.max_complexity;
      if (data.length) list.append(rowHeader(["Path", "Lines", "Functions", "Peak", "Findings"]));
    } else {
      data = links.filter(([s, targets]) =>
        includes(query, s) || targets.some(t => includes(query, t.target))
      );
      row = dependencyRow;
      noun = "source module";
      hint = number(report.unresolved) + " unresolved · Only unconditional top-level links are checked for cycles";
    }

    $("summary").textContent = count(data.length, noun) + "  ·  " + hint;
    if (!data.length) {
      const empty = !$("reset").hidden ? "No matches. Try clearing the filters."
        : state.view === "dependencies" ? "No static dependencies resolved."
        : state.view === "files" || !files.length ? "No source files found."
        : errors.length ? "No findings reported. Check scan coverage above."
        : totals.info ? "No problems found. There are some suggestions."
        : "No known problem patterns found. That does not prove that everything works.";
      list.append(el("p", "empty", empty));
    }
    const start = page * pageSize;
    for (const record of data.slice(start, start + pageSize)) list.append(row(record));
    const pages = Math.ceil(data.length / pageSize);
    $("pagination").replaceChildren();
    if (pages > 1) {
      const move = page => { render(page); $("results").focus(); $("results").scrollIntoView(); };
      const previous = button("button", () => move(page - 1), "Previous");
      const next = button("button", () => move(page + 1), "Next");
      previous.disabled = page === 0;
      next.disabled = page === pages - 1;
      $("pagination").append(previous, "Page " + (page + 1) + " of " + pages, next);
    }
  }

  $("quick").onclick = () => {
    state.quick = !state.quick;
    if (state.quick) $("confidence").value = "";
    render();
  };
  $("reset").onclick = () => { select(state.view); $("search").focus(); };
  $("order").oninput = () => render();
  for (const id of controls) {
    $(id).oninput = () => {
      if (id === "confidence" && $(id).value && $(id).value !== "high") state.quick = false;
      render();
    };
  }
  overview();
  select("findings");
})();
