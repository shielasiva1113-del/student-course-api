const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const page = document.body.dataset.page;

async function api(url, method = "GET", body) {
  const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || "Request failed");
  return d;
}
function toast(msg, err) {
  const t = $("#toast");
  t.textContent = msg; t.className = "show" + (err ? " err" : "");
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.className = ""), 2500);
}
const run = (fn) => fn().catch((e) => toast(e.message, true));

// Navigation
const links = [["home", "/", "Dashboard"], ["students", "/students", "Students"], ["courses", "/courses", "Courses"], ["enrollment", "/enrollment", "Enrollment"], ["announcements", "/announcements", "Announcements"]];
$("#nav").innerHTML = "<b>🎓 Campus Connect</b>" + links.map(([k, u, n]) => `<a href="${u}" class="${k === page ? "active" : ""}">${n}</a>`).join("");

// Generic CRUD pages
const CONFIG = {
  students: { api: "/api/students", fields: [["name", "Full name"], ["email", "Email", "email"], ["major", "Major"]], cols: ["name", "email", "major"] },
  courses: { api: "/api/courses", fields: [["code", "Code"], ["title", "Title"], ["credits", "Credits", "number"], ["capacity", "Capacity", "number"], ["instructor", "Instructor"]], cols: ["code", "title", "credits", "instructor", "seats"] },
  announcements: { api: "/api/announcements", fields: [["title", "Title"], ["message", "Message", "textarea"]], cols: ["title", "message", "created_at"] },
};

function crudPage(cfg) {
  let data = [], editId = null;
  const req = (n) => !["major", "instructor"].includes(n);
  $("#app").innerHTML = `
    <div class="card"><form id="f">${cfg.fields.map(([n, l, t]) => t === "textarea"
      ? `<label>${l}<textarea name="${n}" rows="2" ${req(n) ? "required" : ""}></textarea></label>`
      : `<label>${l}<input name="${n}" type="${t || "text"}" ${t === "number" ? 'min="1"' : ""} ${req(n) ? "required" : ""}></label>`).join("")}
      <div><button>Save</button> <button type="button" class="ghost" id="cancel" hidden>Cancel</button></div></form></div>
    <div class="card"><input class="search" id="q" placeholder="Search…"><div class="table-wrap" id="tbl"></div></div>`;
  const f = $("#f");
  const reset = () => { f.reset(); editId = null; $("#cancel").hidden = true; };
  function draw() {
    const q = $("#q").value.toLowerCase();
    const list = data.filter((r) => JSON.stringify(r).toLowerCase().includes(q));
    $("#tbl").innerHTML = list.length ? `<table><tr>${cfg.cols.map((c) => `<th>${c.replace("_", " ")}</th>`).join("")}<th></th></tr>` +
      list.map((r) => `<tr>${cfg.cols.map((c) => `<td>${c === "seats" ? `${r.enrolled}/${r.capacity}` : esc(r[c])}</td>`).join("")}
      <td class="actions"><button class="sm ghost" data-e="${r.id}">Edit</button><button class="sm danger" data-d="${r.id}">Delete</button></td></tr>`).join("") + "</table>"
      : '<div class="empty">No records found.</div>';
  }
  const load = () => run(async () => { data = await api(cfg.api); draw(); });
  f.onsubmit = (e) => { e.preventDefault(); run(async () => {
    const body = Object.fromEntries(new FormData(f));
    await (editId ? api(`${cfg.api}/${editId}`, "PUT", body) : api(cfg.api, "POST", body));
    toast(editId ? "Updated" : "Added"); reset(); await load();
  }); };
  $("#cancel").onclick = reset;
  $("#q").oninput = draw;
  $("#tbl").onclick = (e) => {
    const { e: eid, d: did } = e.target.dataset;
    if (eid) {
      const r = data.find((x) => x.id == eid); editId = r.id;
      cfg.fields.forEach(([n]) => (f.elements[n].value = r[n] ?? ""));
      $("#cancel").hidden = false; f.scrollIntoView({ behavior: "smooth" });
    }
    if (did && confirm("Delete this record?")) run(async () => { await api(`${cfg.api}/${did}`, "DELETE"); toast("Deleted"); await load(); });
  };
  load();
}

// Enrollment page
function enrollmentPage() {
  $("#app").innerHTML = `
    <div class="card"><form id="f">
      <label>Student<select name="student_id" id="s" required></select></label>
      <label>Course<select name="course_id" id="c" required></select></label>
      <div><button>Enroll</button></div></form></div>
    <div class="card"><div class="table-wrap" id="tbl"></div></div>`;
  const load = () => run(async () => {
    const [s, c, e] = await Promise.all([api("/api/students"), api("/api/courses"), api("/api/enrollments")]);
    $("#s").innerHTML = '<option value="">Select student</option>' + s.map((x) => `<option value="${x.id}">${esc(x.name)}</option>`).join("");
    $("#c").innerHTML = '<option value="">Select course</option>' + c.map((x) => `<option value="${x.id}" ${x.enrolled >= x.capacity ? "disabled" : ""}>${esc(x.code)} — ${esc(x.title)} (${x.enrolled}/${x.capacity})</option>`).join("");
    $("#tbl").innerHTML = e.length ? "<table><tr><th>Student</th><th>Course</th><th>Date</th><th></th></tr>" +
      e.map((r) => `<tr><td>${esc(r.student)}</td><td>${esc(r.code)} — ${esc(r.title)}</td><td>${esc(r.enrolled_at)}</td><td><button class="sm danger" data-d="${r.id}">Drop</button></td></tr>`).join("") + "</table>"
      : '<div class="empty">No enrollments yet.</div>';
  });
  $("#f").onsubmit = (ev) => { ev.preventDefault(); run(async () => {
    await api("/api/enrollments", "POST", { student_id: +$("#s").value, course_id: +$("#c").value });
    toast("Enrolled successfully"); await load();
  }); };
  $("#tbl").onclick = (ev) => { const id = ev.target.dataset.d;
    if (id && confirm("Drop this enrollment?")) run(async () => { await api(`/api/enrollments/${id}`, "DELETE"); toast("Dropped"); await load(); }); };
  load();
}

// Dashboard
function homePage() {
  run(async () => {
    const [s, a] = await Promise.all([api("/api/stats"), api("/api/announcements")]);
    $("#app").innerHTML = `<div class="stats">${[["students", "Students"], ["courses", "Courses"], ["enrollments", "Enrollments"], ["announcements", "Announcements"]]
      .map(([k, l]) => `<div class="card stat"><strong>${s[k]}</strong><span>${l}</span></div>`).join("")}</div>
      <div class="card"><h3>Latest announcements</h3>${a.slice(0, 5).map((x) => `<div class="ann"><b>${esc(x.title)}</b><br>${esc(x.message)}<br><small>${esc(x.created_at)}</small></div>`).join("") || '<div class="empty">None yet.</div>'}</div>`;
  });
}

if (CONFIG[page]) crudPage(CONFIG[page]);
else if (page === "enrollment") enrollmentPage();
else homePage();
