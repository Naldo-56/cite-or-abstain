# After publication

The repository, the results page, secret scanning, the weekly check of the sheets and the release
with the measured sheets are in place. The variable `PUBLISH` (Settings, Secrets and variables,
Actions) turns the Pages and Sheets workflows on or off.

Still to be done by hand, in this order, to protect `main` and get dependency updates:

1. Run `ssh-keygen -t ed25519 -N "" -f sheets-key`. Add `sheets-key.pub` under Settings, Deploy
   keys, with write access. Add the content of `sheets-key` as the Actions secret
   `SHEETS_DEPLOY_KEY`. Delete both files.
2. Settings, Rules, Rulesets: for `main`, require the status checks `check` and `web`, block
   force pushes and deletion, and add "Deploy keys" to the bypass list, so that the Sheets
   workflow can still push.
3. Only then, Settings, General: tick "Allow merge commits" and "Allow auto-merge".
4. Move `docs/dependabot.yml` to `.github/dependabot.yml` and delete its first line.

If the marks in `reviews/2027-01-01/marks.json` change, run
`uv run python -m tools.publish`, build the page, and take the two images
`docs/comparison-*.png` again.
