(function () {
  var slug = document.body.getAttribute("data-gecko");
  var g = (window.LG_GECKOS || {})[slug];
  var cfg = window.LG_CONFIG || {};
  if (!g) { return; }

  function set(id, text) { var el = document.getElementById(id); if (el) el.textContent = text; }
  // Never show "100%" before Het (partial percentages like 50%/60%/66% stay).
  function cleanHet(t) { return String(t == null ? "" : t).replace(/\b100\s*%\s*(?=het)/gi, ""); }
  set("code", g.code);
  set("morph", cleanHet(g.morph));
  set("recessive", cleanHet(g.recessive));
  set("r-code", g.code);
  set("r-morph", cleanHet(g.morph));
  set("r-recessive", cleanHet(g.recessive));
  set("r-sex", g.sex);
  set("r-dob", g.dob);

  // Cache-bust video/poster URLs with the ?v= of this script so replaced media is re-fetched.
  var MEDIA_V = (function () {
    var scripts = document.getElementsByTagName("script");
    for (var i = 0; i < scripts.length; i++) {
      var m = /[?&]v=([^&#]+)/.exec(scripts[i].getAttribute("src") || "");
      if (m) return m[1];
    }
    return "";
  })();
  function bust(u) {
    u = String(u || "");
    if (!u || !MEDIA_V || /[?&]v=/.test(u)) return u;
    return u + (u.indexOf("?") >= 0 ? "&" : "?") + "v=" + MEDIA_V;
  }

  // No video yet -> the page shows the "Video Coming Soon" placeholder.
  // If a video is later added to the data, swap the placeholder for the real player.
  var wrap = document.querySelector(".video-wrap");
  var ph = wrap ? wrap.querySelector(".video-placeholder") : null;
  if (wrap && ph && g.video) {
    var nv = document.createElement("video");
    nv.id = "video";
    nv.controls = true;
    nv.setAttribute("playsinline", "");
    nv.setAttribute("webkit-playsinline", "");
    nv.preload = "metadata";
    if (g.poster) nv.setAttribute("poster", bust(g.poster));
    var ns = document.createElement("source");
    ns.src = bust(g.video);
    ns.type = "video/mp4";
    nv.appendChild(ns);
    wrap.replaceChild(nv, ph);
  }
  var video = document.getElementById("video");
  if (video) {
    if (g.poster) video.setAttribute("poster", bust(g.poster));
    var src = video.querySelector("source");
    if (src && g.video) { src.src = bust(g.video); video.load(); }
  }

  // Case-insensitive: "Sold", "SOLD", " sold " all count as sold.
  var sold = String(g.status || "").trim().toLowerCase() === "sold";
  var reserved = String(g.status || "").trim().toLowerCase() === "reserved";
  var unavailable = sold || reserved;
  var label = sold ? "Sold Out · 已售" : (reserved ? "Reserved · 已预留" : "Available · 在售");
  var pill = document.getElementById("pill");
  if (pill) {
    pill.className = "pill " + (unavailable ? "sold" : "available");
    pill.textContent = label;
  }
  set("r-status", label);

  var cta = document.getElementById("cta");
  if (!cta) return;
  cta.innerHTML = "";
  if (unavailable) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "btn btn-sold";
    b.disabled = true;
    b.setAttribute("aria-disabled", "true");
    b.textContent = label;
    cta.appendChild(b);
  } else {
    var phone = String(cfg.WHATSAPP_PHONE || "60135525212").replace(/[^0-9]/g, "");
    // Always WhatsApp: fall back to the LongGecko number if config.js is missing/stale. Never Linktree.
    if (!phone) phone = "60135525212";
    var a = document.createElement("a");
    a.className = "btn btn-wa";
    a.rel = "noopener";
    var msg = String(cfg.WHATSAPP_MESSAGE || "Hi LongGecko, I'd like to inquire about {code}").replace("{code}", g.code);
    a.href = "https://wa.me/" + phone + "?text=" + encodeURIComponent(msg);
    a.textContent = "WhatsApp 咨询 · Inquire on WhatsApp";
    cta.appendChild(a);
  }
})();
