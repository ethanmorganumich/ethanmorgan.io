"use strict";

const main = document.querySelector("main");
const configuredBase = document.querySelector('meta[name="research-api"]').content;
const useRouteManifest = configuredBase === "./api/" && ["ethanmorgan.io", "www.ethanmorgan.io"].includes(location.hostname);
const routeManifest = "https://raw.githubusercontent.com/ethanmorganumich/research-practice-route/refs/heads/main/route.json";
const currentRoute = "https://api.github.com/repos/ethanmorganumich/research-practice-route/contents/route.json?ref=main";
let basePromise;
let lessons = [];
let state = null;
let savedAttempt = null;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function link(label, url) {
  const a = el("a", label);
  a.href = url;
  return a;
}

function errorMessage(message) {
  const p = el("p", message, "error");
  p.setAttribute("role", "alert");
  return p;
}

function dateLabel(value) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? String(value || "") : d.toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"});
}

async function discoverBase(recovering) {
  const options = {cache: "no-store", credentials: "omit"};
  let response;
  if (!recovering) response = await fetch(routeManifest, options).catch(() => null);
  if (!response?.ok) {
    // Raw GitHub content can retain an old route briefly after a tunnel rotates.
    response = await fetch(currentRoute, {...options, headers: {Accept: "application/vnd.github.raw+json"}});
  }
  if (!response.ok) throw new Error("The practice server route is unavailable. Try again.");
  const manifest = await response.json();
  if (typeof manifest.apiBase !== "string" || !/^https:\/\/[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com\/api\/$/.test(manifest.apiBase)) {
    throw new Error("The practice server route is invalid.");
  }
  return new URL(manifest.apiBase);
}

function getBase(recovering = false) {
  if (!useRouteManifest) return Promise.resolve(new URL(configuredBase, location.href));
  if (!basePromise) {
    basePromise = discoverBase(recovering).catch(error => {
      basePromise = null;
      throw error;
    });
  }
  return basePromise;
}

async function api(path, payload) {
  const options = {cache: "no-store", credentials: "omit"};
  if (payload !== undefined) {
    options.method = "POST";
    options.headers = {"Content-Type": "application/json"};
    options.body = JSON.stringify(payload);
  }
  let base = await getBase();
  let response;
  try {
    response = await fetch(new URL(path, base), options);
    if (useRouteManifest && response.status >= 500) throw new Error("The practice server is reconnecting.");
  } catch (error) {
    if (!useRouteManifest) throw error;
    basePromise = null;
    base = await getBase(true);
    response = await fetch(new URL(path, base), options);
  }
  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error("The practice server could not be reached. Try again.");
  }
  if (!response.ok) throw new Error(result.error || "The request failed. Try again.");
  return result;
}

function route() {
  const parts = location.hash.slice(1).split("/");
  return {page: parts[0] || "today", id: parts[1] || ""};
}

function title(text, context) {
  document.title = text + " · Research practice";
  if (context) main.append(el("p", context, "meta"));
  main.append(el("h1", text));
}

function byId(id) {
  return lessons.find(lesson => lesson.id === id);
}

function lessonLink(lesson, label) {
  return link(label || lesson.title, "#lesson/" + lesson.id);
}

function today() {
  title("Today", "CS312 · Deep Learning Alchemy");
  for (const item of state.schedule) {
    const lesson = byId(item.lesson_id);
    if (!lesson) continue;
    const entry = el("section", null, "row");
    entry.append(el("p", item.kind === "new" ? "New practice" : "Review", "meta"),
      lessonLink(lesson), el("p", item.reason), el("p", lesson.objective, "meta"));
    main.append(entry);
  }
  if (!state.schedule.length) {
    const review = state.next_review_at ? " Your next review is " + dateLabel(state.next_review_at) + "." : "";
    main.append(el("p", "You’re caught up." + review));
  }
  main.append(link("Browse the curriculum", "#curriculum"));
}

function curriculum() {
  title("Curriculum", "CS312 · Deep Learning Alchemy");
  main.append(el("h2", "Unit 1 · Hyperparameters and scaling"));
  const topics = new Set(lessons.map(lesson => lesson.topic));
  for (const topic of topics) {
    main.append(el("h3", topic));
    for (const lesson of lessons.filter(item => item.topic === topic)) {
      const row = el("div", null, "row");
      row.append(lessonLink(lesson), el("p", lesson.objective, "meta"));
      main.append(row);
    }
  }
  const sources = el("p");
  sources.append(link("Stanford course materials", "https://deep-learning-alchemy.github.io/"));
  main.append(sources);
}

