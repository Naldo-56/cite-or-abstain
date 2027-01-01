# Results page

A static page that shows the results of the three systems, in French at `/` and in English at
`/en/`. It has no server and no key, and asks nothing of any other site.

Every number comes from `data/results.json`, written by `python -m tools.publish`. It is read
while the site is built. Do not edit it by hand.

## Build

Node 24.

```sh
npm ci
npm run build          # writes out/
```

| variable | effect |
| --- | --- |
| `PAGES_BASE_PATH` | sub-path of the site, for example `/cite-or-abstain`; empty by default |
| `RESULTS_FILE` | another results file than `data/results.json` |
| `CHANGES_FILE` | another changes file than `data/changes.json` |

`data/changes.json` is optional:

```json
{ "checked_at": "2027-02-01", "changed": ["F123"], "missing": ["F456"] }
```

A question that rests on a listed sheet says that it has changed since the test. Without the
file, nothing is shown.

## Check

```sh
npm run lint                            # type check
npm test                                # unit tests
npx playwright install chromium         # once
npm run test:e2e                        # browser and accessibility tests
```

The tests use the made-up data of `tests/fixtures/`, never the published results.
`test:e2e` builds three versions of the site and serves them on ports 4311 to 4313.
