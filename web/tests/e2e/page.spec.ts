import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";
import { url } from "./sites.ts";

// Every test fails on a console error, a failed request or a request to another server.
const test = base.extend<{ problems: void }>({
  problems: [
    async ({ page }, use) => {
      const problems: string[] = [];
      page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
      page.on("pageerror", (error) => problems.push(error.message));
      page.on("request", (request) => {
        const { protocol, hostname } = new URL(request.url());
        if (protocol !== "data:" && hostname !== "127.0.0.1") problems.push(request.url());
      });
      page.on("response", (r) => r.status() >= 400 && problems.push(`${r.status()} ${r.url()}`));
      await use();
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

const LANGUAGES = [
  {
    lang: "fr",
    path: "./",
    sentence: "moins de réponses justes (1 contre 3, sur 5), moins de réponses fausses (1 contre 2, sur 8)",
    provisional: "Scores provisoires",
    human: "Notes données par une seule personne",
    notice: "Cet outil informe. Il ne remplace pas un conseil juridique ni le site officiel.",
    changed: "La fiche derrière cette réponse a changé depuis le test",
    none: "Aucune des 8 questions",
  },
  {
    lang: "en",
    path: "en/",
    sentence: "fewer correct answers (1 against 3, out of 5), fewer wrong answers (1 against 2, out of 8)",
    provisional: "Provisional scores",
    human: "made by one person",
    notice: "This tool informs. It does not replace legal advice or the official site.",
    changed: "The sheet behind this answer has changed since the test",
    none: "None of the 8 questions",
  },
];

const detail = (page: Page) => page.locator("article.question");

for (const t of LANGUAGES) {
  test(`${t.lang}: sentence, warnings, scores and notices`, async ({ page }) => {
    await page.goto(t.path);
    await expect(page.locator("html")).toHaveAttribute("lang", t.lang);
    await expect(page.locator(".summary")).toContainText(t.sentence);
    // At the top, then by the scores, the verdicts and the failures.
    await expect(page.getByText(t.provisional)).toHaveCount(4);
    await expect(page.getByText(t.notice)).toHaveCount(2);
    await expect(page.getByRole("table").getByRole("row")).toHaveCount(11);
    await expect(detail(page).locator("h3")).toHaveAttribute("lang", "fr");
    await expect(detail(page).locator("blockquote").first()).toHaveAttribute("lang", "fr");
  });

  test(`${t.lang}: human marks remove the warning, and no failure is said plainly`, async ({
    page,
  }) => {
    await page.goto(url("human") + (t.lang === "en" ? "en/" : ""));
    await expect(page.getByText(t.provisional)).toHaveCount(0);
    await expect(page.getByText(t.human)).toHaveCount(4);
    await expect(page.getByText(t.none)).toBeVisible();
  });

  test(`${t.lang}: a changed sheet is reported only when the file says so`, async ({ page }) => {
    await page.goto(url("root") + (t.lang === "en" ? "en/" : "") + "#T02");
    await expect(detail(page)).toContainText(t.changed);
    await page.goto(`${t.path}#T02`);
    await expect(detail(page)).toHaveAttribute("id", "T02");
    await expect(page.getByText(t.changed)).toHaveCount(0);
  });

  for (const width of [375, 1280]) {
    for (const colorScheme of ["light", "dark"] as const) {
      test(`${t.lang} ${width}px ${colorScheme}: accessible, no sideways scroll`, async ({
        page,
      }) => {
        await page.setViewportSize({ width, height: 800 });
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        for (const id of ["T02", "T06"]) {
          await page.goto(`${t.path}#${id}`);
          await expect(detail(page)).toHaveAttribute("id", id);
          await page.locator("details").evaluateAll((list) => {
            for (const d of list) (d as HTMLDetailsElement).open = true;
          });
          const axe = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa", "best-practice"])
            .analyze();
          expect(axe.violations).toEqual([]);
          const overflow = await page.evaluate(
            () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
          );
          expect(overflow).toBe(0);
        }
      });
    }
  }
}

test("a refusal gives its reason, the removed statements and the closest sheets", async ({
  page,
}) => {
  await page.goto("en/#T02");
  const answer = detail(page).locator(".answer").nth(2);
  await expect(answer).toContainText("Needless refusal");
  await expect(answer).toContainText("The checks removed a statement");
  await expect(answer).toContainText("Figure absent from the quote: 6 ans.");
  await expect(answer).toContainText("Quote altered");
  await expect(answer.getByRole("link", { name: /Sheet F111/ }).first()).toBeVisible();
});

test("quotes are highlighted in their passage", async ({ page }) => {
  await page.goto("#T01");
  // The page has started: only then is a change of address sure to be followed.
  await expect(detail(page).locator("h3")).toBeFocused();
  const answer = detail(page).locator(".answer").nth(2);
  await expect(answer.locator(".passage mark")).toHaveText(
    "Le seuil d'exemple est de 15 000 € pour l'année en cours.",
  );
  await page.goto("#T07");
  await expect(detail(page).locator(".sheet-notice mark")).toHaveText(
    "Les règles de cet exemple ont changé le 1er janvier 2027.",
  );
  await expect(detail(page)).toContainText("La citation vient de l’avis sur la fiche");
  await expect(detail(page).locator(".passage mark")).toHaveCount(0);
  await page.goto("#T08");
  await expect(detail(page)).toContainText("introuvable mot pour mot");
  await expect(detail(page).locator(".answer").nth(1).locator("mark")).toHaveCount(0);
});

test("the address links a question, and the other language keeps it", async ({ page }) => {
  await page.goto("#T05");
  await expect(detail(page)).toHaveAttribute("id", "T05");
  await expect(detail(page).locator("h3")).toBeInViewport();
  await page.getByRole("link", { name: "English version" }).click();
  await expect(page).toHaveURL(`${url("sub")}en/#T05`);
  await expect(detail(page)).toHaveAttribute("id", "T05");
  await page.getByRole("link", { name: "Version française" }).click();
  await expect(page).toHaveURL(`${url("sub")}#T05`);
});

test("a failure leads to its question", async ({ page }) => {
  await page.goto("./");
  await page.locator(".failures a[href='#T08']").click();
  await expect(detail(page)).toHaveAttribute("id", "T08");
  await expect(detail(page).locator("h3")).toBeFocused();
});

test("filters narrow the list", async ({ page }) => {
  await page.goto("./");
  const items = page.locator(".questions li");
  await expect(items).toHaveCount(8);
  await page.getByLabel("Afficher").selectOption("error");
  await expect(items).toHaveCount(1);
  await expect(page.getByRole("status")).toHaveText("1 question affichée");
  await page.getByLabel("Afficher").selectOption("partial");
  await expect(items).toHaveCount(0);
  await expect(page.getByRole("status")).toHaveText("Aucune question pour ce filtre.");
});

test("everything works from the keyboard, with a visible focus", async ({ page }) => {
  await page.goto("./");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Aller au contenu" })).toBeFocused();
  await expect(page.getByRole("link", { name: "Aller au contenu" })).toBeInViewport();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "English version" })).toBeFocused();
  await page.getByLabel("Afficher").focus();
  await page.keyboard.press("Tab");
  const first = page.locator(".questions a").first();
  await expect(first).toBeFocused();
  await expect(first).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(detail(page)).toHaveAttribute("id", "T02");
  await expect(detail(page).locator("h3")).toBeFocused();
});

test("links leave only for the official site and the repository", async ({ page }) => {
  await page.goto("#T02");
  await expect(detail(page)).toHaveAttribute("id", "T02");
  const hrefs = await page.locator("a").evaluateAll((list) => list.map((a) => a.getAttribute("href")!));
  for (const href of hrefs) {
    expect(href).toMatch(
      /^(#|\/cite-or-abstain\/|https:\/\/entreprendre\.service-public\.gouv\.fr\/|https:\/\/github\.com\/Naldo-56\/cite-or-abstain$)/,
    );
  }
});

test("an unknown address shows a page in both languages", async ({ browser }) => {
  // Its own page: the 404 is what is expected here.
  const page = await browser.newPage();
  const response = await page.goto(`${url("sub")}nothing/`);
  expect(response?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "Page introuvable" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await page.close();
});
