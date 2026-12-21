// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Data Quest Consults Ltd
/* DQuestReview — qualitative evidence synthesis: coding, codebook, framework matrix, findings with GRADE-CERQual. */
"use strict";

const QV = [["coding", "Coding"], ["codebook", "Codebook"], ["matrix", "Framework matrix"], ["findings", "Findings (CERQual)"]];
const CONF_CLASS = { "High confidence": "include", "Moderate confidence": "include", "Low confidence": "maybe", "Very low confidence": "exclude" };

function qParams() { return new URLSearchParams(location.hash.split("?")[1] || ""); }
function qGo(params) {
  const q = new URLSearchParams(params).toString();
  location.hash = `#/p/${S.project.id}/qual${q ? "?" + q : ""}`;
}

// Codes in tree order with depth, for indented lists and pickers.
function codeTree(codes) {
  const kids = {};
  codes.forEach((c) => { (kids[c.parent_id || 0] = kids[c.parent_id || 0] || []).push(c); });
  const ids = new Set(codes.map((c) => c.id));
  const out = [], seen = new Set();
  const walk = (pid, depth) => (kids[pid] || []).forEach((c) => {
    if (seen.has(c.id)) return; seen.add(c.id);
    out.push({ ...c, depth }); walk(c.id, depth + 1);
  });
  walk(0, 0);
  codes.filter((c) => c.parent_id && !ids.has(c.parent_id) && !seen.has(c.id)).forEach((c) => { out.push({ ...c, depth: 0 }); walk(c.id, 1); });
  return out;
}
const codeName = (codes, id) => (codes.find((c) => c.id === id) || {}).name || "?";
const indent = (d) => (d ? `<span class="q-ind" style="--d:${d}"></span>` : "");

function codePicker(codes, selected, name = "code") {
  const sel = new Set(selected || []);
  if (!codes.length) return `<p class="muted small">No codes yet. Type new codes below.</p>`;
  return `<input class="q-filter" placeholder="Filter codes…" autocomplete="off">
    <div class="q-picker">${codeTree(codes).map((c) => `<label class="q-pick" data-name="${esc(c.name.toLowerCase())}">${indent(c.depth)}
      <input type="checkbox" name="${name}" value="${c.id}" ${sel.has(c.id) ? "checked" : ""}> ${esc(c.name)}</label>`).join("")}</div>`;
}
function bindPicker(root) {
  const f = $(".q-filter", root);
  if (f) f.oninput = () => { const t = f.value.trim().toLowerCase(); $$(".q-pick", root).forEach((l) => { l.hidden = t && !l.dataset.name.includes(t); }); };
}

async function viewQual() {
  const view = qParams().get("view") || "coding";
  const ov = await api("GET", P("/qual"));
  const head = `<div class="panel"><div class="row"><h2 style="margin:0">Qualitative synthesis</h2><span class="spacer"></span>
      <a class="btn" href="${dl("/export/qual")}">Export (Excel)</a></div>
    <p class="muted small">Code the findings of each included study, group codes into descriptive and analytical themes, compare themes across studies, then write review findings and assess confidence in each with GRADE-CERQual.
      ${ov.studies.length} included studies · ${ov.codes.length} codes · ${ov.n_excerpts} coded excerpts.</p>
    <div class="seg q-seg">${QV.map(([k, l]) => `<button data-v="${k}" class="${k === view ? "on" : ""}">${l}</button>`).join("")}</div></div>
    <div id="qbody"></div>`;
  app.innerHTML = head;
  $$(".q-seg button").forEach((b) => (b.onclick = () => qGo({ view: b.dataset.v })));
  if (!ov.studies.length && view !== "codebook") {
    $("#qbody").innerHTML = `<div class="panel"><p>No included studies yet. Studies appear here once they are <b>included at full text</b>.</p>
      <p class="small"><a href="#/p/${S.project.id}/fulltext">Go to full-text screening ›</a></p></div>`;
    return;
  }
  const fn = { coding: qCoding, codebook: qCodebook, matrix: qMatrix, findings: qFindings }[view] || qCoding;
  await fn(ov);
}

