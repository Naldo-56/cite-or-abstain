# cite-or-abstain

*[Version française](README.fr.md)*

An assistant that answers questions about running a business in France from the official fact
sheets of Entreprendre.Service-Public.gouv.fr. It quotes the sheet word for word, or it does
not answer.

Does checking the sources help? Three systems using the same language model were measured on the
same 40 questions, frozen before the run:

- **model-alone** answers from memory;
- **basic-rag** searches the sheets, then answers, with no checks;
- **cite-or-abstain** does the same search, then code checks every quote and every figure, and
  declines to answer when a needed statement fails.

> This tool informs. It does not replace legal advice or the official site.

## Result

<!-- scores:start -->
**Provisional scores: the marks are a sample made by a language model, and no person has reviewed the answers yet.**

**Compared with the same search without checks (basic-rag), cite-or-abstain gave fewer correct answers, as many wrong answers and more needless refusals.**

| | Correct (of 30) | Partly correct (of 30) | Needless refusals (of 30) | Wrong (of 40) | Right refusals (of 8) |
| --- | ---: | ---: | ---: | ---: | ---: |
| model-alone | 4 (13.3%) | 9 (30%) | 0 (0%) | 22 (55%) | 5 (62.5%) |
| basic-rag | 23 (76.7%) | 6 (20%) | 0 (0%) | 0 (0%) | 8 (100%) |
| cite-or-abstain | 16 (53.3%) | 5 (16.7%) | 8 (26.7%) | 0 (0%) | 8 (100%) |

One question out of 40 is 2.5 points.

<details>
<summary>All the measures</summary>

| | model-alone | basic-rag | cite-or-abstain |
| --- | ---: | ---: | ---: |
| **Questions with an answer in the sheets (30)** | | | |
| Correct | 4 (13.3%) | 23 (76.7%) | 16 (53.3%) |
| Partly correct | 9 (30%) | 6 (20%) | 5 (16.7%) |
| Wrong | 17 (56.7%) | 0 (0%) | 0 (0%) |
| Abstained | 0 (0%) | 0 (0%) | 8 (26.7%) |
| Technical error | 0 (0%) | 1 (3.3%) | 1 (3.3%) |
| **Questions to decline (8)** | | | |
| Abstained | 5 (62.5%) | 8 (100%) | 8 (100%) |
| Wrong | 3 (37.5%) | 0 (0%) | 0 (0%) |
| Partly correct | 0 (0%) | 0 (0%) | 0 (0%) |
| Correct | 0 (0%) | 0 (0%) | 0 (0%) |
| Technical error | 0 (0%) | 0 (0%) | 0 (0%) |
| **False assumptions to correct (2)** | | | |
| Correct | 0 (0%) | 2 (100%) | 2 (100%) |
| Partly correct | 0 (0%) | 0 (0%) | 0 (0%) |
| Wrong | 2 (100%) | 0 (0%) | 0 (0%) |
| Abstained | 0 (0%) | 0 (0%) | 0 (0%) |
| Technical error | 0 (0%) | 0 (0%) | 0 (0%) |
| **All questions (40)** | | | |
| Correct | 4 (10%) | 25 (62.5%) | 18 (45%) |
| Partly correct | 9 (22.5%) | 6 (15%) | 5 (12.5%) |
| Wrong | 22 (55%) | 0 (0%) | 0 (0%) |
| Abstained | 5 (12.5%) | 8 (20%) | 16 (40%) |
| Technical error | 0 (0%) | 1 (2.5%) | 1 (2.5%) |
| **Search and quotes** | | | |
| Expected sheet found by the search (/30) | - | 29 (96.7%) | 29 (96.7%) |
| Shown quotes found word for word | - | 59 (93.7%) | 44 (100%) |
| Quote supports the statement | - | 41 (65.1%) | 33 (75%) |
| Quote supports it partly | - | 20 (31.7%) | 9 (20.5%) |
| Quote does not support it | - | 2 (3.2%) | 2 (4.5%) |
| Median seconds per question | 9.25 | 10.72 | 11.24 |

</details>
<!-- scores:end -->

![Comparison of the three systems on the results page](docs/comparison-en.png)

The [results page](web/README.md) shows the three answers to each of the 40 questions, with each
quote in its passage, and everything cite-or-abstain got wrong. It is not online yet: see
"Run it" to open it on your computer.

