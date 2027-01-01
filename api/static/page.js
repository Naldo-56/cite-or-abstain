"use strict";

// Some sheets for businesses are published on the site for individuals.
const SITES = ["entreprendre.service-public.gouv.fr", "www.service-public.gouv.fr"];

// The address if it may become a link: https on an official site, nothing else.
function officialLink(address) {
  try {
    const url = new URL(address);
    const official = url.protocol === "https:" && SITES.includes(url.hostname);
    return official && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

function plain(text) {
  return String(text).replaceAll("**", "");
}

function frenchDate(date) {
  return String(date).split("-").reverse().join("/");
}

function element(tag, text, kind) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (kind) node.className = kind;
  return node;
}

function sheetLine(sheet) {
  const line = element("p", undefined, "details");
  const address = officialLink(sheet.sheet_url);
  const title = element(address ? "a" : "span", plain(sheet.sheet_title));
  if (address) {
    title.href = address;
    title.rel = "noopener noreferrer";
    title.target = "_blank";
  }
  line.append(title, element("span", `, mise à jour le ${frenchDate(sheet.sheet_date)}`));
  return line;
}

function statementBlock(statement) {
  const block = element("article");
  block.append(
    element("p", plain(statement.text)),
    element("blockquote", plain(statement.quote)),
    sheetLine(statement),
  );
  if (statement.section_path.length) {
    const path = plain(statement.section_path.join(" > "));
    block.append(element("p", `Section : ${path}`, "details"));
  }
  if (statement.conditions.length) {
    const cases = plain(statement.conditions.join(" > "));
    block.append(element("p", `Cas : ${cases}`, "details"));
  }
  if (statement.notice) {
    block.append(element("p", `Avertissement : ${plain(statement.notice)}`, "notice"));
  }
  return block;
}

function show(result, reply) {
  result.replaceChildren();
  if (reply.kind === "answer") {
    result.append(element("h2", "Réponse"), ...reply.statements.map(statementBlock));
  } else {
    const title = reply.kind === "abstention" ? "Pas de réponse" : "Erreur";
    result.append(element("h2", title), element("p", reply.message));
  }
  if (reply.closest_sheets.length) {
    const list = element("ul");
    for (const sheet of reply.closest_sheets) {
      const item = element("li");
      item.append(sheetLine(sheet));
      list.append(item);
    }
    result.append(element("h2", "Fiches les plus proches"), list);
  }
  document.getElementById("disclaimer").textContent = reply.disclaimer;
  document.getElementById("credit").textContent = reply.source.credit;
}

function start() {
  const form = document.getElementById("form");
  const question = document.getElementById("question");
  const send = document.getElementById("send");
  const status = document.getElementById("status");
  const result = document.getElementById("result");

  // Enter sends; Shift+Enter makes a new line.
  question.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (send.disabled) return;
    send.disabled = true;
    result.replaceChildren();
    status.textContent =
      "Recherche en cours… Sans carte graphique, cela peut prendre plusieurs minutes.";
    try {
      const response = await fetch("/api/questions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: question.value }),
      });
      show(result, await response.json());
    } catch {
      result.replaceChildren(
        element("h2", "Erreur"),
        element("p", "Erreur technique : le service ne répond pas."),
      );
    } finally {
      status.textContent = "";
      send.disabled = false;
    }
  });
}

if (typeof document !== "undefined") start();
if (typeof module !== "undefined") module.exports = { officialLink, plain, frenchDate };