/* ---------------------------------------------------------------- coding */
async function qCoding(ov) {
  const sid = +(qParams().get("study") || ov.studies[0].id);
  const d = await api("GET", P(`/qual/studies/${sid}`));
  const st = d.study;
  const source = st.fulltext ? "full text (from the PDF)" : st.abstract ? "abstract (no PDF text available)" : "";
  $("#qbody").innerHTML = `<div class="q-coding">
    <div class="panel q-studies"><h3>Included studies</h3>${ov.studies.map((s) => `<a href="#" class="fct ${s.id === sid ? "on" : ""}" data-s="${s.id}"><span>${esc(s.label)}</span><span class="n">${s.n_excerpts}</span></a>`).join("")}</div>
    <div class="panel q-source"><div class="row"><h3 style="margin:0">${esc(st.label)}</h3><span class="spacer"></span>
      ${st.pdf_name ? `<a target="_blank" href="${dl(`/refs/${st.id}/pdf`)}">Open PDF</a>` : `<span class="muted small">No PDF</span>`}</div>
      <p class="small" style="margin:4px 0 8px">${esc(st.title)}</p>
      ${source ? `<p class="muted small">Select a passage in the ${source} below, then click <b>Use selection</b>. Code the study's findings: participant quotations and the authors' interpretations.</p>
        <div class="q-text" id="qtext">${esc(st.fulltext || st.abstract)}</div>`
        : `<p class="muted small">No text available. Open the PDF and paste passages into the form.</p>`}</div>
    <div class="panel q-form"><h3>${"Add an excerpt"}</h3><form id="qex">
      <label>Excerpt <button type="button" class="small" id="qsel" style="float:right">Use selection</button></label>
      <textarea name="text" rows="5" required placeholder="Paste or select the passage"></textarea>
      <div class="grid g2" style="gap:8px"><div><label>Type</label><select name="kind">${Object.entries(ov.kinds).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select></div>
      <div><label>Location</label><input name="location" placeholder="e.g. p. 6, Results"></div></div>
      <label>Codes</label><div id="qpick">${codePicker(ov.codes, [])}</div>
      <label>New codes <span class="hint">comma-separated; created at the top level</span></label><input name="new_codes" placeholder="e.g. Fear of stigma, Family support">
      <label>Memo <span class="hint">optional note for your team</span></label><input name="memo">
      <div class="row" style="margin-top:10px"><button class="primary">Save excerpt</button></div></form></div>
    </div>
    <div class="panel"><h3>Excerpts coded in ${esc(st.label)} (${d.excerpts.length})</h3>
      ${d.excerpts.length ? d.excerpts.map((e) => `<div class="q-ex" data-e="${e.id}">
        <blockquote class="${e.kind}">${esc(e.text)}</blockquote>
        <div class="row small"><span class="pill">${esc(ov.kinds[e.kind] || e.kind)}</span>${e.location ? `<span class="muted">${esc(e.location)}</span>` : ""}
          ${e.code_ids.map((c) => `<span class="lbl" style="--c:var(--accent)">${esc(codeName(ov.codes, c))}</span>`).join("")}
          ${e.memo ? `<span class="muted">“${esc(e.memo)}”</span>` : ""}<span class="spacer"></span>
          <span class="muted">${esc(e.coder || "")}</span><button class="small" data-edit="${e.id}">Edit codes</button><button class="small danger" data-del="${e.id}">Delete</button></div>
        <div class="q-edit" hidden></div></div>`).join("") : `<p class="muted">Nothing coded in this study yet.</p>`}</div>`;
  $$(".q-studies [data-s]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); qGo({ view: "coding", study: a.dataset.s }); }));
  bindPicker($("#qpick"));
  $("#qsel").onclick = () => {
    const t = String(window.getSelection() || "").trim();
    if (!t) { toast("Select a passage in the study text first"); return; }
    $("#qex").text.value = t; $("#qex").text.focus();
  };
  $("#qex").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.target;
    const code_ids = $$("input[name=code]:checked", f).map((x) => +x.value);
    const new_codes = f.new_codes.value.split(",").map((x) => x.trim()).filter(Boolean);
    await api("POST", P("/qual/excerpts"), { ref_id: sid, text: f.text.value, kind: f.kind.value, location: f.location.value, memo: f.memo.value, code_ids, new_codes });
    toast("Excerpt saved"); viewQual();
  };
  $$("[data-del]").forEach((b) => (b.onclick = async () => {
    if (!confirm("Delete this excerpt?")) return;
    await api("DELETE", P(`/qual/excerpts/${b.dataset.del}`)); viewQual();
  }));
  $$("[data-edit]").forEach((b) => (b.onclick = () => {
    const box = b.closest(".q-ex"), ed = $(".q-edit", box), ex = d.excerpts.find((x) => x.id === +b.dataset.edit);
    ed.hidden = !ed.hidden;
    if (ed.hidden) return;
    ed.innerHTML = `${codePicker(ov.codes, ex.code_ids, "ecode")}<label>New codes</label><input class="q-new" placeholder="comma-separated">
      <div class="row" style="margin-top:8px"><button class="primary small q-save">Save codes</button></div>`;
    bindPicker(ed);
    $(".q-save", ed).onclick = async () => {
      await api("PATCH", P(`/qual/excerpts/${ex.id}`), { code_ids: $$("input[name=ecode]:checked", ed).map((x) => +x.value),
        new_codes: $(".q-new", ed).value.split(",").map((x) => x.trim()).filter(Boolean) });
      toast("Codes saved"); viewQual();
    };
  }));
}

