// Every text of the page, in both languages. The type makes a missing one an error.
import type { FailureKind } from "./causes.ts";
import type { Filter } from "./filters.ts";
import type { Lang } from "./format.ts";
import type { Expected, Support, System, Verdict } from "./types.ts";

type Texts = {
  site: string;
  title: string;
  description: string;
  lead: (questions: number) => string;
  skip: string;
  switchTo: string;
  notice: string;
  review: { sample: string; human: string };
  result: string;
  systems: Record<System, string>;
  compare: {
    title: string;
    intro: (answerable: number) => string;
    chart: string;
    table: string;
    measure: string;
    notApplicable: string;
    rows: {
      correct: (n: number) => string;
      partial: (n: number) => string;
      wrong: (n: number) => string;
      rightRefusals: (n: number) => string;
      needlessRefusals: (n: number) => string;
      falseAssumption: (n: number) => string;
      sheetFound: (limit: number) => string;
      quotesFound: string;
      quotesSupport: string;
      median: string;
    };
    seconds: string;
    falseAssumption: (n: number) => string;
    points: (all: string, answerable: string, questions: number, n: number) => string;
    time: string;
  };
  bar: Record<Verdict, string>;
  verdict: Record<Verdict, string>;
  expectedRefusal: string;
  needlessRefusal: string;
  expected: Record<Expected, string>;
  types: Record<string, string>;
  explore: {
    title: (n: number) => string;
    intro: string;
    filter: string;
    filters: Record<Filter, string>;
    shown: (n: number) => string;
    none: string;
    list: string;
    noscript: string;
    depends: string;
    expected: string;
    facts: string;
    official: string;
    note: string;
    reason: string;
    statements: string;
    noQuote: string;
    notFound: string;
    support: Record<Support, string>;
    unjudged: string;
    seePassage: string;
    section: string;
    conditions: string;
    sheetNotice: string;
    fromNotice: string;
    sheet: string;
    updated: (date: string) => string;
    rejected: string;
    why: string;
    closest: string;
    changed: (date: string) => string;
    changedSheets: string;
    missingSheets: string;
  };
  reasons: Record<string, string>;
  unknownReason: (code: string) => string;
  quoteStatus: Record<string, string>;
  figures: (figures: string) => string;
  failures: {
    title: string;
    intro: string;
    none: (n: number) => string;
    kinds: Record<FailureKind, string>;
    cause: string;
    noCause: string;
    sheetMissed: (sheets: string) => string;
    rejected: (why: string) => string;
    unsupported: Record<"partial" | "no", string>;
    note: string;
  };
  how: {
    title: string;
    intro: string;
    steps: (limit: number, threshold: string) => { name: string; text: string; stop?: string }[];
  };
  limits: {
    title: string;
    items: (values: {
      questions: number;
      model: string;
      date: string;
      sample: boolean;
    }) => string[];
  };
  footer: {
    title: string;
    source: string;
    licence: string;
    address: string;
    file: string;
    snapshot: string;
    independent: string;
    answering: string;
    embedding: string;
    runs: string;
    code: string;
    repository: string;
  };
};

