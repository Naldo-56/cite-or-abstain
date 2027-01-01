# Questions

The assistant is measured on 60 questions about running a business in
France: 20 for development (`dev.json`) and 40 for the test (`test.json`).

## Format

One UTF-8 JSON file per set:

```json
{"set": "development", "snapshot_sha256": "<SHA-256 of the sheets ZIP>", "questions": []}
```

Every question has `id` (`D01` in development, `T01` in test), `type`, `question` (in French)
and `expected`. The other keys depend on the type, and no other key is accepted.

| type | meaning | expected | other keys |
| --- | --- | --- | --- |
| `answer` | the sheets contain the answer | `answer` | `sheet`, `other_sheets`, `depends_on_case`, `passages`, `facts` |
| `unrelated` | the subject is not covered | `abstain` | `note` |
| `close` | a nearby subject is covered, not this one | `abstain` | `note` |
| `false_assumption` | the question takes something false for granted | `correct` | `sheet`, `other_sheets`, `passages`, `facts` |
| | | or `abstain` | `note` |

- `passages`: list of `{"sheet", "conditions", "quote"}`. The quote is word for word from a
  section of that sheet having exactly those conditions (possibly none).
- `facts`: strings a correct answer must contain.
- `note`: how the absence of an answer was checked.

Development holds 15 `answer`, 1 `unrelated`, 2 `close` and 2 `false_assumption`; test holds
30, 4, 3 and 3. At least 10 questions over both sets depend on the asker's case. The two sets
share no question, or nearly the same one, and no expected sheet.

## Commands

```sh
python -m tools.questions check questions/dev.json --test questions/test.json --zip <zip>
python -m tools.questions freeze questions/test.json --dev questions/dev.json --zip <zip>
```

Freezing cannot be undone: `freeze` first runs every check on both sets, quotes included, and
writes nothing if there is any problem.

## Why the test set is frozen

A test is only worth something if the assistant was not tuned on it. The test questions stay
secret until the official run, and only their SHA-256 is published first, in `test.sha256`.
CI fails if `test.json` is in this directory without it.
Once the file is published, anyone can verify that it is the one that was frozen:

```sh
cd questions && sha256sum -c test.sha256
```

A question found wrong later is listed publicly, with the reason. It is never silently
replaced, and the frozen file is not edited.
