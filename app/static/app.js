const $ = (id) => document.getElementById(id);
let sessionId = null;

function show(...ids) { ids.forEach((i) => ($(i).hidden = false)); }
function hide(...ids) { ids.forEach((i) => ($(i).hidden = true)); }

function setLoading(text) {
  $("loading-text").textContent = text;
  show("loading");
}

async function api(path, options) {
  const res = await fetch(path, options);
  let data = null;
  try { data = await res.json(); } catch (_) {}
  if (!res.ok) throw new Error((data && data.detail) || `Request failed (${res.status})`);
  return data;
}

function post(path, body) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function fillList(id, items) {
  const el = $(id);
  el.innerHTML = "";
  (items.length ? items : ["—"]).forEach((t) => {
    const li = document.createElement("li");
    li.textContent = t;
    el.appendChild(li);
  });
}

function fillChips(id, items) {
  const el = $(id);
  el.innerHTML = "";
  if (!items.length) { el.textContent = "None"; return; }
  items.forEach((t) => {
    const s = document.createElement("span");
    s.textContent = t;
    el.appendChild(s);
  });
}

function scoreColor(n) {
  return n >= 75 ? "var(--good)" : n >= 50 ? "var(--warn)" : "var(--bad)";
}

// ---------- Analyze ----------
$("analyze-btn").addEventListener("click", async () => {
  const file = $("resume").files[0];
  const jd = $("jd").value.trim();
  hide("input-error");
  if (!file) return showError("Please choose your resume PDF.");
  if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf"))
    return showError("The resume must be a PDF file.");
  if (jd.length < 30) return showError("Please paste the job description.");

  const form = new FormData();
  form.append("resume", file);
  form.append("job_description", jd);

  $("analyze-btn").disabled = true;
  hide("input-card");
  setLoading("Reading your resume and comparing it with the job...");
  try {
    const data = await api("/api/analyze", { method: "POST", body: form });
    sessionId = data.session_id;
    renderReview(data.review);
    hide("loading");
    show("review-card", "restart");
  } catch (e) {
    hide("loading");
    show("input-card");
    showError(e.message);
  } finally {
    $("analyze-btn").disabled = false;
  }
});

function showError(msg) {
  $("input-error").textContent = msg;
  show("input-error");
}

function renderReview(r) {
  $("score-num").textContent = r.match_score;
  $("score-ring").style.borderColor = scoreColor(r.match_score);
  $("summary").textContent = r.summary;
  fillChips("matched", r.matched_skills);
  fillChips("missing", r.missing_skills);
  fillList("strengths", r.strengths);
  fillList("improvements", r.improvements);
}

// ---------- Study plan ----------
$("study-btn").addEventListener("click", async () => {
  hide("interview-card", "plan-card");
  $("study-btn").disabled = true;
  setLoading("Building your weekly study plan...");
  try {
    const plan = await post("/api/study-plan", { session_id: sessionId });
    renderPlan(plan);
    hide("loading");
    show("plan-card");
    $("plan-card").scrollIntoView({ behavior: "smooth" });
  } catch (e) {
    hide("loading");
    alert(e.message);
  } finally {
    $("study-btn").disabled = false;
  }
});

function renderPlan(plan) {
  const box = $("plan");
  box.innerHTML = "";
  $("plan-weeks").textContent = plan.weeks.length ? `${plan.total_weeks} weeks` : "";
  if (!plan.weeks.length) {
    box.textContent = plan.note || "No skill gaps found.";
    return;
  }
  plan.weeks.forEach((w) => {
    const div = document.createElement("div");
    div.className = "week";
    const h = document.createElement("h4");
    h.textContent = `Week ${w.week}: ${w.focus}`;
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `${w.hours || "?"} hrs · ${(w.skills || []).join(", ")}`;
    div.append(h, meta);
    [["Tasks", w.tasks], ["Resources", w.resources]].forEach(([label, items]) => {
      if (!items || !items.length) return;
      const t = document.createElement("strong");
      t.textContent = label;
      const ul = document.createElement("ul");
      items.forEach((x) => { const li = document.createElement("li"); li.textContent = x; ul.appendChild(li); });
      div.append(t, ul);
    });
    box.appendChild(div);
  });
}

// ---------- Mock interview ----------
$("interview-btn").addEventListener("click", async () => {
  hide("plan-card");
  $("interview-btn").disabled = true;
  setLoading("Preparing interview questions...");
  try {
    const q = await post("/api/interview/start", { session_id: sessionId });
    resetInterviewUI();
    showQuestion(q);
    hide("loading");
    show("interview-card");
    $("interview-card").scrollIntoView({ behavior: "smooth" });
  } catch (e) {
    hide("loading");
    alert(e.message);
  } finally {
    $("interview-btn").disabled = false;
  }
});

let nextQ = null;

function resetInterviewUI() {
  hide("feedback", "next-btn", "interview-summary");
  show("submit-answer");
  $("answer").value = "";
  $("answer").disabled = false;
}

function showQuestion(q) {
  $("progress").textContent = `Question ${q.index + 1} of ${q.total}`;
  $("question").textContent = q.question;
}

$("submit-answer").addEventListener("click", async () => {
  const answer = $("answer").value.trim();
  if (!answer) return alert("Please type an answer first.");
  $("submit-answer").disabled = true;
  $("answer").disabled = true;
  try {
    const res = await post("/api/interview/answer", { session_id: sessionId, answer });
    const fb = res.feedback;
    $("feedback").innerHTML = "";
    const s = document.createElement("div");
    s.className = "fscore";
    s.style.color = scoreColor(fb.score * 10);
    s.textContent = `Score: ${fb.score}/10`;
    const p1 = document.createElement("p");
    p1.textContent = fb.feedback;
    const p2 = document.createElement("p");
    const tip = document.createElement("strong");
    tip.textContent = "Tip: ";
    p2.append(tip, document.createTextNode(fb.better_answer_tip));
    $("feedback").append(s, p1, p2);
    show("feedback");
    hide("submit-answer");

    if (res.done) {
      const sum = $("interview-summary");
      sum.textContent = `Interview complete! Your average score: ${res.average_score}/10. Try the study plan to close your skill gaps.`;
      show("interview-summary");
    } else {
      nextQ = { index: res.index, total: res.total, question: res.question };
      show("next-btn");
    }
  } catch (e) {
    alert(e.message);
    $("answer").disabled = false;
  } finally {
    $("submit-answer").disabled = false;
  }
});

$("next-btn").addEventListener("click", () => {
  resetInterviewUI();
  showQuestion(nextQ);
});

// ---------- Restart ----------
$("restart").addEventListener("click", () => {
  sessionId = null;
  hide("review-card", "interview-card", "plan-card", "restart");
  $("resume").value = "";
  $("jd").value = "";
  show("input-card");
});
