
// The page. All text goes in with textContent or as text nodes, never as HTML.

const EXPECTED = {
  answer: "The assistant should answer.",
  abstain: "The assistant should abstain: the official sheets do not cover this.",
  correct: "The assistant should correct a false assumption in the question.",
};
const CHOICES = {
  answers: ["Correct", "Partly correct", "Wrong", "Abstained"],
  quotes: ["Supports the statement", "Supports it partly", "Does not support it"],
};
const HELP = "Correct: answers the question, nothing false. " +
  "Partly correct: right but incomplete. " +
  "Wrong: at least one false statement, or the wrong answer. " +
  "Abstained: the text in fact declines to answer.";

function startPage() {
  const data = JSON.parse(document.getElementById("data").textContent);
  const ids = knownIds(data);
  const storageKey = "review-marks:" + data.review_id;
  const app = document.getElementById("app");
  let state = emptyState();
  let position = 0; // of the screen; pages().length is the end screen
  let message = "";
  let saving = true; // false once the browser refused to save
  let keepStored = false; // the saved copy is unreadable and must not be written over
  let unsaved = false;
  let listOpen = false;
  let refresh = () => {};

  function pages() {
    if (state.step === 1) {
      return data.questions;
    }
    return data.questions.flatMap((question) => question.quotes.map(
      (item, index) => ({ id: item.id, number: index + 1, question, item })));
  }

  function kindNow() {
    return state.step === 1 ? "answers" : "quotes";
  }

  function idsOf(page) {
    return state.step === 1 ? page.answers.map((card) => card.id) : [page.id];
  }

  function isDone(page) {
    return allMarked(state[kindNow()], idsOf(page));
  }

  function firstToDo() {
    const found = pages().findIndex((page) => !isDone(page));
    if (found >= 0) {
      return found;
    }
    return state.step === 1 ? 0 : pages().length;
  }

  function el(tag, properties, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(properties)) {
      if (name === "text") {
        node.textContent = value;
      } else if (name.startsWith("on")) {
        node.addEventListener(name.slice(2), value);
      } else if (name.includes("-") || name === "role" || name === "lang") {
        node.setAttribute(name, value);
      } else {
        node[name] = value;
      }
    }
    node.append(...children.filter((child) => child !== null));
    return node;
  }

  function button(text, action, properties = {}) {
    return el("button", { type: "button", text, onclick: action, ...properties });
  }

  function current() {
    return marksFile(state, data.review_id, new Date().toISOString());
  }

  function save() {
    if (!keepStored) {
      try {
        localStorage.setItem(storageKey, JSON.stringify(current()));
        saving = true;
      } catch {
        saving = false;
      }
    }
    unsaved = keepStored || !saving;
    showWarning();
  }

  function restore() {
    try {
      const text = localStorage.getItem(storageKey);
      if (text !== null) {
        const read = readMarks(text, ids);
        if (read.state) {
          state = read.state;
        } else {
          message = "The marks saved in this browser could not be read. " +
            "Load your last downloaded file.";
          keepStored = true;
          localStorage.setItem(storageKey + ":unreadable", text);
          keepStored = false;
        }
      }
      localStorage.setItem(storageKey + ":test", "1");
      localStorage.removeItem(storageKey + ":test");
    } catch {
      saving = false;
    }
  }

  // Before any change: another tab may have saved since, whether or not it was announced.
  function sync() {
    if (!saving || keepStored) {
      return;
    }
    try {
      const text = localStorage.getItem(storageKey);
      const read = text === null ? {} : readMarks(text, ids);
      if (read.state) {
        state = read.state;
      }
    } catch {
      saving = false;
      showWarning();
    }
  }

  const warning = el("p", { className: "warning", role: "alert" });

  function showWarning() {
    warning.hidden = saving && !keepStored;
    warning.textContent = "Your marks are not being saved in this browser. " +
      "Use \"Download my marks\" before closing the page.";
  }

  function download() {
    sync();
    const blob = new Blob([JSON.stringify(current(), null, 1)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = el("a", { href: url, download: "marks.json" });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    unsaved = false;
  }

  function load(text) {
    sync();
    const read = readMarks(text, ids);
    const error = read.error || replaceError(state, read.state);
    if (error) {
      message = "Not loaded. " + error;
    } else if (hasMarks(state) &&
               !confirm("Replace the marks on this page with those of the file?")) {
      message = "Not loaded. Your marks are unchanged.";
    } else {
      state = read.state;
      save();
      position = firstToDo();
      message = "Marks loaded.";
    }
    render();
  }

  function mark(kind, id, changes) {
    sync();
    if (setEntry(state, ids, kind, id, changes)) {
      save();
      refresh();
    } else {
      render(); // locked in another tab: show where things stand
    }
  }

  function go(next) {
    position = Math.max(0, Math.min(next, pages().length - 1));
    message = "";
    render();
  }

  function lockAnswers() {
    const question = "Lock your answer marks and continue to the quotes?\n\n" +
      "You will not be able to change them afterwards.";
    if (!confirm(question)) {
      return;
    }
    sync();
    if (lock(state, ids)) {
      save();
    }
    position = firstToDo();
    message = "";
    render();
  }

  function markForm(kind, id) {
    const entry = state[kind][id] || { mark: null, note: "" };
    const radios = MARKS[kind].map((value, index) => el("input", {
      type: "radio",
      name: id,
      value,
      checked: entry.mark === value,
      onchange: () => mark(kind, id, { mark: value }),
    }));
    const choices = radios.map((radio, index) =>
      el("label", { className: "choice" }, radio, `${index + 1}. ${CHOICES[kind][index]}`));
    const note = el("textarea", { rows: 2, value: entry.note });
    note.addEventListener("input", () => mark(kind, id, { note: note.value }));
    const legend = `Your mark (keys 1 to ${radios.length})`;
    const form = el("div", {},
      el("fieldset", {}, el("legend", { text: legend }), ...choices),
      el("label", { className: "note" }, "Note (optional)", note));
    const choose = (number) => {
      if (number > radios.length) {
        return false;
      }
      radios[number - 1].checked = true;
      mark(kind, id, { mark: MARKS[kind][number - 1] });
      return true;
    };
    return { form, choose };
  }

  function questionView(question) {
    const official = question.official.map((passage) => el("li", {},
      el("q", { lang: "fr", text: passage.quote }),
      el("span", { className: "muted", text:
        ` (sheet ${[passage.sheet, ...passage.conditions].join(", ")})` })));
    return [
      el("h2", { lang: "fr", text: question.question }),
      el("p", { className: "expected", text: EXPECTED[question.expected] }),
      question.facts.length ? el("h3", { text: "Expected facts" }) : null,
      question.facts.length ? el("ul", { lang: "fr" },
        ...question.facts.map((fact) => el("li", { text: fact }))) : null,
      official.length ? el("h3", { text: "Official quotes" }) : null,
      official.length ? el("ul", {}, ...official) : null,
      question.expected === "answer" ? el("p", { text: question.depends_on_case
        ? "The answer depends on the case of the person asking."
        : "The answer does not depend on the case of the person asking." }) : null,
    ];
  }

  function answersView(question) {
    const cards = question.answers.map((card, index) => {
      const { form, choose } = markForm("answers", card.id);
      const section = el("section", { className: "card", tabIndex: 0 },
        el("h3", { text: `Answer ${index + 1}` }),
        ...card.statements.map((text) => el("p", { className: "text", lang: "fr", text })),
        form);
      section.choose = choose;
      return section;
    });
    const silent = question.no_answer === 1
      ? "1 system gave no answer." : `${question.no_answer} systems gave no answer.`;
    return [
      ...questionView(question),
      el("p", { className: "muted help", text: HELP }),
      ...cards,
      question.no_answer ? el("p", { className: "muted", text: silent }) : null,
    ];
  }

  function marked(parts) {
    return el("p", { className: "passage", lang: "fr" },
      ...parts.map((part, index) => (index === 1 ? el("mark", { text: part }) : part)));
  }

  function passageView(passage) {
    if (passage === null) {
      return [el("p", { text: "The statement names no passage that was given." })];
    }
    const conditions = passage.conditions.join(" > ");
    return [
      el("h3", { lang: "fr", text: passage.title }),
      passage.headings.length
        ? el("p", { className: "muted", lang: "fr", text: passage.headings.join(" > ") }) : null,
      conditions ? el("p", {}, "Applies to: ", el("span", { lang: "fr", text: conditions })) : null,
      passage.notice ? el("h3", { text: "Sheet notice" }) : null,
      passage.notice ? marked(passage.notice) : null,
      el("h3", { text: "Passage" }),
      marked(passage.text),
    ];
  }

  function quoteView({ question, item }) {
    const { form, choose } = markForm("quotes", item.id);
    const section = el("section", { className: "card", tabIndex: 0 },
      el("h3", { text: "Does the quote support the statement?" }), form);
    section.choose = choose;
    return [
      el("h2", { lang: "fr", text: question.question }),
      el("h3", { text: "Statement" }),
      el("p", { className: "text", lang: "fr", text: item.statement }),
      el("h3", { text: "Quote" }),
      el("p", { className: "text" }, el("q", { lang: "fr", text: item.quote })),
      item.found ? null : el("p", { className: "message", text: "This quote is not in the passage" }),
      ...passageView(item.passage),
      section,
    ];
  }

  function endView() {
    return [
      el("h2", { text: "Everything is marked" }),
      el("p", { text: "Download your marks file and keep it: it is the result of the review." }),
      button("Download my marks", download, { className: "main" }),
      state.step === 2 && pages().length
        ? button("Back to the quotes", () => go(0)) : null,
    ];
  }

  function toolbar(updaters) {
    const progress = el("p", { role: "status" });
    const entries = pages().map((page, index) => {
      const entry = button("", () => go(index));
      if (index === position) {
        entry.setAttribute("aria-current", "true");
      }
      updaters.push(() => {
        const name = state.step === 1 ? page.id : `${page.question.id} quote ${page.number}`;
        entry.textContent = `${name} ${isDone(page) ? "done" : "to do"}`;
      });
      return el("li", {}, entry);
    });
    updaters.push(() => {
      const wanted = ids[kindNow()];
      progress.textContent = `Step ${state.step} of 2: ` +
        `${countMarked(state[kindNow()], wanted)} of ${wanted.length} ${kindNow()} marked`;
    });
    const file = el("input", { type: "file", accept: ".json,application/json", hidden: true });
    file.addEventListener("change", () => {
      const [chosen] = file.files;
      if (chosen) {
        chosen.text().then(load, () => load(""));
      }
    });
    const list = el("details", { open: listOpen },
      el("summary", { text: state.step === 1 ? "All questions" : "All quotes" }), el("ol", { className: "jump" }, ...entries));
    list.addEventListener("toggle", () => {
      listOpen = list.open;
    });
    return el("header", {},
      el("h1", { text: "Answer review" }),
      progress,
      state.step === 2 ? el("p", { text: "Your answer marks are locked." }) : null,
      el("p", { className: "bar" },
        button("Download my marks", download),
        button("Load marks", () => file.click()),
        file),
      warning,
      message ? el("p", { className: "message", role: "alert", text: message }) : null,
      entries.length ? list : null);
  }

  function navigation(updaters) {
    const last = pages().length - 1;
    const bar = el("nav", { className: "bar" },
      button("Previous", () => go(position - 1), { disabled: position === 0 }),
      button("Next", () => go(position + 1), { disabled: position === last }));
    if (state.step === 1) {
      const locking = button("Lock answers and continue", lockAnswers, { className: "main" });
      updaters.push(() => {
        locking.disabled = !allMarked(state.answers, ids.answers);
      });
      bar.append(locking);
    } else {
      const finishing = button("Finish", () => {
        position = pages().length;
        render();
      }, { className: "main" });
      updaters.push(() => {
        finishing.disabled = !allMarked(state.quotes, ids.quotes);
      });
      bar.append(finishing);
    }
    return bar;
  }

  function render() {
    const updaters = [];
    if (position >= pages().length && !allMarked(state[kindNow()], ids[kindNow()])) {
      position = firstToDo();
    }
    const page = pages()[position];
    let view = endView();
    if (page) {
      view = state.step === 1 ? answersView(page) : quoteView(page);
    }
    app.replaceChildren(
      toolbar(updaters), ...view.filter((node) => node !== null),
      ...(page ? [navigation(updaters)] : []));
    refresh = () => updaters.forEach((update) => update());
    refresh();
    showWarning();
    const card = app.querySelector(".card");
    window.scrollTo(0, 0);
    if (card) {
      card.focus({ preventScroll: true });
    }
  }

  document.addEventListener("keydown", (event) => {
    const target = event.target;
    const typing = target.tagName === "TEXTAREA" ||
      (target.tagName === "INPUT" && target.type !== "radio");
    if (typing || event.ctrlKey || event.metaKey || event.altKey) {
      return;
    }
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      // Also on a radio button, where arrows would otherwise change the mark.
      event.preventDefault();
      if (position < pages().length) {
        go(position + (event.key === "ArrowLeft" ? -1 : 1));
      }
      return;
    }
    // The key code too: the digit row of a French keyboard types no digit without Shift.
    const digit = /^Digit([1-9])$/.exec(event.code) || /^([1-9])$/.exec(event.key);
    const card = target.closest(".card");
    if (digit && card && !event.repeat && card.choose(Number(digit[1]))) {
      event.preventDefault();
    }
  });

  // Another tab on the same review saved: take its marks rather than write over them.
  window.addEventListener("storage", (event) => {
    if (event.key === storageKey && event.newValue !== null) {
      const read = readMarks(event.newValue, ids);
      if (read.state) {
        state = read.state;
        position = Math.min(position, pages().length);
        render();
      }
    }
  });

  window.addEventListener("beforeunload", (event) => {
    if (unsaved) {
      event.preventDefault();
      event.returnValue = "";
    }
  });

  restore();
  position = firstToDo();
  render();
}

if (typeof document === "object") {
  startPage();
}
