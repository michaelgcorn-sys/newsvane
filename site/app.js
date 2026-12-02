/* NewsVane front end. Reads snapshot.json written by the scheduled job. */
(function () {
  "use strict";
  var CFG = window.NEWSVANE_CONFIG || {};
  var STALE_MIN = CFG.staleMinutes || 45;
  var POLL_MS = 2 * 60 * 1000;          // re-check for a new snapshot every 2 min
  var MANUAL_MAX_MS = 15 * 60 * 1000;   // a manual refresh never holds the button longer than this
  var snap = null, lastChecked = null, manual = null;

  var $ = function (id) { return document.getElementById(id); };
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function safeUrl(u) { return /^https?:\/\//i.test(u || "") ? u : null; }
  function link(item, cls) {
    var u = safeUrl(item.url);
    if (!u) return "";
    return '<a class="' + (cls || "t") + '" href="' + esc(u) + '" target="_blank" rel="noopener">' +
      esc(item.title) + "</a>";
  }
  function et(iso, withDay) {
    if (!iso) return "—";
    var o = { hour: "numeric", minute: "2-digit", timeZone: "America/New_York" };
    if (withDay) { o.weekday = "short"; o.month = "short"; o.day = "numeric"; }
    return new Date(iso).toLocaleString("en-US", o) + " ET";
  }
  function ageMin() { return snap ? (Date.now() - new Date(snap.finished_at)) / 60000 : Infinity; }

  // ---------- rendering ----------
  function listCard(block, opts) {
    opts = opts || {};
    var lis = block.items.map(function (it) {
      var rel = it.related && safeUrl(it.related.url)
        ? '<a class="related" href="' + esc(it.related.url) + '" target="_blank" rel="noopener">↳ ' +
          esc(it.related.title) + "</a>" : "";
      return '<li data-f="' + esc((it.title + " " + (it.meta || "")).toLowerCase()) + '"><div>' +
        link(it) + (it.meta ? '<span class="meta">' + esc(it.meta) + "</span>" : "") + rel + "</div></li>";
    }).join("");
    var via = block.items[0] && block.items[0].via ? '<span class="via">via ' + esc(block.items[0].via) + "</span>" : "";
    return '<article class="card ' + (opts.cls || "") + '"><h4><span>' + esc(block.label) + "</span>" + via + "</h4><ol>" +
      lis + "</ol>" + (block.note ? '<div class="note">' + esc(block.note) + "</div>" : "") + "</article>";
  }

  function render() {
    if (!snap) return;
    // how to read
    var omittedNames = (snap.omitted || []).map(function (o) { return o.source; });
    $("howto").innerHTML = "<b>How to read this page:</b> it refreshes on its own every 30 minutes. This edition was checked " +
      "<b>" + esc(et(snap.finished_at, true)) + "</b> (all sources checked in " + Math.round(snap.duration_s || 0) + " seconds), and every item links to its source." +
      (omittedNames.length ? " Left out this cycle (blocked or didn't respond): " + esc(omittedNames.join(", ")) + "." : "");

    // everywhere
    var ev = snap.everywhere || [];
    $("everywhere-body").innerHTML = ev.length ? ev.map(function (e) {
      return '<article class="ev" data-f="' + esc((e.term + " " + e.hits.map(function (h) { return h.title; }).join(" ")).toLowerCase()) + '">' +
        '<span class="tag">On ' + e.sources + " sources</span>" + link({ title: e.term === e.term.toLowerCase() ? e.term.replace(/\b\w/g, function (c) { return c.toUpperCase(); }) : e.term, url: e.url }) +
        (e.summary && safeUrl(e.summary.url) ? '<a class="sum" href="' + esc(e.summary.url) + '" target="_blank" rel="noopener">' +
          esc(e.summary.title) + ' <span class="src">— ' + esc(e.summary.source) + "</span></a>" : "") +
        (e.also && e.also.length ? '<span class="meta">Also trending as: ' + esc(e.also.join(", ")) + "</span>" : "") +
        "<ul>" + e.hits.map(function (h) {
          return "<li><b>" + esc(h.source.split(" — ")[0]) + ":</b> " + link(h, "h") + "</li>";
        }).join("") + "</ul></article>";
    }).join("") : '<p class="empty">Nothing is trending across three or more sources at once right now.</p>';

    function fill(id, blocks, cls) {
      var ok = (blocks || []).filter(function (b) { return b.ok && b.items && b.items.length; });
      $(id).innerHTML = ok.length ? ok.map(function (b) { return listCard(b, { cls: cls }); }).join("")
        : '<p class="empty">No sources in this section returned usable items this cycle.</p>';
    }
    // newsrooms, grouped
    var groups = [], byGroup = {};
    (snap.news || []).forEach(function (b) {
      if (!(b.ok && b.items && b.items.length)) return;
      var g = b.group || "";
      if (!byGroup[g]) { byGroup[g] = []; groups.push(g); }
      byGroup[g].push(b);
    });
    $("news-body").innerHTML = groups.length ? groups.map(function (g) {
      return '<div class="ngroup">' + (g ? '<h3 class="gh">' + esc(g) + "</h3>" : "") +
        '<div class="grid grid-news">' + byGroup[g].map(function (b) {
          return listCard(b, { cls: "news" + (b.key === "drudge" ? " drudge" : "") });
        }).join("") +
        "</div></div>";
    }).join("") : '<p class="empty">No newsrooms returned usable items this cycle.</p>';
    fill("trends-body", snap.trends);
    fill("watching-body", snap.watching || snap.boards);
    fill("reading-body", snap.reading);

    var t = (snap.touchstones || []).filter(function (b) { return b.ok && b.items.length; });
    $("touchstones-body").innerHTML = t.map(function (b) {
      var it = b.items[0];
      return '<article class="touch" data-f="' + esc((it.title + " " + b.label).toLowerCase()) + '"><span class="lab">' + esc(b.label) + "</span>" +
        link(it) + (it.meta ? '<span class="meta">' + esc(it.meta) + "</span>" : "") +
        (b.as_of ? '<span class="meta">As of ' + esc(b.as_of) + "</span>" : "") +
        (b.note ? '<div class="note">' + esc(b.note) + "</div>" : "") + "</article>";
    }).join("");

    var om = snap.omitted || [];
    $("omitted-block").hidden = !om.length;
    $("omitted").innerHTML = om.map(function (o) {
      return "<li><b>" + esc(o.source) + "</b>: " + esc(o.reason) + "</li>";
    }).join("");
    applyFilter();
    renderStatus();
  }

  function renderStatus() {
    var a = $("age"), b = $("banner");
    if (!snap) { a.textContent = "No snapshot yet"; return; }
    var mins = ageMin();
    a.textContent = window.innerWidth < 640
      ? "Updated " + et(snap.finished_at).replace(" ET", "")
      : "Updated " + et(snap.finished_at) + " · Checked " + et(lastChecked && lastChecked.toISOString());
    a.classList.toggle("stale", mins > STALE_MIN);
    var msg = "", bad = false;
    if (manual && manual.state === "running") {
      msg = "Refresh running: checking every source now. New results usually land within a few minutes.";
    } else if (manual && manual.state === "failed") {
      msg = manual.msg; bad = true;
    } else if (snap.run && snap.run.last_run_failed) {
      msg = "The latest scheduled refresh failed (" + et(snap.run.failed_at) + "). Showing the last good snapshot from " +
        et(snap.finished_at, true) + ". Use Refresh to try again."; bad = true;
    } else if (mins > STALE_MIN) {
      msg = "Stale: this data is " + Math.round(mins) + " minutes old. The automatic refresh is late. Press Refresh to try again.";
      bad = true;
    } else if (manual && manual.state === "info") {
      msg = manual.msg;
    }
    b.hidden = !msg; b.textContent = msg; b.classList.toggle("bad", bad);
  }

  // ---------- data ----------
  function load() {
    return fetch("snapshot.json?t=" + Date.now(), { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (s) {
        lastChecked = new Date();
        var changed = !snap || s.finished_at !== snap.finished_at || JSON.stringify(s.run) !== JSON.stringify(snap.run);
        snap = s;
        if (changed) render(); else renderStatus();
        return s;
      })
      .catch(function (e) {
        lastChecked = new Date();
        if (!snap) { $("age").textContent = "Couldn't load data"; }
        renderStatus();
        throw e;
      });
  }

  // ---------- manual refresh ----------
  // Always available. With a trigger endpoint configured it starts a new collection run;
  // without one it just reloads the newest snapshot. The button can never get stuck:
  // it is re-enabled when new data lands, when the trigger fails, or after MANUAL_MAX_MS.
  function refresh() {
    var btn = $("refresh");
    btn.disabled = true; btn.textContent = "Refreshing…";
    var before = snap && snap.finished_at;
    var done = function (state, msg) {
      manual = state ? { state: state, msg: msg } : null;
      btn.disabled = false; btn.textContent = "Refresh"; renderStatus();
    };
    if (!CFG.refreshEndpoint) {
      load().then(function () {
        done("info", "Loaded the newest snapshot. A full re-check of every source runs automatically every 30 minutes.");
      }, function () { done("failed", "Couldn't reach the server. Check your connection and try again."); });
      return;
    }
    fetch(CFG.refreshEndpoint, { method: "POST" })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (res) {
        if (!res.ok) {
          // rate-limited or failed: show why, load whatever is newest, re-enable
          load().catch(function () {});
          done(res.j.error ? "info" : "failed", res.j.error || "The refresh couldn't be started. Try again in a minute.");
          return;
        }
        manual = { state: "running" }; renderStatus();
        var t0 = Date.now();
        (function poll() {
          load().then(function (s) {
            if (s.finished_at !== before) return done(null);
            if (Date.now() - t0 > MANUAL_MAX_MS) return done("failed", "The refresh didn't finish in 15 minutes. It may have stalled; you can try again now.");
            setTimeout(poll, 20000);
          }, function () {
            if (Date.now() - t0 > MANUAL_MAX_MS) return done("failed", "Couldn't confirm the refresh. Try again.");
            setTimeout(poll, 20000);
          });
        })();
      })
      .catch(function () { done("failed", "The refresh couldn't be started (network error). Try again."); });
  }

  // ---------- filter ----------
  function applyFilter() {
    var q = ($("filter").value || "").trim().toLowerCase();
    document.querySelectorAll("[data-f]").forEach(function (el) {
      el.classList.toggle("hide", !!q && el.getAttribute("data-f").indexOf(q) === -1);
    });
    document.querySelectorAll(".card").forEach(function (c) {
      var any = c.querySelector("li:not(.hide)");
      c.classList.toggle("hide", !!q && !any);
    });
  }

  if (CFG.xListUrl && /^https:\/\/(x|twitter)\.com\//.test(CFG.xListUrl)) {
    $("xlist").href = CFG.xListUrl; $("xlist").hidden = false; $("xlist-chip").hidden = false;
    $("xlist-name").textContent = CFG.xListName ? "(" + CFG.xListName + ")" : "";
  }
  if (CFG.topBanner) { $("topbanner").textContent = CFG.topBanner; $("topbanner").hidden = false; }
  // ---------- share ----------
  // Phones: opens the system share sheet (Messages, Mail, WhatsApp, Slack...).
  // Computers without a share sheet: copies the link and says so.
  var SHARE_URL = "https://michaelgcorn-sys.github.io/newsvane/";
  var SHARE_TEXT = "NewsVane: what everyone's talking about, updated every 30 minutes. " +
    "On iPhone, open in Safari, tap Share, then Add to Home Screen to keep it as an app.";
  function toast(msg) {
    var el = document.createElement("div"); el.className = "toast"; el.textContent = msg;
    document.body.appendChild(el); setTimeout(function () { el.remove(); }, 3500);
  }
  function copyLink() {
    var done = function () { toast("Link copied. Paste it into a text or email."); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(SHARE_URL).then(done, fallback);
    } else { fallback(); }
    function fallback() {
      var ta = document.createElement("textarea"); ta.value = SHARE_URL; document.body.appendChild(ta);
      ta.select(); try { document.execCommand("copy"); done(); } catch (e) { toast(SHARE_URL); } ta.remove();
    }
  }
  $("share").addEventListener("click", function () {
    if (navigator.share) {
      navigator.share({ title: "NewsVane", text: SHARE_TEXT, url: SHARE_URL }).catch(function (e) {
        if (e && e.name !== "AbortError") copyLink();
      });
    } else { copyLink(); }
  });

  $("refresh").addEventListener("click", refresh);
  $("filter").addEventListener("input", applyFilter);
  load().catch(function () {});
  setInterval(function () { if (!manual || manual.state !== "running") load().catch(function () {}); }, POLL_MS);
  setInterval(renderStatus, 30000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) load().catch(function () {}); });
})();
