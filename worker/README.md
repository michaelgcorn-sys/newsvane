# Refresh trigger + backup clock (Cloudflare Worker, free)

Live at https://summer-boat-652a.michaelgcorn.workers.dev (Cloudflare Worker "summer-boat-652a", cron 7,37 * * * *).

Without this, the Refresh button reloads the newest snapshot and the full
re-check runs automatically every 30 minutes. With it, Refresh starts a new
re-check right away (rate-limited to once per 10 minutes).

1. Create a free Cloudflare account and go to Workers & Pages, then Create Worker.
   Paste in `refresh-worker.js` and deploy.
2. On GitHub: Settings → Developer settings → Fine-grained tokens → Generate.
   Repository access: only `newsvane`. Permissions: Actions = Read and write.
3. In the Worker: Settings → Variables. Add `GITHUB_TOKEN` (encrypt it),
   `REPO` = `michaelgcorn-sys/newsvane`, `ALLOW_ORIGIN` = `https://michaelgcorn-sys.github.io`.
4. Put the Worker URL in `site/config.js` as `refreshEndpoint` and commit.
5. Backup clock: in the Worker, Settings → Triggers → Cron Triggers → add
   `7,37 * * * *`. The Worker then starts a refresh every 30 minutes itself,
   so the page stays fresh even when GitHub's built-in schedule runs late.
