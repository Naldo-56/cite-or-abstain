# How the public repository is set up

- **Pages** publishes the results page after CI succeeds on `main`.
- **Sheets** compares the official sheets with the measured ones every week, and commits only if
  something changed. It writes to `main` with the deploy key "Sheets workflow", whose private
  half is the Actions secret `SHEETS_DEPLOY_KEY`.
- The Actions variable `PUBLISH` turns both on or off.
- **`main` is protected** by the ruleset "Protect main": the checks `check`, `web` and `image` must have
  passed on a commit, and it cannot be deleted or force-pushed. Only deploy keys are exempt. To
  update it, push to `dev`, wait for CI, then move `main` forward to the same commit.
- **Dependabot** proposes updates every week. Minor and patch ones merge by themselves once the
  checks pass; major ones and those of the Docker images wait for a decision. The check `image`
  builds the assistant's image and runs the Python tests in it, but never starts the assistant
  with its models. Merge `main` back into `dev` afterwards. Such a
  merge starts no workflow on `main`: run Pages by hand if the page is concerned.
- The release v1.0.0 holds the measured sheets.

If the marks in `reviews/2027-01-01/marks.json` change, run
`uv run python -m tools.publish`, build the page, and take the two images
`docs/comparison-*.png` again.
