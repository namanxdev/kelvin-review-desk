"use strict";

const $ = selector => document.querySelector(selector);
const data = JSON.parse($("#review-data").textContent);
const byId = new Map(data.messages.map(m => [m.id, m]));
const storageKey = "kelvin.review." + data.dataset_id;
const changes = new Map();
let filter = "all";
let visible = [];
let selected = data.cases[0];

// Never persist a message or draft in browser storage.
function sessionOnly() {
  $("#storage-note").textContent = "Session only";
  $(".local").title = "Browser storage unavailable. Changes will be lost on reload.";
}

try {
  const saved = JSON.parse(localStorage.getItem(storageKey) || "[]");
  for (const [id, reviewer, reviewed] of saved) {
    if (/^Reviewer [123]$/.test(reviewer) && typeof reviewed === "boolean") {
      changes.set(id, { reviewer, reviewed });
    }
  }
} catch {
  sessionOnly();
}

function state(c) {
  return changes.get(c.id) || { reviewer: c.reviewer, reviewed: false };
}

function update(patch) {
  const previousIndex = visible.indexOf(selected);
  changes.set(selected.id, { ...state(selected), ...patch });
  try {
    const entries = Array.from(changes, ([id, value]) => [id, value.reviewer, value.reviewed]);
    localStorage.setItem(storageKey, JSON.stringify(entries));
  } catch {
    sessionOnly();
  }
  refresh(previousIndex);
}

function avatar(element, reviewer) {
  const number = reviewer.slice(-1);
  element.dataset.reviewer = number;
  element.textContent = "R" + number;
  element.title = reviewer;
}

function clock(iso) {
  return iso.slice(11, 16);
}

function date(iso) {
  // Keep the sender's calendar day, even on machines in other time zones.
  const [year, month, day] = iso.slice(0, 10).split("-");
  const months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
  return Number(day) + " " + months[Number(month) - 1] + " " + year;
}

function zone(iso) {
  return iso.endsWith("Z") ? "UTC" : "UTC" + iso.slice(-6);
}

function age(minutes) {
  const absolute = Math.abs(minutes);
  const hours = Math.floor(absolute / 60);
  const text = (hours ? hours + "h " : "") + absolute % 60 + "m";
  return minutes < 0 ? "Export " + text + " after receipt" : "Export " + text + " old at receipt";
}

function label(value) {
  return value[0].toUpperCase() + value.slice(1).replaceAll("_", " ");
}

function caseButton(c) {
  const row = $("#case-template").content.firstElementChild.cloneNode(true);
  const latest = byId.get(c.latest_id);
  const { reviewed, reviewer } = state(c);
  const badge = reviewed ? "reviewed" : c.priority === "urgent" ? "urgent" : c.decision;
  const names = { reviewed: "Reviewed", urgent: "Urgent", human: "Human only", draft: "Draft ready" };
  const icons = { reviewed: "check", urgent: "flag", human: "human", draft: "draft" };
  row.dataset.badge = badge;
  row.querySelector(".case-flag").toggleAttribute("hidden", reviewed || c.priority !== "high");
  row.setAttribute("aria-current", String(selected === c));
  row.querySelector(".case-title").textContent = byId.get(c.message_ids[0]).subject;
  row.querySelector("time").textContent = clock(latest.received);
  row.querySelector(".preview").textContent = latest.body;
  row.querySelector(".badge use").setAttribute("href", "#" + icons[badge]);
  row.querySelector(".badge span").textContent = names[badge];
  row.querySelector(".reference").textContent = latest.ticket_id || latest.id;
  row.querySelector(".thread-size").hidden = c.message_ids.length < 2;
  row.querySelector(".thread-size span").textContent = c.message_ids.length;
  avatar(row.querySelector(".avatar"), reviewer);
  row.addEventListener("click", () => show(c, true));
  return row;
}

function messageItem(m, first, latest) {
  const item = $("#message-template").content.firstElementChild.cloneNode(true);
  const stamp = item.querySelector("time");
  stamp.textContent = clock(m.received);
  stamp.dateTime = m.received;
  if (date(m.received) !== date(latest.received) || zone(m.received) !== zone(latest.received)) {
    stamp.textContent += " " + date(m.received) + " " + zone(m.received);
  }
  item.querySelector(".stamp span").textContent = m.id;
  item.title = m.subject + " · " + age(m.export_age_minutes);
  if (m.subject.replace(/^(re:\s*)+/i, "") !== first.subject.replace(/^(re:\s*)+/i, "")) {
    item.querySelector("strong").textContent = m.subject;
  }
  item.querySelector("p").textContent = m.body;
  return item;
}

