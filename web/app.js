"use strict";

// All model/user content is inserted with textContent (never innerHTML), so it can't inject markup.
const MAX_BYTES = 5 * 1024 * 1024;
const POLL_MS = 2500;
const GIVE_UP_MS = 6 * 60 * 1000;

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  children.forEach((c) => node.append(c));
  return node;
};

let apiBase = "";
let file = null;

async function loadConfig() {
  const res = await fetch("config.json", { cache: "no-store" });
  if (!res.ok) throw new Error("config.json is missing. Run scripts/deploy_web.sh.");
  apiBase = (await res.json()).apiBaseUrl.replace(/\/$/, "");
}

// ------------------------------------------------------------------ inputs
function setFile(f) {
  const title = $("drop-title");
  $("drop").classList.remove("has-file");
  file = null;
  if (!f) { title.textContent = "Choose a PDF or drop it here"; return; }
  if (!/\.pdf$/i.test(f.name) && f.type !== "application/pdf") return showFormError("Please choose a PDF file.");
  if (f.size > MAX_BYTES) return showFormError("The resume must be 5 MB or smaller.");
  file = f;
  title.textContent = f.name;
  $("drop").classList.add("has-file");
  showFormError("");
}

function showFormError(msg) {
  const box = $("form-error");
  box.textContent = msg;
  box.hidden = !msg;
}

function wireInputs() {
  const job = $("job");
  job.addEventListener("input", () => {
    $("job-count").textContent = `${job.value.length.toLocaleString()} / 20,000 characters`;
  });
  $("resume").addEventListener("change", (e) => setFile(e.target.files[0]));
  const drop = $("drop");
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => {
    e.preventDefault(); drop.classList.add("is-over");
  }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => {
    e.preventDefault(); drop.classList.remove("is-over");
  }));
  drop.addEventListener("drop", (e) => setFile(e.dataTransfer.files[0]));
  $("form").addEventListener("submit", onSubmit);
  $("again").addEventListener("click", () => {
    $("results").hidden = true;
    $("form").hidden = false;
    $("job").focus();
  });
}

// ------------------------------------------------------------------ flow
async function onSubmit(e) {
  e.preventDefault();
  const jobText = $("job").value.trim();
  if (jobText.length < 100) return showFormError("Paste the full job posting (at least a few sentences).");
  if (!file) return showFormError("Choose your resume PDF.");
  showFormError("");
  $("submit").disabled = true;

  try {
    status("Uploading your resume…");
    const created = await api("POST", "/analyses", { job_text: jobText });
    await upload(created.upload, file);
    const result = await poll(created.analysis_id);
    render(result);
  } catch (err) {
    status(err.message, true);
  } finally {
    $("submit").disabled = false;
  }
}

async function api(method, path, body) {
  const res = await fetch(apiBase + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error?.message || `Request failed (${res.status}).`);
  return data;
}

async function upload({ url, fields }, pdf) {
  const form = new FormData();
  Object.entries(fields).forEach(([k, v]) => form.append(k, v));
  form.append("file", pdf); // S3 requires the file to be the last field
  const res = await fetch(url, { method: "POST", body: form });
  if (!res.ok) throw new Error("The upload was rejected. Check that the file is a PDF under 5 MB.");
}

async function poll(id) {
  const start = Date.now();
  while (Date.now() - start < GIVE_UP_MS) {
    const secs = Math.round((Date.now() - start) / 1000);
    status(`Comparing your resume with the posting… ${secs}s (usually under a minute)`);
    const data = await api("GET", `/analyses/${id}`);
    if (data.status === "COMPLETE") return data.result;
    if (data.status === "FAILED") throw new Error(data.error.message);
    await new Promise((r) => setTimeout(r, POLL_MS));
  }
  throw new Error("This is taking longer than expected. Please try again in a few minutes.");
}

function status(msg, isError = false) {
  $("status").hidden = false;
  $("status-text").textContent = msg;
  $("status-text").className = isError ? "status-error" : "";
}

// ------------------------------------------------------------------ results
const STATUS_LABEL = { met: "Shown in your resume", partially_met: "Partly shown", not_met: "Not found" };
const SUGGESTION_LABEL = { highlight: "Make this more visible", reword: "Reword this line", gap: "Missing from your resume" };

function render(r) {
  $("status").hidden = true;
  $("form").hidden = true;
  const s = r.score;
  $("score-value").textContent = s.overall;
  $("band").textContent = s.band_label;
  $("job-title").textContent = [r.job.job_title, r.job.field].filter(Boolean).join(", ");
  $("summary").textContent = r.summary;

  const db = $("dealbreaker");
  db.hidden = !s.dealbreakers.length;
  db.textContent = s.dealbreakers.length
    ? `Missing a mandatory requirement: ${s.dealbreakers.map((d) => d.requirement).join("; ")}.` +
      (s.capped_by_dealbreaker ? ` Without it the score would be ${s.uncapped}.` : "")
    : "";

  $("categories").replaceChildren(...s.categories.map((c) => {
    const bar = el("div", { className: "bar" }, el("span"));
    bar.firstChild.style.setProperty("--pct", `${c.score}%`);
    return el("li", {}, `${c.label}: ${c.score}%`, bar);
  }));

  const order = { not_met: 0, partially_met: 1, met: 2 };
  const reqs = [...r.requirements].sort((a, b) =>
    (b.mandatory - a.mandatory) || (a.importance === b.importance ? 0 : a.importance === "required" ? -1 : 1) ||
    order[a.status] - order[b.status]);
  $("requirements").replaceChildren(...reqs.map((q) => {
    const tag = el("span", { className: "req-tag" + (q.mandatory ? " is-mandatory" : ""),
      textContent: q.mandatory ? "Mandatory" : q.importance === "required" ? "Required" : "Preferred" });
    const head = el("div", { className: "req-head" },
      el("span", { className: `mark mark-${q.status}`, title: STATUS_LABEL[q.status] }),
      el("span", { className: "visually-hidden", textContent: `${STATUS_LABEL[q.status]}: ` }),
      el("span", { className: "req-name", textContent: q.requirement }), tag);
    const li = el("li", {}, head);
    if (q.reasoning) li.append(el("p", { className: "req-reason", textContent: q.reasoning }));
    if (q.evidence_quotes.length) {
      li.append(el("ul", { className: "evidence", ariaLabel: "Evidence from your resume" },
        ...q.evidence_quotes.map((t) => el("li", {}, el("q", { textContent: t })))));
    }
    return li;
  }));

  $("suggestions").replaceChildren(...(r.suggestions.length ? r.suggestions.map((g) => {
    const li = el("li", { className: `type-${g.type}` },
      el("p", { className: "sug-kind", textContent: SUGGESTION_LABEL[g.type] }),
      el("p", { className: "sug-advice", textContent: g.advice }));
    if (g.resume_quote) li.append(el("p", { className: "sug-on" }, "In your resume: ", el("q", { textContent: g.resume_quote })));
    return li;
  }) : [el("li", { textContent: "No specific changes suggested." })]));

  const results = $("results");
  results.hidden = false;
  results.classList.add("is-new");
  $("band").setAttribute("tabindex", "-1");
  $("band").focus();
}

// ------------------------------------------------------------------ boot
wireInputs();
loadConfig().catch((err) => showFormError(err.message));