/* ---------------------------------------------------------------- codebook */
async function qCodebook(ov) {
  const tree = codeTree(ov.codes);
  const opts = (exclude) => `<option value="">— top level —</option>` + tree.filter((c) => c.id !== exclude).map((c) => `<option value="${c.id}">${"  ".repeat(c.depth)}${esc(c.name)}</option>`).join("");
  $("#qbody").innerHTML = `<div class="grid g2"><div class="panel"><h3>Codebook</h3>
      <p class="muted small">Organise codes into themes. In thematic synthesis, place codes under <b>descriptive themes</b>, and descriptive themes under <b>analytical themes</b>. Counts include everything below a theme.</p>
      ${tree.length ? `<table class="q-tree"><tr><th>Theme / code</th><th title="Studies">Studies</th><th title="Excerpts">Excerpts</th><th></th></tr>
      ${tree.map((c) => `<tr data-c="${c.id}"><td>${indent(c.depth)}<b class="${c.depth ? "" : "q-top"}">${esc(c.name)}</b>${c.description ? `<div class="muted small" style="padding-left:${c.depth * 18}px">${esc(c.description)}</div>` : ""}</td>
        <td>${c.n_studies}</td><td>${c.n_excerpts}</td>
        <td class="q-acts"><button class="small" data-view="${c.id}">Excerpts</button><button class="small" data-ed="${c.id}">Edit</button></td></tr>`).join("")}</table>`
      : `<p class="muted">No codes yet. Add themes here, or create codes while coding excerpts.</p>`}</div>
    <div><div class="panel"><h3>Add a theme or code</h3><form id="qadd">
      <label>Name</label><input name="name" required>
      <label>Place under</label><select name="parent_id">${opts(null)}</select>
      <label>Description <span class="hint">definition, or the analytical idea behind the theme</span></label><textarea name="description" rows="3"></textarea>
      <div class="row" style="margin-top:10px"><button class="primary">Add</button></div></form></div>
      <div id="qside"></div></div></div>`;
  $("#qadd").onsubmit = async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    await api("POST", P("/qual/codes"), { name: f.name, description: f.description, parent_id: f.parent_id ? +f.parent_id : null });
    toast("Added"); viewQual();
  };
  $$("[data-view]").forEach((b) => (b.onclick = () => qShowExcerpts(+b.dataset.view, ov)));
  $$("[data-ed]").forEach((b) => (b.onclick = () => {
    const c = ov.codes.find((x) => x.id === +b.dataset.ed);
    $("#qside").innerHTML = `<div class="panel"><h3>Edit “${esc(c.name)}”</h3><form id="qed">
      <label>Name</label><input name="name" value="${esc(c.name)}" required>
      <label>Place under</label><select name="parent_id">${opts(c.id)}</select>
      <label>Description</label><textarea name="description" rows="3">${esc(c.description)}</textarea>
      <div class="row" style="margin-top:10px"><button class="primary">Save</button></div></form>
      <hr><label>Merge into another code <span class="hint">moves its excerpts and sub-codes, then removes it</span></label>
      <div class="row"><select id="qmerge">${tree.filter((x) => x.id !== c.id).map((x) => `<option value="${x.id}">${"  ".repeat(x.depth)}${esc(x.name)}</option>`).join("")}</select><button id="qmergeb">Merge</button></div>
      <div class="row" style="margin-top:12px"><button class="danger" id="qdel">Delete code</button><span class="muted small">Sub-codes move up a level; excerpts keep their other codes.</span></div></div>`;
    $("#qed").parent_id.value = c.parent_id || "";
    $("#qed").onsubmit = async (e) => {
      e.preventDefault();
      const f = Object.fromEntries(new FormData(e.target));
      await api("PATCH", P(`/qual/codes/${c.id}`), { name: f.name, description: f.description, ...(f.parent_id ? { parent_id: +f.parent_id } : { clear_parent: true }) });
      toast("Saved"); viewQual();
    };
    $("#qmergeb").onclick = async () => {
      if (!confirm(`Merge “${c.name}” into the selected code?`)) return;
      await api("POST", P(`/qual/codes/${c.id}/merge`), { into: +$("#qmerge").value }); toast("Merged"); viewQual();
    };
    $("#qdel").onclick = async () => { if (!confirm(`Delete “${c.name}”?`)) return; await api("DELETE", P(`/qual/codes/${c.id}`)); viewQual(); };
    $("#qside").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }));
}