function lessonContent(lesson, allRunsVisible = false) {
  const section = el("section");
  section.append(el("p", lesson.objective), el("h2", "The idea"), el("p", lesson.explanation),
    el("h2", "Worked example"), el("p", lesson.example));
  if (lesson.visual) {
    const {caption, headers, rows, barScale} = lesson.visual;
    const figure = el("figure");
    figure.append(el("figcaption", caption));
    const table = el("table");
    const heading = table.createTHead().insertRow();
    for (const name of headers) {
      const th = el("th", name);
      th.scope = "col";
      heading.append(th);
    }
    const body = table.createTBody();
    for (const values of rows) {
      const row = body.insertRow();
      for (const value of values) row.insertCell().textContent = value;
      if (barScale) {
        const meter = el("meter", null, "run-bar");
        meter.min = 0;
        meter.max = barScale.max;
        meter.value = Number(values[barScale.column]);
        meter.setAttribute("aria-hidden", "true");
        row.cells[barScale.column].append(meter);
      }
    }
    figure.append(table);
    if (barScale) figure.append(el("small", "Bar scale · 0 to " + barScale.max));
    if (!allRunsVisible && rows.length > 1) {
      let nextRun = 1;
      const reveal = el("button");
      for (const row of Array.from(body.rows).slice(nextRun)) row.hidden = true;
      const nameNext = () => {
        reveal.textContent = "Reveal run · " + headers[0] + " " + rows[nextRun][0];
      };
      nameNext();
      reveal.onclick = () => {
        body.rows[nextRun].hidden = false;
        nextRun += 1;
        if (nextRun === rows.length) reveal.remove();
        else nameNext();
      };
      figure.append(reveal);
    }
    section.append(figure);
  }
  if (lesson.sources?.length) {
    const sources = el("details");
    sources.append(el("summary", "Read or watch"));
    for (const source of lesson.sources) {
      if (!/^https?:\/\//i.test(source.url)) continue;
      const p = el("p");
      p.append(link(source.title, source.url));
      sources.append(p);
    }
    section.append(sources);
  }
  return section;
}

function textField(parent, name, labelText, maxLength, rows) {
  const label = el("label", labelText);
  label.htmlFor = name;
  const area = el("textarea");
  area.name = name;
  area.id = name;
  area.maxLength = maxLength;
  area.rows = rows;
  parent.append(label, area);
  return area;
}

// Reuse the request ID on a retry whose response was lost.
function submitAction(form, label, prepare, send) {
  const button = el("button", label, "primary");
  button.type = "submit";
  const status = el("div");
  status.setAttribute("aria-live", "polite");
  form.append(button, status);
  let lastBody;
  let requestId;
  form.onsubmit = async event => {
    event.preventDefault();
    if (button.disabled) return;
    const payload = prepare();
    if (!payload) return;
    const body = JSON.stringify(payload);
    if (body !== lastBody) {
      requestId = crypto.randomUUID();
      lastBody = body;
    }
    button.disabled = true;
    status.textContent = "Saving…";
    try {
      await send({...payload, request_id: requestId});
      status.textContent = "";
    } catch (error) {
      status.replaceChildren(errorMessage(error.message));
    } finally {
      button.disabled = false;
    }
  };
}

function lessonView(id) {
  const lesson = byId(id);
  if (!lesson) return missing();
  title(lesson.title, "CS312 · Unit 1 / " + lesson.topic);
  main.append(lessonContent(lesson), el("h2", "Check your understanding"), el("p", lesson.criterion, "meta"));
  const form = el("form");
  const options = el("fieldset");
  options.append(el("legend", lesson.prompt));
  for (const value of lesson.answerChoices) {
    const label = el("label", null, "choice");
    const radio = el("input");
    radio.type = "radio";
    radio.name = "answer";
    radio.required = true;
    radio.value = value;
    label.append(radio, document.createTextNode(value));
    options.append(label);
  }
  form.append(options);
  const reasoning = textField(form, "reasoning", "Your reasoning (optional)", 4000, 2);
  const extra = el("details");
  extra.append(el("summary", "Add lesson feedback"));
  const feedback = textField(extra, "feedback", "What helped or could be clearer?", 2000, 2);
  form.append(extra);
  submitAction(form, "Check and save attempt", () => ({
    lesson_id: lesson.id, version: lesson.version, answer: form.elements.answer.value,
    reasoning: reasoning.value.trim(), feedback: feedback.value.trim(), hints: 0
  }), async payload => {
    const {attempt} = await api("attempts", payload);
    savedAttempt = attempt;
    state.history = [attempt, ...state.history.filter(entry => entry.id !== attempt.id)];
    if (form.isConnected) location.hash = "result/" + attempt.id;
    await refreshState(false);
    if (route().page === "result") render();
  });
  main.append(form);
}

function attemptView(attempt, afterSubmission) {
  const lesson = attempt.lesson;
  title(lesson.title, dateLabel(attempt.created_at) + " · Attempt");
  const p = el("p", attempt.correct ? "Correct" : "Needs review");
  const result = el("blockquote");
  result.append(p, el("p", attempt.result));
  main.append(result, el("h2", "Question"), el("p", lesson.prompt), el("h3", "Your answer"), el("p", attempt.answer));
  if (attempt.due_at) main.append(el("p", "Review scheduled for " + dateLabel(attempt.due_at), "meta"));
  if (attempt.reasoning) main.append(el("h3", "Your reasoning"), el("p", attempt.reasoning, "verbatim"));
  if (attempt.feedback) main.append(el("h3", "Your lesson feedback"), el("p", attempt.feedback, "verbatim"));
  const snapshot = el("details");
  snapshot.append(el("summary", "Reopen the lesson as studied"), lessonContent(lesson, true));
  main.append(snapshot);
  const actions = el("div", null, "actions");
  const next = state.schedule.find(item => item.lesson_id !== lesson.id && byId(item.lesson_id));
  if (afterSubmission && next) actions.append(lessonLink(byId(next.lesson_id), "Continue to " + byId(next.lesson_id).title));
  actions.append(link("Today", "#today"), link("All attempts", "#history"));
  main.append(actions);
}

function previewPage(section, apiPath, paginateItems, hasMoreField) {
  if (!state[hasMoreField]) return;
  const more = el("button", "Load earlier entries");
  const status = el("div");
  section.append(more, status);
  more.onclick = async () => {
    more.disabled = true;
    status.replaceChildren();
    try {
      const entries = state[paginateItems];
      const result = await api(apiPath + "?before_id=" + encodeURIComponent(entries[entries.length - 1].id));
      if (!more.isConnected) return;
      state[paginateItems].push(...result[paginateItems]);
      state[hasMoreField] = result.has_more;
      render();
    } catch (error) {
      status.append(errorMessage(error.message));
      more.disabled = false;
    }
  };
}

function history() {
  title("Past practice");
  if (!state.history.length) main.append(el("p", "Your first completed exercise will appear here."));
  for (const a of state.history) {
    const row = el("div", null, "row");
    row.append(link(a.lesson.title, "#result/" + a.id),
      el("p", dateLabel(a.created_at) + " · " + (a.correct ? "Correct" : "Needs review"), "meta"));
    main.append(row);
  }
  previewPage(main, "attempts", "history", "history_has_more");
}

function inbox() {
  title("Inbox");
  const form = el("form");
  const field = textField(form, "note", "Link or short note", 2000, 3);
  field.required = true;
  field.oninput = () => field.setCustomValidity("");
  submitAction(form, "Save entry", () => {
    const text = field.value.trim();
    if (text) return {text};
    field.setCustomValidity("Enter a link or a short note.");
    field.reportValidity();
  }, async payload => {
    const {entry} = await api("inbox", payload);
    state.inbox = [entry, ...state.inbox.filter(item => item.id !== entry.id)];
    if (form.isConnected) render();
  });
  main.append(form);
  if (!state.inbox.length) return;
  main.append(el("h2", "Saved entries"));
  for (const entry of state.inbox) {
    const row = el("div", null, "row");
    const p = el("p", null, "verbatim");
    if (/^https?:\/\/[^\s]+$/i.test(entry.text)) p.append(link(entry.text, entry.text));
    else p.textContent = entry.text;
    row.append(p, el("time", dateLabel(entry.created_at)));
    main.append(row);
  }
  previewPage(main, "inbox", "inbox", "inbox_has_more");
}

function missing() {
  title("Entry unavailable");
  main.append(link("Return to Today", "#today"));
}

function render() {
  if (!state) return;
  const {page, id} = route();
  const nav = ({lesson: "today", result: "history"})[page] || page;
  document.querySelectorAll("nav a").forEach(a => {
    if (a.hash === "#" + nav) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  main.replaceChildren();
  if (page === "today") today();
  else if (page === "curriculum") curriculum();
  else if (page === "history") history();
  else if (page === "inbox") inbox();
  else if (page === "lesson") lessonView(id);
  else if (page === "result") {
    const attempt = [savedAttempt, ...state.history].find(a => a && String(a.id) === id);
    if (attempt) attemptView(attempt, savedAttempt?.id === attempt.id);
    else if (/^[1-9][0-9]*$/.test(id)) {
      main.append(el("p", "Loading attempt…"));
      api("attempts/" + id).then(({attempt: record}) => {
        if (route().page !== "result" || route().id !== id) return;
        main.replaceChildren();
        attemptView(record, false);
      }).catch(error => {
        if (route().page === "result" && route().id === id) main.replaceChildren(errorMessage(error.message), link("All attempts", "#history"));
      });
    } else missing();
  } else missing();
}

let loadGeneration = 0;
async function refreshState(updateView) {
  const generation = ++loadGeneration;
  const latest = await api("state");
  if (generation !== loadGeneration) return;
  state = latest;
  if (updateView) render();
}

async function start() {
  try {
    const [catalog, latest] = await Promise.all([api("lessons"), api("state")]);
    lessons = catalog.lessons;
    state = latest;
    render();
  } catch (error) {
    main.replaceChildren(el("h1", "Research practice"), errorMessage(error.message));
    const retry = el("button", "Try again");
    retry.onclick = start;
    main.append(retry);
  }
}

document.querySelector(".skip").addEventListener("click", event => {
  event.preventDefault();
  main.focus();
});
window.addEventListener("hashchange", () => {
  render();
  window.scrollTo(0, 0);
  main.focus({preventScroll: true});
});
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && ["today", "history"].includes(route().page)) refreshState(true).catch(() => {});
});
start();
