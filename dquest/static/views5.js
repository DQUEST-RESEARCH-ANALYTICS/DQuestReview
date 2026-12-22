// Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
/* Organisations: shared ownership of reviews, organisation roles and a dashboard of all reviews. */

const ORG_ROLES = [["admin", "Admin"], ["member", "Member"], ["viewer", "Viewer (read-only)"]];

async function renderOrgsPanel(el) {
  const orgs = await api("GET", "/api/orgs");
  el.innerHTML = `<h2>Organisations</h2>
    <p class="small muted">Put a department's or team's reviews in one organisation, so they belong to it, not to one person, and stay when staff or students leave.</p>
    ${orgs.length ? `<table>${orgs.map((o) => `<tr class="click" data-org="${o.id}"><td><b>${esc(o.name)}</b></td>
      <td class="small">${nI(o.n_reviews)} review${o.n_reviews === 1 ? "" : "s"} · ${nI(o.n_members)} member${o.n_members === 1 ? "" : "s"}</td><td>${pill(o.my_role)}</td></tr>`).join("")}</table>` : ""}
    <form id="neworg" class="row" style="margin-top:10px"><input name="name" placeholder="e.g. Department of Demography and Social Statistics" required><button>Create organisation</button></form>`;
  $$("[data-org]", el).forEach((tr) => (tr.onclick = () => (location.hash = `#/org/${tr.dataset.org}`)));
  $("#neworg", el).onsubmit = async (e) => {
    e.preventDefault();
    const o = await api("POST", "/api/orgs", Object.fromEntries(new FormData(e.target)));
    location.hash = `#/org/${o.id}`;
  };
}

async function viewOrg(oid) {
  const [o, d] = await Promise.all([api("GET", `/api/orgs/${oid}`), api("GET", `/api/orgs/${oid}/dashboard`)]);
  const admin = o.my_role === "admin", t = d.totals;
  $("#crumb").innerHTML = `/ <b>${esc(o.name)}</b> <span class="muted small">(organisation ${esc(o.my_role)})</span>`;
  const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0);
  app.innerHTML = `<div class="grid g4" style="margin-bottom:16px">
      ${[["Reviews", t.reviews], ["Records", t.records], ["Screened", t.screened], ["Included", t.included], ["Open conflicts", t.conflicts]]
        .map(([l, v]) => `<div class="stat"><div class="muted small">${l}</div><div style="font-size:1.4rem;font-weight:650">${nI(v)}</div></div>`).join("")}</div>
    <div class="panel"><h2>Reviews</h2>
      ${d.reviews.length ? `<div class="scroll-x"><table><tr><th>Review</th><th>Owners</th><th>Team</th><th>Title/abstract screened</th><th>Included</th><th>Conflicts</th><th>Last activity</th></tr>
      ${d.reviews.map((r) => `<tr class="click" data-p="${r.id}"><td><b>${esc(r.name)}</b></td><td class="small">${esc(r.owners.join(", "))}</td><td>${r.team}</td>
        <td><div class="small">${nI(r.screened)} of ${nI(r.records)} (${pct(r.screened, r.records)}%)</div><div class="bar" style="height:6px;margin-top:3px"><span style="width:${pct(r.screened, r.records)}%;background:var(--accent)"></span></div></td>
        <td>${nI(r.included)}</td><td>${r.conflicts ? `<b>${nI(r.conflicts)}</b>` : "0"}</td><td class="small">${esc((r.last_activity || "").slice(0, 10))}</td></tr>`).join("")}</table></div>`
        : `<p class="muted">No reviews in this organisation yet. A review's owner adds it from the review's Settings → Organisation.</p>`}</div>
    <div class="panel"><h2>Members</h2>
      <table>${o.members.map((m) => `<tr><td>${esc(m.display_name)} <span class="muted small">@${esc(m.username)}</span></td>
        <td>${admin ? `<select data-role="${esc(m.username)}" style="max-width:200px">${ORG_ROLES.map(([k, l]) => `<option value="${k}" ${m.role === k ? "selected" : ""}>${l}</option>`).join("")}</select>` : pill(m.role)}</td>
        <td>${admin || m.id === S.user.id ? `<button class="small danger" data-out="${m.id}">${m.id === S.user.id ? "Leave" : "Remove"}</button>` : ""}</td></tr>`).join("")}</table>
      ${admin ? `<form id="addm" class="row" style="margin-top:10px"><input name="username" placeholder="Username of a registered user" required>
        <select name="role" style="max-width:200px">${ORG_ROLES.map(([k, l]) => `<option value="${k}" ${k === "member" ? "selected" : ""}>${l}</option>`).join("")}</select><button>Add</button></form>
        <p class="muted small"><b>Admins</b> manage members and are owners of every review here. <b>Members</b> can add their own reviews. <b>Viewers</b> can open every review but change nothing.
        When someone is removed, their reviews stay in the organisation. A review left without an owner gets you as its owner.</p>` : ""}</div>
    ${admin ? `<div class="panel"><h2>Organisation</h2><form id="ren" class="row"><input name="name" value="${esc(o.name)}" required><button>Rename</button></form>
      <div class="row" style="margin-top:10px"><button class="danger" id="delorg">Delete organisation</button><span class="muted small">Only when it has no reviews.</span></div></div>` : ""}`;
  $$("[data-p]").forEach((tr) => (tr.onclick = () => (location.hash = `#/p/${tr.dataset.p}/overview`)));
  $$("[data-role]").forEach((s) => (s.onchange = async () => {
    try { await api("POST", `/api/orgs/${oid}/members`, { username: s.dataset.role, role: s.value }); toast("Role changed"); } catch (e) { viewOrg(oid); }
  }));
  $$("[data-out]").forEach((b) => (b.onclick = async () => {
    const me = +b.dataset.out === S.user.id;
    if (!confirm(me ? "Leave this organisation? You lose access to its reviews unless you are a member of them." : "Remove this person? Their reviews stay in the organisation.")) return;
    await api("DELETE", `/api/orgs/${oid}/members/${b.dataset.out}`);
    if (me) location.hash = "#/"; else viewOrg(oid);
  }));
  $("#addm") && ($("#addm").onsubmit = async (e) => { e.preventDefault(); await api("POST", `/api/orgs/${oid}/members`, Object.fromEntries(new FormData(e.target))); viewOrg(oid); });
  $("#ren") && ($("#ren").onsubmit = async (e) => { e.preventDefault(); await api("PATCH", `/api/orgs/${oid}`, Object.fromEntries(new FormData(e.target))); viewOrg(oid); });
  $("#delorg") && ($("#delorg").onclick = async () => { if (confirm("Delete this organisation?")) { await api("DELETE", `/api/orgs/${oid}`); location.hash = "#/"; } });
}

