// Python embeds its patterns, handoff reasons and time-dependent replies.
// No browser input is sent, saved or added to the original message list.
const rules = JSON.parse($("#routing-rules").textContent);
const plans = new Map(Object.entries(rules.plans).map(([id, plan]) => {
  const m = byId.get(id);
  return [m.ticket_id, { m, plan }];
}));
const vocabulary = new Set(rules.vocabulary);
const dialog = $("#tools-dialog");
const offset = iso => iso.endsWith("Z") ? "Z" : iso.slice(-6);

function redact(value) {
  const pattern = rules.number.replaceAll("\\d", "\\p{Nd}");
  return value.replace(new RegExp(pattern, "gu"), number => {
    const digits = number.replace(/[^\p{Nd}]/gu, "");
    return digits.length === 12 && !number.startsWith("+") ? "[AADHAAR]" : "[PHONE]";
  });
}

function reviewTrial(subject, body, received) {
  const clean = [redact(subject), redact(body)];
  const raw = clean.join("\n").toLowerCase();
  const text = raw.replace(/\s+/g, " ").trim();
  const language = new RegExp(rules.hinglish).test(text) ? "hi-Latn" : "en";
  const result = { clean, language, intent: "unknown", draft: null };
  const handoff = reason => ({ ...result, reason });

  const ids = new Set();
  const ref = new RegExp(rules.reference, "y");
  for (const marker of raw.matchAll(new RegExp(rules.marker, "g"))) {
    ref.lastIndex = marker.index;
    const match = ref.exec(raw);
    if (!match) {
      result.issue = "Malformed ticket number. Ask for the complete SR reference.";
      break;
    }
    ids.add("SR-" + match[1]);
  }
  const id = ids.size === 1 && !result.issue ? [...ids][0] : null;
  const record = plans.get(id);
  if (record) result.source = record.m;
  for (const [intent, priority, pattern, reason] of rules.handoffs) {
    if (new RegExp("\\b(?:" + pattern + ")\\b").test(text)) {
      return { ...result, intent, priority, reason };
    }
  }
  if (!new RegExp(rules.status).test(text)) return handoff(rules.unknown);
  result.intent = "status";
  if (result.issue) return handoff(result.issue);
  if (!ids.size) return handoff("No ticket number. Ask for the complete SR reference.");
  if (ids.size > 1) return handoff("Multiple ticket numbers. Check which request is meant.");
  if (!record) return handoff("No exact match in this desk’s ticket records.");
  const rest = text.replace(new RegExp(rules.reference, "g"), " ").replace(/\bre:/g, " ");
  const words = rest.match(/\p{L}+/gu) || [];
  if (words.some(word => !vocabulary.has(word))) {
    return { ...handoff(rules.unfamiliar), intent: "unknown" };
  }
  const { plan } = record;
  if (plan.blocked) return handoff("This ticket already needs a person. " + plan.blocked);
  const when = Date.parse(received);
  if (!Number.isFinite(when) || when < Date.parse(data.exported_at)) {
    return handoff("The export is newer than this message. Verify the timeline.");
  }
  let outcome = plan.initial;
  for (const boundary of [plan.start, plan.end]) {
    if (boundary && when >= Date.parse(boundary.at)) outcome = boundary.outcome;
  }
  return { ...result, priority: outcome.priority, reason: outcome.reason, draft: outcome[language] };
}

function appendText(parent, tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  parent.append(element);
  return element;
}

const example = data.messages.find(m => m.draft && m.source_row?.visit_date) || data.messages[0];
const exampleRef = example?.ticket_id || "";
const trialTime = example?.received || data.exported_at;
$("#trial-zone").textContent = zone(trialTime);
const presets = [
  ["Status", "Service status", "Hi, any update on " + exampleRef + "?"],
  ["Hinglish", "Service request", exampleRef.toLowerCase().replace("-", " ") + " kab hoga please batao"],
  ["Safety", "Status", "Fridge chhune par current lagta hai. " + exampleRef],
  ["Incomplete ID", "Status", "When is the visit for " + exampleRef.slice(0, -1) + "?"]
];
function clearResult() {
  $("#trial-result").replaceChildren();
  $("#trial-result").hidden = true;
  for (const button of $("#examples").children) button.setAttribute("aria-pressed", "false");
}
for (const [name, subject, body] of presets) {
  const choice = appendText($("#examples"), "button", name);
  choice.addEventListener("click", () => {
    clearResult();
    choice.setAttribute("aria-pressed", "true");
    $("#trial-subject").value = subject;
    $("#trial-body").value = body;
    $("#trial-time").value = trialTime.slice(0, 16);
  });
}
$("#examples button").click();
$("#try-panel").addEventListener("input", clearResult);
$("#analyze").addEventListener("click", () => {
  const subject = $("#trial-subject"), body = $("#trial-body");
  subject.value = redact(subject.value);
  body.value = redact(body.value);
  if (!$("#trial-time").reportValidity()) return;
  const received = $("#trial-time").value + offset(trialTime);
  const result = reviewTrial(subject.value, body.value, received);
  const display = $("#trial-result");
  display.replaceChildren();
  display.hidden = false;
  display.classList.toggle("human", !result.draft);
  const kind = result.draft ? "Suggested reply" : result.priority === "urgent" ? "Urgent · Human only" : "Human only";
  appendText(display, "strong", kind + " · " + label(result.intent));
  if (result.draft) appendText(display, "p", result.draft).lang = result.language;
  appendText(display, "p", result.reason);
  const m = result.source;
  const elapsed = Math.floor((Date.parse(received) - Date.parse(data.exported_at)) / 60000);
  if (m) {
    const row = m.source_row;
    appendText(display, "small", ["Row " + m.source_row_number, row.ticket, row.product,
      label(row.status), row.visit_date, row.slot].filter(Boolean).join(" · "));
  }
  appendText(display, "small", age(elapsed) + " · " + (m ? "Exact match" : "No exact match"));
  display.scrollIntoView({ block: "nearest" });
});