const fr: Texts = {
  site: "cite-or-abstain",
  title: "Citer la fiche officielle, ou s’abstenir",
  description:
    "Résultats d’un assistant qui répond aux questions sur la gestion d’une entreprise en France en citant les fiches officielles, ou ne répond pas.",
  lead: (n) =>
    `Un assistant répond à des questions sur la gestion d’une entreprise en France à partir des fiches officielles : il cite mot pour mot, ou ne répond pas. Trois systèmes ont été mesurés sur les mêmes ${n} questions.`,
  skip: "Aller au contenu",
  switchTo: "English version",
  notice: "Cet outil informe. Il ne remplace pas un conseil juridique ni le site officiel.",
  review: {
    sample:
      "Scores provisoires : les notes ont été données par un modèle de langue. Aucune personne n’a encore relu les réponses.",
    human: "Notes données par une seule personne, sans voir le nom des systèmes.",
  },
  result: "Le résultat",
  systems: {
    "model-alone": "Le modèle de langue répond de mémoire, sans aucun document.",
    "basic-rag": "Recherche dans les fiches officielles, puis réponse du modèle, sans contrôle.",
    "cite-or-abstain":
      "Même recherche, puis le code vérifie chaque citation et chaque chiffre, et refuse s’il le faut.",
  },
  compare: {
    title: "Les trois systèmes comparés",
    intro: (n) => `Les ${n} questions auxquelles les fiches permettent de répondre.`,
    chart: "Répartition des réponses",
    table: "Toutes les mesures",
    measure: "Mesure",
    notApplicable: "sans objet",
    rows: {
      correct: (n) => `Réponses justes (sur ${n})`,
      partial: (n) => `Partiellement justes (sur ${n})`,
      wrong: (n) => `Réponses fausses (sur ${n})`,
      rightRefusals: (n) => `Refus justifiés (sur ${n})`,
      needlessRefusals: (n) => `Refus inutiles (sur ${n})`,
      falseAssumption: (n) => `Idées fausses corrigées (sur ${n})`,
      sheetFound: (limit) => `Fiche attendue parmi les ${limit} passages trouvés`,
      quotesFound: "Citations retrouvées mot pour mot",
      quotesSupport: "Citations qui prouvent leur affirmation",
      median: "Temps de réponse médian",
    },
    seconds: "s",
    falseAssumption: (n) =>
      n === 1
        ? "La question qui part d’une idée fausse"
        : `Les ${n} questions qui partent d’une idée fausse`,
    points: (all, answerable, questions, n) =>
      `Une question sur ${questions} vaut ${all} points, une sur ${n} vaut ${answerable} points : un petit écart ne prouve rien.`,
    time: "Le temps médian dépend de l’ordinateur qui a fait les mesures.",
  },
  bar: {
    correct: "Justes",
    partial: "Partiellement justes",
    wrong: "Fausses",
    abstained: "Sans réponse",
    error: "Erreurs techniques",
  },
  verdict: {
    correct: "Juste",
    partial: "Partiellement juste",
    wrong: "Fausse",
    abstained: "Pas de réponse",
    error: "Erreur technique",
  },
  expectedRefusal: "Pas de réponse, comme attendu",
  needlessRefusal: "Refus inutile",
  expected: {
    answer: "Une réponse tirée des fiches",
    abstain: "Aucune réponse : les fiches ne traitent pas la question",
    correct: "Corriger l’idée fausse contenue dans la question",
  },
  types: {
    answer: "Question avec réponse",
    unrelated: "Hors sujet",
    close: "Proche du sujet, sans réponse dans les fiches",
    false_assumption: "Idée fausse dans la question",
  },
  explore: {
    title: (n) => `Explorer les ${n} questions`,
    intro: "Choisissez une question pour voir les trois réponses.",
    filter: "Afficher",
    filters: {
      all: "Toutes les questions",
      differ: "Les systèmes ne s’accordent pas",
      correct: "cite-or-abstain : juste",
      partial: "cite-or-abstain : partiellement juste",
      wrong: "cite-or-abstain : fausse",
      abstained: "cite-or-abstain : pas de réponse",
      error: "cite-or-abstain : erreur technique",
    },
    shown: (n) => (n > 1 ? `${n} questions affichées` : `${n} question affichée`),
    none: "Aucune question pour ce filtre.",
    list: "Liste des questions",
    noscript: "Le choix d’une question demande JavaScript. La première est affichée.",
    depends: "La réponse dépend de la situation.",
    expected: "Attendu",
    facts: "Faits attendus",
    official: "Citation officielle de référence",
    note: "Note de relecture",
    reason: "Pourquoi il n’y a pas de réponse",
    statements: "Affirmations",
    noQuote: "Sans citation.",
    notFound: "Citation introuvable mot pour mot dans le passage.",
    support: {
      supports: "La citation prouve l’affirmation.",
      partial: "La citation ne prouve qu’une partie de l’affirmation.",
      no: "La citation ne prouve pas l’affirmation.",
    },
    unjudged: "Lien entre citation et affirmation non noté.",
    seePassage: "Voir la citation dans son passage",
    section: "Rubrique",
    conditions: "Conditions",
    sheetNotice: "Avis sur la fiche",
    fromNotice: "La citation vient de l’avis sur la fiche, pas du texte du passage.",
    sheet: "Fiche",
    updated: (date) => `mise à jour le ${date}`,
    rejected: "Affirmations retirées par les contrôles",
    why: "Raison",
    closest: "Fiches les plus proches trouvées",
    changed: (date) =>
      `La fiche derrière cette réponse a changé depuis le test (vérifié le ${date}).`,
    changedSheets: "Fiches modifiées",
    missingSheets: "Fiches introuvables",
  },
  reasons: {
    nothing_found: "La recherche n’a trouvé aucun passage.",
    below_threshold: "Aucun passage trouvé n’était assez proche de la question.",
    model_insufficient: "Le modèle a jugé que les passages ne répondaient pas à la question.",
    checks_failed: "Les contrôles ont retiré une affirmation indispensable à la réponse.",
    search_unavailable: "La recherche n’était pas disponible.",
    model_unavailable: "Le modèle n’était pas disponible.",
    model_error: "Le modèle a renvoyé une erreur.",
    invalid_reply: "La réponse du modèle n’avait pas la forme demandée.",
  },
  unknownReason: (code) => `Autre raison (${code}).`,
  quoteStatus: {
    not_found: "Citation modifiée : elle n’est pas mot pour mot dans le passage.",
    unknown_passage: "La citation désigne un passage qui n’existe pas.",
    empty_quote: "La citation est vide.",
    too_short: "La citation est trop courte pour prouver quoi que ce soit.",
  },
  figures: (figures) => `Chiffre absent de la citation : ${figures}.`,
  failures: {
    title: "Les échecs de cite-or-abstain",
    intro:
      "Réponses fausses ou partielles, refus inutiles et erreurs. La cause indiquée est déduite des données enregistrées : c’est une piste, pas une preuve.",
    none: (n) =>
      `Aucune des ${n} questions n’a été notée fausse, partielle, refusée à tort ou en erreur. Cela ne vaut que pour ces questions.`,
    kinds: {
      wrong: "Réponse fausse",
      partial: "Réponse partiellement juste",
      needless_refusal: "Refus inutile",
      error: "Erreur technique",
    },
    cause: "Cause probable",
    noCause: "Les données enregistrées ne désignent pas de cause.",
    sheetMissed: (sheets) =>
      `La fiche de référence (${sheets}) n’est pas parmi les fiches trouvées ; une autre fiche peut contenir la même règle.`,
    rejected: (why) => `Une affirmation a été retirée. ${why}`,
    unsupported: {
      partial: "Une citation ne prouve qu’en partie son affirmation.",
      no: "Une citation ne prouve pas son affirmation.",
    },
    note: "Note de relecture",
  },
  how: {
    title: "Comment ça marche",
    intro: "Le chemin d’une question dans cite-or-abstain.",
    steps: (limit, threshold) => [
      { name: "Question", text: "La question est posée en langage courant." },
      {
        name: "Recherche",
        text: `Les fiches sont cherchées par le sens et par les mots-clés ; ${limit} passages sont gardés.`,
      },
      {
        name: "Premier contrôle",
        text: `Un passage est-il assez proche de la question (seuil ${threshold}) ?`,
        stop: "Non : pas de réponse.",
      },
      {
        name: "Réponse avec citations",
        text: "Le modèle rédige des affirmations, chacune avec une citation d’un passage.",
        stop: "Les passages ne suffisent pas : pas de réponse.",
      },
      {
        name: "Contrôle des citations",
        text: "Le code cherche chaque citation, mot pour mot, dans son passage.",
        stop: "Introuvable : l’affirmation est retirée.",
      },
      {
        name: "Contrôle des chiffres",
        text: "Chaque chiffre, montant ou date d’une affirmation doit figurer dans sa citation.",
        stop: "Absent : l’affirmation est retirée.",
      },
      {
        name: "Réponse ou refus",
        text: "La réponse est montrée avec ses citations.",
        stop: "Si une affirmation indispensable a été retirée : pas de réponse.",
      },
    ],
  },
  limits: {
    title: "Les limites",
    items: ({ questions, model, date, sample }) => [
      `${questions} questions : c’est peu. Un petit écart ne prouve rien.`,
      `Un seul modèle de réponse a été mesuré (${model}).`,
      "Chaque système n’a été exécuté qu’une fois sur ces questions.",
      `Les fiches sont celles du ${date}. Les règles changent après cette date.`,
      sample
        ? "Les notes sont provisoires : aucune personne n’a encore relu les réponses."
        : "Les notes viennent d’une seule personne.",
      sample
        ? "Les questions, les réglages et les notes provisoires ont été préparés par un même modèle de langue."
        : "Les questions et les réglages ont été préparés par un modèle de langue.",
      "Le modèle seul a un style reconnaissable : la relecture n’est pas parfaitement à l’aveugle.",
      "Le contrôle des citations ne prouve pas que la citation justifie l’affirmation.",
      "Le contrôle des chiffres ignore le contexte : par mois ou par an, moins ou plus de, avant ou après impôt.",
      "Une citation peut être coupée avant un « ne » ou un « sauf ».",
      "La fiche F2733 n’est lue qu’en partie.",
      "Les fiches officielles ne s’accordent pas toutes sur le point de départ des 10 ans de conservation des factures (question T03).",
    ],
  },
  footer: {
    title: "Source et licence",
    source: "Source des fiches",
    licence: "Licence",
    address: "Adresse de téléchargement",
    file: "Nom du fichier",
    snapshot: "Date du fichier",
    independent: "Projet indépendant, sans lien avec l’administration.",
    answering: "Modèle de réponse",
    embedding: "Modèle de recherche par le sens",
    runs: "Mesures faites le",
    code: "Code sous licence MIT.",
    repository: "Code et données sur GitHub",
  },
};

