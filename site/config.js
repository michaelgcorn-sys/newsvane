// Optional: URL of the refresh trigger (see worker/README.md). Leave empty and
// the Refresh button simply reloads the newest snapshot.
window.NEWSVANE_CONFIG = {
  refreshEndpoint: "https://summer-boat-652a.michaelgcorn.workers.dev",
  staleMinutes: 45,
  // Big message shown at the very top of the page. Set to "" to hide it.
  topBanner: "",
  // The team's X List. The button in "Trending now" opens it in the X app.
  xListUrl: "https://x.com/i/lists/1151899281080619010",
  xListName: "NEWS"
};
