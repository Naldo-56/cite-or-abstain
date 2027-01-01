# When the repository becomes public

To be done by hand, in this order.

1. Make the repository public (Settings, General).
2. Settings, Code security: turn on secret scanning and push protection.
3. Settings, Pages: set the source to "GitHub Actions".
4. Settings, Secrets and variables, Actions, Variables: add `PUBLISH` with the value `true`.
   This turns on the Pages and Sheets workflows.
5. Run `ssh-keygen -t ed25519 -N "" -f sheets-key`. Add `sheets-key.pub` under Settings, Deploy
   keys, with write access. Add the content of `sheets-key` as the Actions secret
   `SHEETS_DEPLOY_KEY`. Delete both files.
6. Settings, Rules, Rulesets: for `main`, require the status checks `check` and `web`, block
   force pushes and deletion, and add "Deploy keys" to the bypass list, so that the Sheets
   workflow can still push.
7. Only then, Settings, General: tick "Allow merge commits" and "Allow auto-merge".
8. Move `docs/dependabot.yml` to `.github/dependabot.yml` and delete its first line.
9. Create a release and attach the ZIP of the measured snapshot (`vosdroits-latest.zip`, with
   its `snapshot.json`). Check that its SHA-256 is the one in `data/manifest.json`, and state
   the source and the licence written there.
10. Actions: run Pages by hand once, then Sheets, and check both.
11. In both READMEs, replace "It is not online yet" with the address of the page.

If `reviews/2027-01-01/marks.json` is added, before or after this, run
`uv run python -m tools.publish`, build the page, and take the two images
`docs/comparison-*.png` again.