function evidence(m) {
  const source = m.source_row;
  const graphics = new Map([
    ["Split AC", "ac"], ["Microwave", "microwave"], ["Refrigerator", "refrigerator"],
    ["Chimney", "chimney"], ["Front-load washer", "washer"], ["Top-load washer", "top-load"],
    ["Dishwasher", "dishwasher"], ["Water purifier", "purifier"]
  ]);
  const art = source ? graphics.get(source.product) : "unmatched";
  $(".blueprint").hidden = !art;
  $("#product-art").setAttribute("href", "#" + art);
  $("#row-number").hidden = !source;
  $("#row-number").textContent = source ? "Row " + m.source_row_number : "";
  $("#missing").hidden = Boolean(source);
  const fields = $("#fields");
  fields.replaceChildren();
  if (source) {
    for (const key of ["ticket", "product", "status", "visit_date", "slot"]) {
      const term = document.createElement("dt");
      const value = document.createElement("dd");
      term.textContent = label(key);
      value.textContent = source[key] ?? "Not set";
      if (key === "status" && source.status) {
        value.textContent = label(source.status);
        value.dataset.status = source.status;
      }
      fields.append(term, value);
    }
  }
  $("#age").textContent = age(m.export_age_minutes);
  $("#jump-to-source").hidden = !source;
  $("#jump-to-source span").textContent = "Row " + m.source_row_number + " · " + age(m.export_age_minutes);
  const at = data.exported_at;
  $("#as-of").textContent = "As of " + date(at) + ", " + clock(at) + " " + zone(at);
}

function show(c, open = false) {
  const changed = c !== selected;
  selected = c;
  const index = visible.indexOf(c);
  const buttons = $("#queue").children;
  for (const button of buttons) button.setAttribute("aria-current", "false");
  buttons[index].setAttribute("aria-current", "true");
  if (open) document.body.classList.add("view-case");
  if (changed || open) {
    $("main").scrollTop = 0;
    buttons[index].scrollIntoView({ block: "nearest" });
  }

  const first = byId.get(c.message_ids[0]);
  const m = byId.get(c.latest_id);
  const { reviewed, reviewer } = state(c);
  $("#case-ref span").textContent = m.ticket_id || m.id;
  $("#case-ref use").setAttribute("href", m.ticket_id ? "#ticket" : "#mail");
  $("#intent").textContent = label(c.intent);
  $("#priority").hidden = c.priority === "normal";
  $("#priority").dataset.priority = c.priority;
  $("#priority span").textContent = c.priority === "urgent" ? "Urgent" : "High priority";
  $("#position").textContent = (index + 1) + " of " + visible.length;
  $("#previous").disabled = index === 0;
  $("#next").disabled = index === visible.length - 1;
  $("#subject").textContent = first.subject;
  $("#owner").value = reviewer;
  avatar($(".owner-picker .avatar"), reviewer);
  $("#review").setAttribute("aria-pressed", String(reviewed));
  $("#review span").textContent = reviewed ? "Reopen case" : "Mark reviewed";
  $("#count").textContent = c.message_ids.length;
  $("#day").textContent = date(m.received) + " · " + zone(m.received);
  $("#thread").replaceChildren(...c.message_ids.map(id => messageItem(byId.get(id), first, m)));

  const hasDraft = c.decision === "draft" && Boolean(m.draft);
  $("#response").classList.toggle("human", !hasDraft);
  $("#response h3 use").setAttribute("href", hasDraft ? "#draft" : "#human");
  $("#response h3 span").textContent = hasDraft ? "Suggested reply" : "Human review only";
  $("#language").textContent = m.language === "hi-Latn" ? "Hinglish" : "English";
  $("#copy-draft").hidden = !hasDraft;
  $("#draft-text").textContent = hasDraft ? m.draft : c.reason;
  $("#draft-text").lang = hasDraft ? m.language : "en";
  $("#reason span").textContent = hasDraft ? c.reason : "No reply drafted. This case needs a team member.";
  evidence(m);
  if (open && matchMedia("(max-width: 760px)").matches) $("#subject").focus({ preventScroll: true });
}