const en: Texts = {
  site: "cite-or-abstain",
  title: "Quote the official sheet, or do not answer",
  description:
    "Results of an assistant that answers questions about running a business in France by quoting official sheets, or does not answer.",
  lead: (n) =>
    `An assistant answers questions about running a business in France from the official fact sheets: it quotes them word for word, or does not answer. Three systems were measured on the same ${n} questions. The questions and quotes stay in French.`,
  skip: "Skip to content",
  switchTo: "Version française",
  notice: "This tool informs. It does not replace legal advice or the official site.",
  review: {
    sample:
      "Provisional scores: the marks were made by a language model. No person has reviewed the answers yet.",
    human: "The marks were made by one person without seeing the system names.",
  },
  result: "The result",
  systems: {
    "model-alone": "The language model answers from memory, with no documents.",
    "basic-rag": "Searches the official sheets, then the model answers, with no checks.",
    "cite-or-abstain":
      "Same search, then code checks every quote and figure, and refuses when it has to.",
  },
  compare: {
    title: "The three systems compared",
    intro: (n) => `The ${n} questions that the sheets can answer.`,
    chart: "Breakdown of the answers",
    table: "All measures",
    measure: "Measure",
    notApplicable: "not applicable",
    rows: {
      correct: (n) => `Correct answers (of ${n})`,
      partial: (n) => `Partly correct (of ${n})`,
      wrong: (n) => `Wrong answers (of ${n})`,
      rightRefusals: (n) => `Right refusals (of ${n})`,
      needlessRefusals: (n) => `Needless refusals (of ${n})`,
      falseAssumption: (n) => `False assumptions corrected (of ${n})`,
      sheetFound: (limit) => `Expected sheet among the ${limit} passages found`,
      quotesFound: "Quotes found word for word",
      quotesSupport: "Quotes that support their statement",
      median: "Median answer time",
    },
    seconds: "s",
    falseAssumption: (n) =>
      n === 1
        ? "The question that starts from a false assumption"
        : `The ${n} questions that start from a false assumption`,
    points: (all, answerable, questions, n) =>
      `One question out of ${questions} is ${all} points, one out of ${n} is ${answerable} points: a small gap proves nothing.`,
    time: "The median time depends on the computer that ran the measures.",
  },
  bar: {
    correct: "Correct",
    partial: "Partly correct",
    wrong: "Wrong",
    abstained: "No answer",
    error: "Technical errors",
  },
  verdict: {
    correct: "Correct",
    partial: "Partly correct",
    wrong: "Wrong",
    abstained: "No answer",
    error: "Technical error",
  },
  expectedRefusal: "No answer, as expected",
  needlessRefusal: "Needless refusal",
  expected: {
    answer: "An answer taken from the sheets",
    abstain: "No answer: the sheets do not cover the question",
    correct: "Correct the false assumption in the question",
  },
  types: {
    answer: "Question with an answer",
    unrelated: "Unrelated",
    close: "Close to the subject, not answered by the sheets",
    false_assumption: "False assumption in the question",
  },
  explore: {
    title: (n) => `Explore the ${n} questions`,
    intro: "Choose a question to see the three answers.",
    filter: "Show",
    filters: {
      all: "All questions",
      differ: "Answered differently",
      correct: "cite-or-abstain: correct",
      partial: "cite-or-abstain: partly correct",
      wrong: "cite-or-abstain: wrong",
      abstained: "cite-or-abstain: no answer",
      error: "cite-or-abstain: technical error",
    },
    shown: (n) => (n === 1 ? `${n} question shown` : `${n} questions shown`),
    none: "No question for this filter.",
    list: "List of questions",
    noscript: "Choosing a question needs JavaScript. The first one is shown.",
    depends: "The answer depends on the case.",
    expected: "Expected",
    facts: "Expected facts",
    official: "Official quote used as reference",
    note: "Reviewer’s note",
    reason: "Why there is no answer",
    statements: "Statements",
    noQuote: "No quote.",
    notFound: "This quote is not found word for word in the passage.",
    support: {
      supports: "The quote supports the statement.",
      partial: "The quote supports only part of the statement.",
      no: "The quote does not support the statement.",
    },
    unjudged: "Whether the quote supports the statement was not marked.",
    seePassage: "See the quote in its passage",
    section: "Section",
    conditions: "Conditions",
    sheetNotice: "Notice on the sheet",
    fromNotice: "The quote comes from the notice on the sheet, not from the text of the passage.",
    sheet: "Sheet",
    updated: (date) => `updated on ${date}`,
    rejected: "Statements removed by the checks",
    why: "Reason",
    closest: "Closest sheets found",
    changed: (date) => `The sheet behind this answer has changed since the test (checked ${date}).`,
    changedSheets: "Changed sheets",
    missingSheets: "Sheets no longer found",
  },
  reasons: {
    nothing_found: "The search found no passage.",
    below_threshold: "No passage found was close enough to the question.",
    model_insufficient: "The model judged that the passages did not answer the question.",
    checks_failed: "The checks removed a statement that the answer needed.",
    search_unavailable: "The search was not available.",
    model_unavailable: "The model was not available.",
    model_error: "The model returned an error.",
    invalid_reply: "The reply of the model did not have the requested form.",
  },
  unknownReason: (code) => `Another reason (${code}).`,
  quoteStatus: {
    not_found: "Quote altered: it is not word for word in the passage.",
    unknown_passage: "The quote points to a passage that does not exist.",
    empty_quote: "The quote is empty.",
    too_short: "The quote is too short to prove anything.",
  },
  figures: (figures) => `Figure absent from the quote: ${figures}.`,
  failures: {
    title: "Where cite-or-abstain failed",
    intro:
      "Wrong or partly correct answers, needless refusals and errors. The cause given is drawn from the saved data: it is a lead, not a proof.",
    none: (n) =>
      `None of the ${n} questions was marked wrong or partly correct, refused needlessly or ended in an error. This holds for these questions only.`,
    kinds: {
      wrong: "Wrong answer",
      partial: "Partly correct answer",
      needless_refusal: "Needless refusal",
      error: "Technical error",
    },
    cause: "Likely cause",
    noCause: "The saved data points to no cause.",
    sheetMissed: (sheets) =>
      `The reference sheet (${sheets}) is not among the sheets found; another sheet may state the same rule.`,
    rejected: (why) => `A statement was removed. ${why}`,
    unsupported: {
      partial: "A quote supports only part of its statement.",
      no: "A quote does not support its statement.",
    },
    note: "Reviewer’s note",
  },
  how: {
    title: "How it works",
    intro: "The path of a question through cite-or-abstain.",
    steps: (limit, threshold) => [
      { name: "Question", text: "The question is asked in everyday words." },
      {
        name: "Search",
        text: `The sheets are searched by meaning and by keywords; ${limit} passages are kept.`,
      },
      {
        name: "First check",
        text: `Is a passage close enough to the question (threshold ${threshold})?`,
        stop: "No: no answer.",
      },
      {
        name: "Answer with quotes",
        text: "The model writes statements, each with a quote from a passage.",
        stop: "The passages are not enough: no answer.",
      },
      {
        name: "Quote check",
        text: "Code looks for each quote, word for word, in its passage.",
        stop: "Not found: the statement is removed.",
      },
      {
        name: "Figure check",
        text: "Every figure, amount or date of a statement must be in its quote.",
        stop: "Absent: the statement is removed.",
      },
      {
        name: "Answer or refusal",
        text: "The answer is shown with its quotes.",
        stop: "If a needed statement was removed: no answer.",
      },
    ],
  },
  limits: {
    title: "Limits",
    items: ({ questions, model, date, sample }) => [
      `${questions} questions is few. A small gap proves nothing.`,
      `Only one answering model was measured (${model}).`,
      "Each system was run only once on these questions.",
      `The sheets are those of ${date}. Rules change after that date.`,
      sample
        ? "The marks are provisional: no person has reviewed the answers yet."
        : "The marks come from one person.",
      sample
        ? "The questions, the settings and the provisional marks were prepared by the same language model."
        : "The questions and the settings were prepared by a language model.",
      "The model alone has a recognisable style, so the review is not perfectly blind.",
      "The quote check does not prove that the quote supports the statement.",
      "The figure check ignores context: per month or per year, less or more than, before or after tax.",
      "A quote may be cut before a “ne” (not) or a “sauf” (except).",
      "Sheet F2733 is only partly read.",
      "The official sheets do not all agree on when the 10 years for keeping invoices start (question T03).",
    ],
  },
  footer: {
    title: "Source and licence",
    source: "Source of the sheets",
    licence: "Licence",
    address: "Download address",
    file: "File name",
    snapshot: "File date",
    independent: "Independent project, not linked to the French administration.",
    answering: "Answering model",
    embedding: "Model for the search by meaning",
    runs: "Measures made on",
    code: "Code under the MIT licence.",
    repository: "Code and data on GitHub",
  },
};

export const TEXTS: Record<Lang, Texts> = { fr, en };
