"use strict";
// Everything from the server is inserted as text, never as HTML (the model's reply is untrusted).
// Links are set only for https addresses. No cookies, no storage, nothing about the question is kept.
(function () {
  var form = document.getElementById("ask-form");
  var questionBox = document.getElementById("question");
  var button = document.getElementById("ask-button");
  var progress = document.getElementById("progress");
  var errorBox = document.getElementById("error");
  var resultBox = document.getElementById("result");
  var outcomeBadge = document.getElementById("outcome");
  var answerBox = document.getElementById("answer");
  var citationList = document.getElementById("citations");
  var statusRows = document.getElementById("status-rows");
  var statusNote = document.getElementById("status-note");
  var keyBox = document.getElementById("access-key");
  var timer = null;
  var lastReady = null;

  var OUTCOMES = {
    answered: "Answered, with citations",
    refused: "Not answered: the sources do not support an answer",
    uncited: "No verifiable citation: do not rely on this answer"
  };

  function el(tag, text, cls) {
    var node = document.createElement(tag);
    if (text !== undefined && text !== null) { node.textContent = String(text); }
    if (cls) { node.className = cls; }
    return node;
  }

  function regulator(sourceId) {
    if (sourceId.indexOf("OSFI") >= 0) { return "OSFI"; }
    if (sourceId.indexOf("FINTRAC") >= 0) { return "FINTRAC"; }
    return sourceId;
  }

  function day(iso) { return String(iso).slice(0, 10); }

  // The key lives only in the field on this page. It is sent as a header and never kept anywhere else.
  function authHeaders(extra) {
    var headers = extra || {};
    var key = keyBox.value.trim();
    if (key) { headers["Authorization"] = "Bearer " + key; }
    return headers;
  }

  function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
  }

  function clearResult() {
    errorBox.hidden = true;
    resultBox.hidden = true;
    citationList.textContent = "";
    answerBox.textContent = "";
  }

  function renderCitation(c) {
    var item = el("li");
    var title = c.page_title;
    if (typeof c.url === "string" && /^https:\/\//.test(c.url)) {
      var link = el("a", title);
      link.href = c.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      item.appendChild(link);
    } else {
      item.appendChild(el("span", title));
    }
    var parts = [regulator(c.source_id), (c.section_path || []).join(" > "),
      "retrieved " + day(c.retrieved_at)];
    if (c.date_modified) { parts.push("page dated " + c.date_modified); }
    item.appendChild(el("div", parts.join(" | "), "meta"));
    return item;
  }

  function renderAnswer(body) {
    outcomeBadge.textContent = OUTCOMES[body.outcome] || body.outcome;
    outcomeBadge.className = "badge " + body.outcome;
    answerBox.textContent = body.answer;
    (body.citations || []).forEach(function (c) { citationList.appendChild(renderCitation(c)); });
    resultBox.hidden = false;
  }

  function startTimer() {
    var seconds = 0;
    progress.textContent = "Working... 0 s";
    timer = setInterval(function () { seconds += 1; progress.textContent = "Working... " + seconds + " s"; }, 1000);
  }

  function stopTimer() {
    if (timer !== null) { clearInterval(timer); timer = null; }
    progress.textContent = "";
  }

  function errorMessage(status, body) {
    if (status === 401) { return "The access key is missing or wrong."; }
    if (status === 422) { return "The question must be between 1 and 2000 characters."; }
    if (body && typeof body.detail === "string") { return body.detail; }
    return "The request failed (" + status + "). Try again.";
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var question = questionBox.value.trim();
    if (!question) { return; }
    clearResult();
    button.disabled = true;
    startTimer();
    var status = 0;
    fetch("/ask", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ question: question })
    }).then(function (response) {
      status = response.status;
      return response.json().catch(function () { return null; });
    }).then(function (body) {
      if (status === 200 && body) { renderAnswer(body); } else { showError(errorMessage(status, body)); }
    }).catch(function () {
      showError("The service could not be reached.");
    }).then(function () {
      stopTimer();
      button.disabled = false;
      refreshStatus(false);
    });
  });

  questionBox.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { form.requestSubmit(); }
  });

  function row(label, value, cls) {
    var tr = el("tr");
    tr.appendChild(el("th", label));
    tr.appendChild(el("td", value, cls));
    statusRows.appendChild(tr);
  }

  function seconds(value) { return value === null || value === undefined ? "n/a" : value.toFixed(1) + " s"; }

  function renderStatus(s, ready) {
    statusRows.textContent = "";
    if (ready === true) { row("Ready", "yes: database, embedding model and generator reachable", "ok"); }
    else if (ready === false) { row("Ready", "no: a dependency is unavailable", "bad"); }
    else { row("Ready", "not checked yet"); }
    row("Release", s.release);
    row("Generator", s.generator + " (prompt " + s.prompt_version + ", output guard " + s.guard + ")");
    row("Embedding model", s.embedding_model);
    row("Corpus", (s.corpus_fingerprint || "not loaded yet") + " (chunker " + s.chunker_version + ")");
    row("Questions handled", Object.keys(s.requests).map(function (k) { return k + " " + s.requests[k]; })
      .filter(function (t) { return !/ 0$/.test(t); }).join(", ") || "none yet");
    row("Latency (last " + s.latency.count + ")", "p50 " + seconds(s.latency.p50) + ", p95 " + seconds(s.latency.p95));
    row("Up for", Math.round(s.uptime_s) + " s");
  }

  function renderLocked(ready) {
    statusRows.textContent = "";
    if (ready === true) { row("Ready", "yes: database, embedding model and generator reachable", "ok"); }
    else if (ready === false) { row("Ready", "no: a dependency is unavailable", "bad"); }
    else { row("Ready", "not checked yet"); }
    row("Details", "enter the access key above and press Check now");
  }

  // /ready asks the dependencies, so it runs on load and on request, not on a timer.
  function refreshStatus(checkReady) {
    var readyStep = checkReady ? fetch("/ready").then(function (r) { lastReady = r.status === 200; }) : Promise.resolve();
    readyStep.catch(function () { lastReady = false; }).then(function () {
      return fetch("/status", { headers: authHeaders() }).then(function (r) {
        return r.status === 401 ? null : r.json();
      });
    }).then(function (s) {
      if (s === null) { renderLocked(lastReady); } else { renderStatus(s, lastReady); }
      statusNote.textContent = "Updated " + new Date().toLocaleTimeString();
    }).catch(function () {
      statusRows.textContent = "";
      row("Status", "the service could not be reached", "bad");
    });
  }

  document.getElementById("status-refresh").addEventListener("click", function () { refreshStatus(true); });
  refreshStatus(true);
})();