function matches(c, mode) {
  return mode === "all" || c.decision === mode || (mode === "urgent" && c.priority === "urgent");
}

function refresh(fallbackIndex = 0) {
  const reviewed = data.cases.filter(c => state(c).reviewed).length;
  $("#meter").max = data.cases.length || 1;
  $("#meter").value = reviewed;
  $("#completion").textContent = reviewed + " of " + data.cases.length + " reviewed";
  $("#percent").textContent = Math.round(100 * reviewed / (data.cases.length || 1)) + "%";
  const query = $("#search").value.toLowerCase().trim();
  const reviewer = $("#team-filter").value;
  const status = $("#state-filter").value;
  const filtered = data.cases.filter(c => {
    if (reviewer && reviewer !== state(c).reviewer) return false;
    if (status !== "all" && (status === "reviewed") !== state(c).reviewed) return false;
    if (!query) return true;
    return c.message_ids.some(id => {
      const m = byId.get(id);
      return [m.id, m.ticket_id, m.subject, m.body, m.source_row?.product, label(c.intent)]
        .join(" ").toLowerCase().includes(query);
    });
  });
  for (const button of $("#filters").children) {
    const mode = button.dataset.filter;
    button.setAttribute("aria-pressed", String(mode === filter));
    button.querySelector("span").textContent = filtered.filter(c => matches(c, mode)).length;
  }
  visible = filtered.filter(c => matches(c, filter));
  $("#queue").replaceChildren(...visible.map(caseButton));
  $("#detail").hidden = !visible.length;
  $("#no-selection").hidden = $("#no-results").hidden = Boolean(visible.length);
  if (visible.length) {
    show(visible.includes(selected) ? selected : visible[Math.min(fallbackIndex, visible.length - 1)]);
  } else {
    selected = null;
    document.body.classList.remove("view-case");
  }
}

let timer;
function notify(message) {
  clearTimeout(timer);
  $("#notice").textContent = message;
  timer = setTimeout(() => $("#notice").textContent = "", 3200);
}

$("#search").addEventListener("input", () => refresh());
$("#jump-to-source").addEventListener("click", () => {
  $(".evidence").focus({ preventScroll: true });
  $(".evidence").scrollIntoView({ block: "nearest" });
});
for (const selector of ["#team-filter", "#state-filter"]) {
  $(selector).addEventListener("change", () => refresh());
}
for (const button of $("#filters").children) {
  button.addEventListener("click", () => {
    filter = button.dataset.filter;
    refresh();
  });
}
$("#clear").addEventListener("click", () => {
  $("#team-filter").value = $("#search").value = "";
  $("#state-filter").value = filter = "all";
  refresh();
  $("#search").focus();
});
$("#back").addEventListener("click", () => {
  document.body.classList.remove("view-case");
  $('#queue [aria-current="true"]').focus();
});
$("#previous").addEventListener("click", () => show(visible[visible.indexOf(selected) - 1]));
$("#next").addEventListener("click", () => show(visible[visible.indexOf(selected) + 1]));
$("#owner").addEventListener("change", event => update({ reviewer: event.target.value }));
$("#review").addEventListener("click", () => {
  const reviewed = !state(selected).reviewed;
  update({ reviewed });
  notify(reviewed ? "Marked reviewed" : "Case reopened");
});
$("#copy-draft").addEventListener("click", async () => {
  const message = byId.get(selected.latest_id);
  if (!message.draft || selected.decision !== "draft") return;
  try {
    await navigator.clipboard.writeText(message.draft);
    notify("Draft copied");
  } catch {
    if (selected?.latest_id !== message.id) return;
    window.getSelection().selectAllChildren($("#draft-text"));
    notify("Draft selected. Use your device’s Copy command.");
  }
});
document.addEventListener("keydown", e => {
  if (e.key === "/" && !e.ctrlKey && !e.altKey && !e.metaKey && e.target !== $("#search") && !$("#tools-dialog").open) {
    e.preventDefault();
    document.body.classList.remove("view-case");
    $("#search").focus();
  }
});

$("#inbox-size").textContent = data.messages.length + " messages";
refresh();