async function renderReviewOrg(el) {
  const p = S.project, orgs = await api("GET", "/api/orgs").catch(() => []);
  const mine = orgs.filter((o) => o.my_role === "admin" || o.my_role === "member");
  const cur = p.org, curRole = cur && orgs.find((o) => o.id === cur.id)?.my_role;
  const canMoveOut = cur && curRole === "admin";
  el.innerHTML = `<h2>Organisation</h2>
    <p class="small">${cur ? `This review belongs to <a href="#/org/${cur.id}"><b>${esc(cur.name)}</b></a>. Its admins are owners of the review, and it stays with the organisation when people leave.`
      : "This review belongs to its owners. Move it into an organisation so the organisation keeps it when people leave."}</p>
    ${isOwner() && (!cur || canMoveOut) && (mine.length || cur) ? `<div class="row"><select id="orgsel" style="max-width:320px">
      <option value="">No organisation</option>${mine.map((o) => `<option value="${o.id}" ${cur?.id === o.id ? "selected" : ""}>${esc(o.name)}</option>`).join("")}</select>
      <button id="orgsave">Save</button></div>` : ""}
    ${!mine.length && !cur ? `<p class="muted small">You are not in an organisation yet. Create one from the home page.</p>` : ""}`;
  $("#orgsave", el) && ($("#orgsave", el).onclick = async () => {
    const v = $("#orgsel", el).value;
    await api("PUT", P("/org"), { org_id: v ? +v : null });
    toast("Saved"); S.project = null; route();
  });
}

/* Personal API keys for scripts that use the REST API (documented at /docs). */
async function renderApiKeys(el) {
  const keys = await api("GET", "/api/me/api-keys");
  el.innerHTML = `<h2>API keys</h2>
    <p class="small">Scripts and other tools can use DQuestReview's API with a key, sent as <code>Authorization: Bearer &lt;key&gt;</code>.
      A key can do everything you can, so keep it secret. <a href="/docs" target="_blank" rel="noopener">API reference</a></p>
    ${keys.length ? `<table>${keys.map((k) => `<tr><td><b>${esc(k.name)}</b><br><span class="muted small"><code>${esc(k.prefix)}…</code> · created ${esc(k.created_at.slice(0, 10))}${k.last_used_at ? ` · last used ${esc(k.last_used_at.slice(0, 10))}` : " · never used"}</span></td>
      <td><button class="small danger" data-revoke="${k.id}">Revoke</button></td></tr>`).join("")}</table>` : ""}
    <form id="newkey" class="row" style="margin-top:10px"><input name="name" placeholder="What is it for? e.g. R analysis script" maxlength="80"><button>Create key</button></form>
    <div id="keyshow"></div>`;
  $("#newkey", el).onsubmit = async (e) => {
    e.preventDefault();
    const k = await api("POST", "/api/me/api-keys", Object.fromEntries(new FormData(e.target)));
    await renderApiKeys(el);
    $("#keyshow", el).innerHTML = `<div class="ai-box small" style="margin-top:10px">Copy this key now. It is shown only once:<br><code style="word-break:break-all">${esc(k.key)}</code>
      <div class="row" style="margin-top:6px"><button class="small" id="cpkey">Copy</button></div></div>`;
    $("#cpkey", el).onclick = async () => { try { await navigator.clipboard.writeText(k.key); toast("Key copied"); } catch { prompt("Copy this key:", k.key); } };
  };
  $$("[data-revoke]", el).forEach((b) => (b.onclick = async () => {
    if (!confirm("Revoke this key? Scripts using it will stop working.")) return;
    await api("DELETE", `/api/me/api-keys/${b.dataset.revoke}`); renderApiKeys(el);
  }));
}
