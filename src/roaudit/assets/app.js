"use strict";

(() => {
  const $ = id => document.getElementById(id);
  const PLACE = /\.(rbxlx?|rbxmx?)$/i;
  const LUAU = /\.(lua|luau)$/i;
  const SKIP = new Set([".git", ".hg", ".svn", ".venv", "node_modules", "__pycache__"]);
  const LIMIT = 1024 ** 3;
  let repeat = null, html = "", frameUrl = "";

  function show(view) {
    $("start").hidden = view !== "start";
    $("busy").hidden = view !== "busy";
    $("foot").hidden = view === "report";
    for (const id of ["save", "other"]) $(id).hidden = view !== "report";
    $("again").hidden = view !== "report" || !repeat;
    if (view !== "report") {
      document.querySelector("iframe")?.remove();
      $("title").textContent = "";
    }
  }

  function fail(reason) {
    show("start");
    $("reason").textContent = reason;
    $("problem").hidden = false;
  }

  async function request(action, body) {
    const response = await fetch(action, { method: "POST", body });
    const answer = await response.json().catch(() => ({ error: "RoAudit gave an unexpected answer." }));
    if (!response.ok) throw new Error(answer.error || "RoAudit could not read this.");
    return answer;
  }

  function present(answer) {
    html = answer.html;
    show("report");
    $("title").textContent = [answer.name, ...answer.notes].join("  ·  ");
    $("title").title = $("title").textContent;
    document.title = answer.name + " · RoAudit";
    if (frameUrl) URL.revokeObjectURL(frameUrl);
    frameUrl = URL.createObjectURL(new Blob([html], { type: "text/html" }));
    const frame = document.createElement("iframe");
    frame.title = "Report";
    frame.src = frameUrl;
    document.querySelector("iframe")?.remove();
    document.body.append(frame);
  }

  async function run(work) {
    $("problem").hidden = true;
    show("busy");
    try {
      present(await work());
    } catch (error) {
      fail(error instanceof TypeError ? "RoAudit is no longer running. Start it again." : error.message);
    }
  }

  // Upload: header length, header, then the files one after another.
  async function upload(name, entries) {
    const files = [], parts = [];
    let total = 0;
    for (const { path, file } of entries) {
      total += file.size;
      files.push({ path, size: file.size });
      parts.push(file);
    }
    if (total > LIMIT) throw new Error("This is larger than 1 GB.");
    const header = new TextEncoder().encode(JSON.stringify({ name, files }));
    const size = new DataView(new ArrayBuffer(4));
    size.setUint32(0, header.length);
    return request("scan", new Blob([size.buffer, header, ...parts]));
  }

  function choose(entries) {
    const wanted = entries.filter(({ path }) => {
      const parts = path.split("/");
      return !parts.some(part => SKIP.has(part))
        && (LUAU.test(path) || (parts.length === 1 && (/\.project\.json$/.test(path) || path === "roaudit.toml")));
    });
    if (wanted.some(({ path }) => LUAU.test(path))) return wanted;
    const places = entries.filter(({ path }) => PLACE.test(path));
    if (places.length === 1) return [{ path: places[0].path.split("/").pop(), file: places[0].file }];
    if (places.length > 1) throw new Error("This folder has several place files. Choose the one you want to scan.");
    throw new Error("No scripts found here. Choose a place file or a folder with .lua or .luau files.");
  }

  const folder = (name, entries) => run(() => { repeat = null; return upload(name, choose(entries)); });

  // Browsers with file handles can read the same file again later.
  function single(file, handle) {
    const work = async () => {
      const current = handle ? await handle.getFile() : file;
      return upload(current.name, [{ path: current.name, file: current }]);
    };
    if (!PLACE.test(file.name) && !LUAU.test(file.name)) {
      fail("Choose a .rbxl, .rbxlx, .rbxm or .rbxmx file, or a folder with scripts.");
      return;
    }
    repeat = handle ? work : null;
    run(work);
  }

  async function walk(entry, prefix, found) {
    if (entry.isFile) {
      const file = await new Promise((done, stop) => entry.file(done, stop));
      found.push({ path: prefix + entry.name, file });
      return;
    }
    if (SKIP.has(entry.name)) return;
    const reader = entry.createReader();
    for (;;) {
      const batch = await new Promise((done, stop) => reader.readEntries(done, stop));
      if (!batch.length) return;
      for (const child of batch) await walk(child, prefix + entry.name + "/", found);
    }
  }

  const drop = $("drop");
  let inside = 0;
  addEventListener("dragenter", event => { event.preventDefault(); inside++; drop.classList.add("over"); });
  addEventListener("dragleave", () => { if (--inside <= 0) { inside = 0; drop.classList.remove("over"); } });
  addEventListener("dragover", event => event.preventDefault());
  addEventListener("drop", async event => {
    event.preventDefault();
    inside = 0;
    drop.classList.remove("over");
    const item = event.dataTransfer.items[0];
    if (!item) return;
    if (event.dataTransfer.items.length > 1) { fail("Drop one file or one folder at a time."); return; }
    const entry = item.webkitGetAsEntry?.();
    const handle = item.getAsFileSystemHandle?.();
    const file = item.getAsFile();
    if (entry?.isDirectory) {
      $("problem").hidden = true;
      show("busy");
      const found = [];
      try {
        await walk(entry, "", found);
      } catch {
        fail("This folder could not be read.");
        return;
      }
      const cut = entry.name.length + 1;
      folder(entry.name, found.map(({ path, file }) => ({ path: path.slice(cut), file })));
    } else if (file) {
      const kept = await Promise.resolve(handle).catch(() => null);
      single(file, kept?.kind === "file" ? kept : null);
    }
  });

  $("pickFile").onclick = async () => {
    if (!window.showOpenFilePicker) { $("file").click(); return; }
    try {
      const [handle] = await showOpenFilePicker({
        types: [{ description: "Roblox or Luau files", accept: { "application/octet-stream": [".rbxl", ".rbxlx", ".rbxm", ".rbxmx", ".lua", ".luau"] } }]
      });
      single(await handle.getFile(), handle);
    } catch (error) {
      if (error.name !== "AbortError") $("file").click();
    }
  };
  $("pickFolder").onclick = () => $("folder").click();
  $("file").onchange = event => { const [file] = event.target.files; event.target.value = ""; if (file) single(file, null); };
  $("folder").onchange = event => {
    const files = [...event.target.files];
    event.target.value = "";
    if (!files.length) return;
    const top = files[0].webkitRelativePath.split("/")[0];
    folder(top, files.map(file => ({ path: file.webkitRelativePath.slice(top.length + 1), file })));
  };
  $("example").onclick = () => run(async () => {
    repeat = null;
    const data = await (await fetch("example")).blob();
    return upload("Example game", [{ path: "example.rbxlx", file: data }]);
  });
  $("again").onclick = () => run(repeat);
  $("other").onclick = () => { document.title = "RoAudit"; show("start"); };
  // The saved file leaves out the code lines shown here, so it can be shared.
  $("save").onclick = async () => {
    const link = document.createElement("a");
    const url = URL.createObjectURL(await (await fetch("report")).blob());
    link.href = url;
    link.download = "roaudit-report.html";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
    $("save").textContent = "Saved to your downloads";
    setTimeout(() => { $("save").textContent = "Save report"; }, 4000);
  };

  // Tell the app that the page is still open, so it can close itself afterwards.
  const page = String(crypto.getRandomValues(new Uint32Array(2)));
  const alive = () => fetch("alive", { method: "POST", body: page }).catch(() => {});
  setInterval(alive, 30_000);
  addEventListener("pagehide", () => navigator.sendBeacon("bye", page));
  addEventListener("pageshow", alive);

  const start = JSON.parse($("data").textContent);
  if (start.target) {
    repeat = () => request("rescan");
    run(repeat);
  } else show("start");
})();
