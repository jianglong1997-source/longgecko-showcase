(function () {
  var slug = document.body.getAttribute("data-gecko");
  var g = (window.LG_GECKOS || {})[slug];
  var cfg = window.LG_CONFIG || {};
  if (!g) { return; }

  function set(id, text) { var el = document.getElementById(id); if (el) el.textContent = text; }
  set("code", g.code);
  set("morph", g.morph);
  set("recessive", g.recessive);
  set("r-code", g.code);
  set("r-morph", g.morph);
  set("r-recessive", g.recessive);
  set("r-sex", g.sex);
  set("r-dob", g.dob);

  var video = document.getElementById("video");
  if (video) {
    if (g.poster) video.setAttribute("poster", g.poster);
    var src = video.querySelector("source");
    if (src && g.video) { src.src = g.video; video.load(); }
  }

  // Case-insensitive: "Sold", "SOLD", " sold " all count as sold.
  var sold = String(g.status || "").trim().toLowerCase() === "sold";
  var pill = document.getElementById("pill");
  if (pill) {
    pill.className = "pill " + (sold ? "sold" : "available");
    pill.textContent = sold ? "Sold Out · 已售" : "Available · 在售";
  }
  set("r-status", sold ? "Sold Out · 已售" : "Available · 在售");

  var cta = document.getElementById("cta");
  if (!cta) return;
  cta.innerHTML = "";
  if (sold) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "btn btn-sold";
    b.disabled = true;
    b.setAttribute("aria-disabled", "true");
    b.textContent = "Sold Out · 已售";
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