function runChecks() {
  const drafts = data.messages.filter(m => m.draft);
  const ids = data.cases.flatMap(c => c.message_ids);
  const checks = [
    ["Every message appears in exactly one case", () =>
      new Set(ids).size === ids.length && ids.length === byId.size && ids.every(id => byId.has(id))],
    ["Only the latest email can have a reply", () =>
      data.cases.every(c => c.message_ids.slice(0, -1).every(id => !byId.get(id).draft))],
    ["Draft dates and slots match their own ticket row", () => drafts.every(m => {
      const row = m.source_row;
      const dates = m.draft.match(/\d{4}-\d{2}-\d{2}/g) || [];
      return row && row.ticket === m.ticket_id && (row.visit_date ?
        dates.length === 1 && dates[0] === row.visit_date && m.draft.includes(row.slot) : !dates.length);
    })],
    ["Browser reproduces each current Python draft", () => drafts.every(m =>
      reviewTrial(m.subject, m.body, m.received).draft === m.draft)],
    ["Safety overrides a status subject", () => {
      const trial = reviewTrial("Status", "Smoke from unit " + exampleRef, trialTime);
      return trial.priority === "urgent" && !trial.draft;
    }],
    ["Incomplete references never return a ticket", () => {
      const trial = reviewTrial("Status", exampleRef.slice(0, -1), trialTime);
      return !trial.source && !trial.draft;
    }],
    ["Sensitive numbers are masked", () =>
      redact("1234/".repeat(2) + "5678") === "[AADHAAR]" && redact("98765".repeat(2)) === "[PHONE]"]
  ];
  $("#check-results").replaceChildren();
  let passed = 0;
  for (const [name, test] of checks) {
    let ok = false;
    try { ok = Boolean(test()); } catch { /* Keep reporting independent checks. */ }
    if (ok) passed++;
    const line = appendText($("#check-results"), "li", name);
    appendText(line, "b", ok ? "Pass" : "Fail").classList.toggle("fail", !ok);
  }
  $("#check-count").textContent = passed + " of " + checks.length + " passed";
}
$("#run-checks").addEventListener("click", runChecks);

function openTools(id) {
  for (const tab of dialog.querySelectorAll("[data-page]")) {
    const active = tab.dataset.page === id;
    tab.setAttribute("aria-pressed", String(active));
    $("#" + tab.dataset.page).hidden = !active;
  }
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  $("#tool-notice").textContent = "";
}
$("#try").addEventListener("click", () => openTools("try-panel"));
$("#run").addEventListener("click", () => openTools("run-panel"));
for (const tab of dialog.querySelectorAll("[data-page]")) {
  tab.addEventListener("click", () => openTools(tab.dataset.page));
}
$("#close-tools").addEventListener("click", () => dialog.close());
dialog.addEventListener("close", () => $("#examples button").click());
dialog.addEventListener("click", event => {
  if (event.target !== dialog) return;
  const box = dialog.getBoundingClientRect();
  if (event.clientX < box.left || event.clientX > box.right ||
      event.clientY < box.top || event.clientY > box.bottom) dialog.close();
});
for (const code of dialog.querySelectorAll("pre code")) {
  const button = appendText(code.parentElement, "button", "Copy");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = "Copied";
      setTimeout(() => button.textContent = "Copy", 1600);
    } catch {
      window.getSelection().selectAllChildren(code);
      $("#tool-notice").textContent = "Command selected. Use your device’s Copy command.";
    }
  });
}
