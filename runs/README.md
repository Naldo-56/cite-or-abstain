# Saved runs

Every published number comes from a run saved here, and can be rechecked from it without a
model or a key. A run is one system asked every question of one set, in a folder
`<date>-<system>/` (UTC date; `-2`, `-3`... for later runs of the same day). A run is never
written over, resumed or repaired.

The systems are `model-alone`, `basic-rag` and `cite-or-abstain`.

## run.json

| key | meaning |
| --- | --- |
| `format_version` | 1 |
| `system` | one of the three systems |
| `question_set` | `development` or `test` |
| `questions_sha256` | SHA-256 of the question file |
| `question_count` | number of questions asked for |
| `started_at`, `ended_at` | UTC; `ended_at` is `null` if the process was killed |
| `model`, `models_returned` | name asked for, and the distinct names the service answered with |
| `model_version` | label given by who ran it, or `null` |
| `generation` | generation settings |
| `system_prompt` | the exact instructions given to the model |
| `reply_schema` | the JSON schema sent to the model with them |
| `threshold` | only for `cite-or-abstain`, otherwise `null` |
| `search` | search settings and index information (keys below), `null` for `model-alone` |
| `commit` | `hash` of the code, and `uncommitted`: whether the tree had changes (new files in `runs/` aside) |
| `warm_up` | whether the model was called once, unmeasured and with a longer timeout, before the first question; `basic-rag` and `cite-or-abstain` then also made one unmeasured search before it |
| `complete` | `false` if the run stopped before the last question |

The keys of `search` (`--candidates`, `--limit`, `--rrf-constant` and `--device` set the four
that can be chosen):

| key | meaning |
| --- | --- |
| `candidates` | passages taken from each of the two lists, by meaning and by keywords |
| `rrf_constant` | constant of the reciprocal rank fusion that merges them |
| `limit` | passages given to the model |
| `snapshot_sha256` | SHA-256 of the fact sheets the index was built from |
| `model_name`, `model_revision`, `dimension` | embedding model of the index and of the questions |
| `passages_sha256` | SHA-256 of the passages of the index |
| `device` | where the questions were embedded: `cpu` or `cuda` |

## results.jsonl

One JSON object per line and per question, in the order of the file, written as soon as the
question is done.

| key | meaning |
| --- | --- |
| `id`, `question` | the question as it was sent; expected answers are not here |
| `kind` | `answer`, `abstention` or `error` |
| `reason` | `null` for an answer, otherwise one of the values below |
| `statements` | what the user is shown |
| `rejected` | statements that failed the checks: `statement`, `quote`, `missing_figures` |
| `passages` | what the search found, in rank order |
| `similarity` | best similarity of the search, or `null` |
| `raw_text` | what the model sent, or `null` |
| `model_seconds`, `total_seconds` | time of the model call, and of the whole question |
| `prompt_tokens`, `completion_tokens`, `finish_reason` | as given by the service, or `null` |
| `detail` | what went wrong, for errors |

Abstentions: `nothing_found`, `below_threshold`, `model_insufficient`, `checks_failed`.
Errors: `search_unavailable`, `model_unavailable` (timeouts included), `model_error`,
`invalid_reply`, and `crash`: an unforeseen failure, of which only the type is kept. A crash
keeps nothing of what was found or received before it.

## Reading a run

`tools.runs.read_run(folder)` refuses an unknown format version, missing or extra keys, a cut
line, a question id that appears twice, and a complete run that does not have
`question_count` results.
