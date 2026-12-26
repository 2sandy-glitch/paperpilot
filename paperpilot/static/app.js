"use strict";

const $ = (selector) => document.querySelector(selector);
const LIGHTS = {
  done: "Done", approved: "You approved this", asking: "One question",
  needs_tap: "Waits for your tap", undone: "Undone", declined: "You said no",
};
const LABELS = {
  due_date: "Due date", amount: "Amount", sender: "From", recipient: "Name", request: "Asks for",
};
const EVENTS = { ...LIGHTS, answered: "You answered", confirmed: "You said yes" };
const LANGUAGES = { "en-IN": "English", "ta-IN": "Tamil", "hi-IN": "Hindi" };

/* All text is set as text, never as HTML, because it comes from papers and models. */
function make(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.");
  }
  return body;
}

const post = (path, body) => api(path, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body || {}),
});

function say(text, bad = false) {
  $("#status").textContent = text;
  $("#status").classList.toggle("bad", bad);
}

function show(name, value) {
  if (name === "amount") return `₹${Number(value).toLocaleString("en-IN")}`;
  const date = name === "due_date" && new Date(`${value}T00:00:00`);
  if (date && !Number.isNaN(date.getTime())) {
    return date.toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });
  }
  return String(value);
}

function button(text, action, className = "") {
  const node = make("button", { type: "button", textContent: text, className });
  node.addEventListener("click", async () => {
    node.disabled = true;
    say("");
    try {
      await action();
    } catch (error) {
      say(error.message, true);
    } finally {
      node.disabled = false;
    }
  });
  return node;
}

function change(task, verb, body) {
  return async () => {
    await post(`/api/tasks/${task.id}/${verb}`, body && body());
    await refresh();
  };
}

function question(task) {
  const no = button("No, skip it", change(task, "decline"));
  if (!task.field) return make("div", { className: "row" }, button("Yes, do it", change(task, "confirm"), "main"), no);
  const input = make("input", {
    type: task.field === "due_date" ? "date" : "text", maxLength: 200,
    ariaLabel: LABELS[task.field] || task.field,
  });
  const save = button("Save", async () => {
    if (!input.value.trim()) throw new Error("Please fill in the answer first.");
    await change(task, "answer", () => ({ value: input.value }))();
  }, "main");
  return make("div", { className: "row" }, input, save, no);
}

function draft(task) {
  const text = make("p", { className: "draft", textContent: task.output.text });
  const row = make("div", { className: "row" },
    button("Copy", async () => { await navigator.clipboard.writeText(text.textContent); say("Copied."); }));
  for (const [code, name] of Object.entries(LANGUAGES)) {
    row.append(button(`In ${name}`, async () => {
      text.textContent = (await post(`/api/tasks/${task.id}/translate`, { language: code })).text;
    }));
  }
  return [text, row];
}

function details(output) {
  const list = make("dl");
  for (const [name, value] of Object.entries(output)) {
    list.append(make("dt", { textContent: LABELS[name] || name }), make("dd", { textContent: show(name, value) }));
  }
  return list;
}

function card(task) {
  const item = make("li", { className: `task ${task.state}` },
    make("div", { className: "light", textContent: LIGHTS[task.state] }),
    make("h3", { textContent: task.title }));
  if (task.sender) item.append(make("p", { className: "from", textContent: task.sender }));
  if (task.state === "asking" || task.state === "needs_tap") item.append(make("p", { textContent: task.reason }));
  if (task.output) item.append(...(task.output.text ? draft(task) : [details(task.output)]));

  if (task.state === "asking") item.append(question(task));
  if (task.state === "needs_tap") {
    item.append(make("div", { className: "row" },
      button("Approve", change(task, "approve"), "main"), button("No, skip it", change(task, "decline"))));
  }
  if (task.state === "approved") {
    item.append(make("p", { textContent: "PaperPilot does not move money. Pay it in your own app." }));
  }
  const row = item.querySelector(":scope > .row:last-child") || make("div", { className: "row" });
  if (task.state === "done") row.append(button("Undo", change(task, "undo")));
  const history = button("What happened?", async () => {
    const entries = await api(`/api/tasks/${task.id}/log`);
    history.remove();
    item.append(make("ol", { className: "log" }, ...entries.map((entry) => make("li", {
      textContent: `${new Date(entry.at).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })}: ` +
        `${EVENTS[entry.event] || entry.event}. ${entry.reason}`,
    }))));
  }, "quiet");
  row.append(history);
  item.append(row);
  return item;
}

async function refresh() {
  const tasks = await api("/api/tasks");
  const waits = (task) => task.state === "asking" || task.state === "needs_tap";
  for (const [id, list] of [["#waiting", tasks.filter(waits)], ["#finished", tasks.filter((t) => !waits(t))]]) {
    $(id).hidden = list.length === 0;
    $(`${id} ul`).replaceChildren(...list.map(card));
  }
}

$("#file").addEventListener("change", () => {
  $("#name").textContent = $("#file").files[0]?.name || "Choose a photo of a paper";
});
for (const type of ["dragover", "dragleave", "drop"]) {
  $("#drop").addEventListener(type, (event) => {
    event.preventDefault();
    $("#drop").classList.toggle("over", type === "dragover");
    if (type === "drop" && event.dataTransfer.files.length) {
      $("#file").files = event.dataTransfer.files;
      $("#file").dispatchEvent(new Event("change"));
    }
  });
}

$("#add").addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = new FormData();
  body.append("file", $("#file").files[0]);
  body.append("language", $("#language").value);
  $("#go").disabled = true;
  say("Reading the paper twice and planning the steps. This can take a minute.");
  try {
    const { tasks } = await api("/api/papers", { method: "POST", body });
    $("#add").reset();
    $("#file").dispatchEvent(new Event("change"));
    say(tasks.length ? "" : "This paper does not need anything from you.");
  } catch (error) {
    say(error.message, true);
  } finally {
    $("#go").disabled = false;
    await refresh();
  }
});

refresh().catch((error) => say(error.message, true));
