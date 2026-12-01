// NewsVane public Refresh trigger (Cloudflare Worker, free plan).
// Starts the GitHub "Refresh NewsVane" workflow. Built-in rate limit: if a
// run is in progress or one started in the last 10 minutes, it refuses, so a
// public button can't be used to hammer the sources.
//
// Settings (Worker > Settings > Variables):
//   GITHUB_TOKEN  (secret) fine-grained token, repo newsvane only, "Actions: read and write"
//   REPO          michaelgcorn-sys/newsvane
//   ALLOW_ORIGIN  https://michaelgcorn-sys.github.io
const MIN_GAP_MIN = 10;

export default {
  async fetch(req, env) {
    const cors = {
      "Access-Control-Allow-Origin": env.ALLOW_ORIGIN || "*",
      "Access-Control-Allow-Methods": "POST, OPTIONS",
      "Content-Type": "application/json",
    };
    if (req.method === "OPTIONS") return new Response(null, { headers: cors });
    if (req.method !== "POST") return new Response('{"error":"POST only"}', { status: 405, headers: cors });

    const gh = (path, init = {}) => fetch(`https://api.github.com/repos/${env.REPO}${path}`, {
      ...init,
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "newsvane-refresh",
        ...(init.headers || {}),
      },
    });

    const runs = await (await gh("/actions/workflows/refresh.yml/runs?per_page=1")).json();
    const last = runs.workflow_runs && runs.workflow_runs[0];
    if (last) {
      const ageMin = (Date.now() - new Date(last.created_at)) / 60000;
      // a run older than 20 minutes is treated as abandoned and doesn't block
      if (last.status !== "completed" && ageMin < 20) {
        return new Response(JSON.stringify({ error: "A refresh is already running. New results will appear shortly." }), { status: 429, headers: cors });
      }
      if (ageMin < MIN_GAP_MIN && last.status === "completed") {
        const wait = Math.ceil(MIN_GAP_MIN - ageMin);
        return new Response(JSON.stringify({ error: `Sources were just checked. Try again in ${wait} min.` }), { status: 429, headers: cors });
      }
    }
    const r = await gh("/actions/workflows/refresh.yml/dispatches", {
      method: "POST",
      body: JSON.stringify({ ref: "main" }),
    });
    if (r.status !== 204) {
      return new Response(JSON.stringify({ error: "Couldn't start the refresh." }), { status: 502, headers: cors });
    }
    return new Response('{"ok":true}', { headers: cors });
  },
};
