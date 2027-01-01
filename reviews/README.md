# Blind reviews

One person marks every answer without knowing which system wrote it. Their marks are the
published result. A review is a folder here holding the three files below.

```sh
python -m tools.review make <run> <run> <run> --questions <file> --out reviews/<name>
python -m tools.review check reviews/<name>/marks.json reviews/<name>/key.json
```

`make` takes one complete run of each system, made on that question file, and never replaces
an existing page or key.

## review.html

The page to mark on. Open it by double-click; it needs no network. Step 1 marks the answers.
Once they are all marked and locked, step 2 asks whether each quote supports its statement.

Marks are saved in the browser at every change. That copy can be lost (browser data cleared,
private window), so use "Download my marks" often and keep the file. "Load marks" reads it
back. A browser renames a second download (`marks (1).json`): keep the latest one.

## key.json

Says which systems wrote each answer and quote, and which systems gave no answer. **Do not
open it before the marking is finished.** Without it the marks cannot be counted, and it
cannot be made again: a new page has new ids.

## marks.json

The file downloaded from the page.

| key | meaning |
| --- | --- |
| `format_version` | 1 |
| `review_id` | the review it belongs to, as in the page and the key |
| `step` | 1 while answers are open, 2 once they are locked |
| `answers` | per answer id: `mark` (`correct`, `partial`, `wrong`, `abstained`) and `note` |
| `quotes` | per quote id: `mark` (`supports`, `partial`, `no`) and `note` |
| `saved_at` | when it was downloaded, UTC |

`mark` is `null` for a note written before a mark was chosen. `check` says how much is left,
without naming any system, and may be run half-way. It succeeds only when everything is
marked.

## Scores

```sh
python -m tools.scores           # print them
python -m tools.publish          # write web/data/results.json and the tables of the READMEs
python -m tools.publish --check  # fail if a committed file differs from the saved files
```

Both need only the saved files. `marks.json` is counted when it is there, and otherwise
`marks.sample.json`, with a warning that the scores are provisional. Neither is to be run by the
person marking before their marks are saved.