async function qShowExcerpts(cid, ov) {
  const d = await api("GET", P(`/qual/codes/${cid}/excerpts`));
  let last = "";
  $("#qside").innerHTML = `<div class="panel"><h3>${esc(d.code.name)}: ${d.excerpts.length} excerpts</h3>
    ${d.excerpts.map((e) => { const h = e.study !== last ? `<h4 class="q-study">${esc(e.study)}</h4>` : ""; last = e.study;
      return `${h}<blockquote class="${e.kind}">${esc(e.text)}</blockquote><div class="muted small" style="margin:-4px 0 8px">${esc(ov.kinds[e.kind] || "")}${e.location ? " · " + esc(e.location) : ""}</div>`; }).join("") || `<p class="muted">No excerpts yet.</p>`}</div>`;
  $("#qside").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

/* ---------------------------------------------------------------- framework matrix */
async function qMatrix(ov) {
  const m = await api("GET", P("/qual/matrix"));
  const tree = codeTree(m.codes);
  const max = Math.max(1, ...tree.map((c) => Math.max(0, ...Object.values(m.cells[c.id] || {}))));
  $("#qbody").innerHTML = `<div class="panel"><h3>Framework matrix</h3>
    <p class="muted small">Number of coded excerpts per theme in each study. Blank cells show where a study says nothing about a theme. Click a theme to read its excerpts.</p>
    ${tree.length ? `<div class="scroll-x"><table class="q-matrix"><tr><th>Theme / code</th>${m.studies.map((s) => `<th class="q-col"><span>${esc(s.label)}</span></th>`).join("")}<th>Studies</th></tr>
    ${tree.map((c) => { const row = m.cells[c.id] || {};
      return `<tr><td><a href="#" data-c="${c.id}">${indent(c.depth)}${c.depth ? esc(c.name) : `<b>${esc(c.name)}</b>`}</a></td>
      ${m.studies.map((s) => { const n = row[s.id] || 0; return `<td class="q-cell" style="--a:${n ? 0.15 + 0.65 * n / max : 0}" title="${esc(s.label)}: ${n} excerpt(s)">${n || ""}</td>`; }).join("")}
      <td><b>${Object.keys(row).length}</b>/${m.studies.length}</td></tr>`; }).join("")}</table></div>` : `<p class="muted">No codes yet.</p>`}</div><div id="qside"></div>`;
  $$("[data-c]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); qShowExcerpts(+a.dataset.c, ov); }));
}

/* ---------------------------------------------------------------- findings + GRADE-CERQual */
async function qFindings(ov) {
  const list = await api("GET", P("/qual/findings"));
  const editId = +(qParams().get("edit") || 0);
  $("#qbody").innerHTML = `<div class="panel"><div class="row"><h3 style="margin:0">Summary of qualitative findings</h3><span class="spacer"></span><button class="primary" id="qaddf">+ Review finding</button></div>
    <p class="muted small">Write each review finding from your themes. Assess the four GRADE-CERQual components, then make an overall judgement of confidence: the extent to which the finding is a reasonable representation of the phenomenon of interest. Contributing studies are worked out from the excerpts coded under the finding's themes.</p>
    ${list.length ? `<div class="scroll-x"><table><tr><th>#</th><th>Summary of review finding</th><th>Studies contributing</th><th>CERQual confidence</th><th>Explanation</th><th></th></tr>
    ${list.map((f, i) => `<tr><td>${i + 1}</td><td>${esc(f.data.statement)}</td><td class="small">${f.studies.map((s) => esc(s.label)).join("; ") || `<span class="muted">none yet</span>`}</td>
      <td>${f.data.overall ? `<span class="pill ${CONF_CLASS[f.data.overall]}">${esc(f.data.overall)}</span>` : `<span class="muted small">not assessed</span>`}</td>
      <td class="small">${esc(f.data.overall_explanation || "")}</td><td><button class="small" data-f="${f.id}">Edit</button></td></tr>`).join("")}</table></div>`
    : `<p>No review findings yet.</p>`}</div><div id="qform"></div>`;
  $("#qaddf").onclick = () => qFindingForm(ov, null);
  $$("[data-f]").forEach((b) => (b.onclick = () => qFindingForm(ov, list.find((f) => f.id === +b.dataset.f))));
  if (editId) { const f = list.find((x) => x.id === editId); if (f) qFindingForm(ov, f); }
}

function qFindingForm(ov, f) {
  const d = f ? f.data : {};
  $("#qform").innerHTML = `<div class="panel"><h3>${f ? "Edit review finding" : "New review finding"}</h3><form id="qff">
    <label>Summary of the review finding</label><textarea name="statement" rows="3" required>${esc(d.statement || "")}</textarea>
    <label>Fuller description <span class="hint">optional narrative for the results section</span></label><textarea name="explanation" rows="3">${esc(d.explanation || "")}</textarea>
    <label>Themes this finding is based on</label><div id="qfpick">${codePicker(ov.codes, d.code_ids || [], "fcode")}</div>
    ${f ? `<p class="small">Studies contributing now: ${f.studies.map((s) => esc(s.label)).join("; ") || "none"}</p>` : ""}
    <h4 style="margin:16px 0 6px">GRADE-CERQual assessment</h4>
    <div class="grid q-g4">${ov.components.map(([k, l]) => `<div class="q-comp"><label>${esc(l)}</label>
      <select name="${k}_level"><option value="">Not assessed</option>${ov.levels.map((x) => `<option ${d[k]?.level === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
      <textarea name="${k}_explanation" rows="2" placeholder="Explain your judgement">${esc(d[k]?.explanation || "")}</textarea></div>`).join("")}</div>
    <div class="grid g2"><div><label>Overall CERQual assessment of confidence</label><select name="overall"><option value="">Not assessed</option>${ov.confidence.map((x) => `<option ${d.overall === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></div>
    <div><label>Explanation of the overall assessment</label><textarea name="overall_explanation" rows="2">${esc(d.overall_explanation || "")}</textarea></div></div>
    <p class="muted small">Start from high confidence and lower it for important concerns in any component. Explain every judgement.</p>
    <div class="row" style="margin-top:10px"><button class="primary">Save finding</button>${f ? `<button type="button" class="danger" id="qdelf">Delete</button>` : ""}</div></form></div>`;
  bindPicker($("#qfpick"));
  $("#qff").onsubmit = async (e) => {
    e.preventDefault();
    const fm = e.target, data = { statement: fm.statement.value, explanation: fm.explanation.value,
      code_ids: $$("input[name=fcode]:checked", fm).map((x) => +x.value), overall: fm.overall.value, overall_explanation: fm.overall_explanation.value };
    ov.components.forEach(([k]) => { data[k] = { level: fm[`${k}_level`].value, explanation: fm[`${k}_explanation`].value }; });
    if (f) await api("PUT", P(`/qual/findings/${f.id}`), { data }); else await api("POST", P("/qual/findings"), { data });
    toast("Finding saved");
    if ((qParams().get("view") || "coding") !== "findings" || qParams().get("edit")) qGo({ view: "findings" }); else viewQual();
  };
  $("#qdelf") && ($("#qdelf").onclick = async () => { if (!confirm("Delete this finding?")) return; await api("DELETE", P(`/qual/findings/${f.id}`)); viewQual(); });
  $("#qform").scrollIntoView({ behavior: "smooth", block: "start" });
}