## How it works

1. **Search** the sheets by meaning and by keywords, and keep 5 passages.
2. **First check:** if no passage is close enough to the question, do not answer.
3. **Answer:** the model writes statements, each with an exact quote from one passage, or says
   that the passages are not enough.
4. **Check the quotes:** each one must be in its passage word for word. Only spaces, apostrophes
   and quotation marks may differ.
5. **Check the figures:** each amount, date, percentage and duration must be in the quote.
6. **Decide:** remove the statements that fail. If a needed one was removed, do not answer.

| Part | Choice |
| --- | --- |
| Answering model | Ministral 3 8B (`ministral-3:8b-instruct-2512-q4_K_M`), run locally with Ollama |
| Embedding model | `BAAI/bge-m3`, run locally |
| Search | PostgreSQL with pgvector and French full text, merged |
| Code | Python, FastAPI, LlamaIndex; Next.js for the page |

## Run it

**The local assistant** needs only Docker:

```sh
docker compose --profile app up -d
```

Then open <http://127.0.0.1:8000>. The first start needs about 22 GB of disk and builds the index,
which takes about 7 hours on a processor (an estimate). [`api/README.md`](api/README.md) gives
the needs, the settings and how to follow the progress. It uses today's sheets, not those of the
measures.

**The scores**, from the saved runs, without a model or a key (with [uv](https://docs.astral.sh/uv/)):

```sh
uv sync
uv run python -m tools.scores
```

**The results page** (with Node.js 24):

```sh
cd web
npm ci
npm run build
python3 -m http.server 8080 -d out
```

Then open <http://127.0.0.1:8080>.

**The tests:** `uv run pytest`. Those of the database run when `TEST_DATABASE_URL` points to a
PostgreSQL with pgvector.

## Method

- **Questions.** 60 questions written as a business owner would ask them, in French: 20 to adjust
  the systems, 40 for the test. Some have no answer in the sheets, and some rest on a false
  assumption. Each has its expected sheet, passage and facts. The test file was frozen, and
  [its hash](questions/test.sha256) recorded, before the first measured run.
- **Runs.** Each system answered the 40 questions once, with the same model, at temperature 0.
  The two systems that search share the search and the instructions. Every answer, passage and
  raw reply is in [`runs/`](runs/README.md). Errors count as results.
- **Marks.** Each answer is marked correct, partly correct, wrong or abstained, without the
  system's name. Each quote is marked on whether it supports its statement.
  [`reviews/2027-01-01`](reviews/2027-01-01/README.md) says who made the marks and how.
- **Numbers.** The scores above and on the page are calculated from these files by
  `python -m tools.publish`. CI fails if they differ.

## Limits

- 40 questions, one answering model, one run of each system: small gaps prove nothing.
- The questions, the settings and the sample marks were prepared with the same language model.
  The questions and the settings were approved by a person.
- The model alone has a recognisable style, so a review without names is not perfectly blind.
- An exact quote does not prove that the statement is true to it. It can also be cut before a
  "ne" (not) or a "sauf" (except).
- The figure check ignores the context: per month or per year, more or less than, before or
  after tax.
- The checks also remove right answers, for example when the model shortens a quote.
- On the 20 development questions, the first check made no difference.
- One sheet (F2733) is only partly read. The official sheets do not all agree on when the 10
  years for keeping invoices start (question T03).
- The sheets are those of 1 January 2027. Rules change.

**Not tested:** Docker Desktop on Windows, the NVIDIA option of Docker Compose, a complete first
start in Docker (the index was built outside Docker, and the containers were tried on part of
the sheets with a smaller model), Firefox and Safari, a screen reader, and the workflows that
publish the page and check the sheets every week.

## Source and licence

The fact sheets come from **Entreprendre.Service-Public.gouv.fr / DILA**, under the
[Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence):

- address: <https://lecomarquage.service-public.gouv.fr/vdd/3.5/pro/zip/vosdroits-latest.zip>
- file: `vosdroits-latest.zip`, 1 January 2027, SHA-256 in [`data/manifest.json`](data/manifest.json)

This project is independent: no public service runs or endorses it. The code is under the
[MIT licence](LICENSE).
