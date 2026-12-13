/* Fil des pilotes (/fil) : j'aime sans recharger, heures relatives dans la
   langue de la page, apercu de la photo/video avant publication, copie du
   lien. Tout marche aussi sans JavaScript (formulaires classiques). */
(function () {
  var lang = document.documentElement.lang || "fr";

  // --- « il y a 5 min » dans la langue de la page -------------------------
  function relTimes() {
    if (!window.Intl || !Intl.RelativeTimeFormat) return;
    var rtf = new Intl.RelativeTimeFormat(lang, { numeric: "auto" });
    var now = Date.now();
    document.querySelectorAll(".fpost time, .fcom time").forEach(function (el) {
      var d = new Date(el.getAttribute("datetime"));
      if (isNaN(d)) return;
      var s = Math.round((d - now) / 1000), a = Math.abs(s), txt;
      if (a < 45) txt = rtf.format(0, "second");
      else if (a < 3600) txt = rtf.format(Math.round(s / 60), "minute");
      else if (a < 86400) txt = rtf.format(Math.round(s / 3600), "hour");
      else if (a < 86400 * 7) txt = rtf.format(Math.round(s / 86400), "day");
      else txt = d.toLocaleDateString(lang, { day: "numeric", month: "short", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
      el.textContent = txt;
      el.title = d.toLocaleString(lang);
    });
  }
  relTimes();
  setInterval(relTimes, 60000);

  // --- Reactions sans recharger la page (2026-12-12) ------------------------
  // Clic court sur « J'aime » : J'aime (ou retire sa reaction). Survol (souris)
  // ou appui long (doigt) : la rangee Bravo, J'adore, Instructif, Soutien.
  var EMO = { like: "👍", bravo: "👏", love: "❤️", insight: "💡", support: "🤝" };
  document.addEventListener("submit", function (e) {
    var form = e.target.closest && e.target.closest(".js-like-form");
    if (!form || !window.fetch) return;
    e.preventDefault();
    var sub = e.submitter || form.querySelector(".js-react-main");
    var fd = new FormData(form);
    if (sub && sub.name) fd.set(sub.name, sub.value);
    var main = form.querySelector(".js-react-main");
    form.classList.remove("open");
    main.disabled = true;
    fetch(form.action, { method: "POST", body: fd, credentials: "same-origin",
                         headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { if (!r.ok) throw r; return r.json(); })
      .then(function (data) {
        var code = data.reaction;
        main.classList.toggle("on", !!code);
        main.setAttribute("aria-pressed", code ? "true" : "false");
        main.value = code || "like";
        var opt = code && form.querySelector('.freact-opt[value="' + code + '"]');
        main.textContent = (code ? EMO[code] : "👍") + " " + (opt ? opt.dataset.label : main.dataset.likeLabel);
        form.querySelectorAll(".freact-opt").forEach(function (o) { o.classList.toggle("on", o.value === code); });
        if (code) { main.classList.remove("pop"); void main.offsetWidth; main.classList.add("pop"); }
        var post = form.closest(".fpost"), span = post && post.querySelector(".js-likes");
        if (span) {
          span.hidden = !data.likes;
          span.querySelector(".js-top").textContent = (data.top && data.top.length ? data.top : ["👍"]).join("");
          span.querySelector(".js-n").textContent = span.dataset.tpl.replace("__N__", data.likes);
        }
      })
      .catch(function () { form.submit(); })
      .finally(function () { main.disabled = false; });
  });
  // Appui long sur « J'aime » (telephone) : ouvre la rangee au lieu d'aimer.
  var pressTimer = null, longPressed = false;
  document.addEventListener("touchstart", function (e) {
    var main = e.target.closest && e.target.closest(".js-react-main");
    if (!main) return;
    longPressed = false;
    pressTimer = setTimeout(function () {
      longPressed = true;
      document.querySelectorAll(".freact.open").forEach(function (f) { f.classList.remove("open"); });
      main.closest(".freact").classList.add("open");
    }, 450);
  }, { passive: true });
  ["touchend", "touchmove", "touchcancel"].forEach(function (ev) {
    document.addEventListener(ev, function () { clearTimeout(pressTimer); }, { passive: true });
  });
  document.addEventListener("click", function (e) {
    var main = e.target.closest && e.target.closest(".js-react-main");
    if (main && longPressed) { e.preventDefault(); longPressed = false; return; }
    if (!(e.target.closest && e.target.closest(".freact"))) {
      document.querySelectorAll(".freact.open").forEach(function (f) { f.classList.remove("open"); });
    }
  }, true);
  document.addEventListener("contextmenu", function (e) {
    if (e.target.closest && e.target.closest(".js-react-main")) e.preventDefault();
  });

  // --- Bouton « Commenter » : place le curseur dans le champ ----------------
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest('[data-action="feed-comment"]');
    if (b) {
      var input = document.getElementById(b.dataset.target);
      if (input) { input.scrollIntoView({ block: "center", behavior: "smooth" }); input.focus(); }
      return;
    }
    var s = e.target.closest && e.target.closest('[data-action="feed-share"]');
    if (s) {
      var done = function () {
        var i18n = document.getElementById("feed-i18n");
        s.textContent = "✓ " + (i18n ? i18n.dataset.copied : "OK");
      };
      if (navigator.share && matchMedia("(pointer: coarse)").matches) {
        navigator.share({ url: s.dataset.url }).catch(function () {});
      } else if (navigator.clipboard) {
        navigator.clipboard.writeText(s.dataset.url).then(done, function () {});
      }
    }
  });

  // --- Bouton de publication occupe pendant l'envoi (texte seul) ----------
  var form = document.querySelector(".fcompose");
  if (form) {
    form.addEventListener("submit", function () {
      var b = form.querySelector('button[type="submit"]');
      setTimeout(function () { b.disabled = true; b.classList.add("busy"); }, 0);
    });
  }

  // --- Suivre / ne plus suivre sans recharger -------------------------------
  document.addEventListener("submit", function (e) {
    var f = e.target.closest && e.target.closest(".js-follow-form");
    if (!f || !window.fetch) return;
    e.preventDefault();
    var btn = f.querySelector("button");
    btn.disabled = true;
    fetch(f.action, { method: "POST", body: new FormData(f), credentials: "same-origin",
                      headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { if (!r.ok) throw r; return r.json(); })
      .then(function (data) {
        // Tous les boutons du meme auteur sur la page changent ensemble.
        document.querySelectorAll('.js-follow-form[action="' + f.getAttribute("action") + '"] button').forEach(function (b) {
          b.classList.toggle("on", data.following);
          b.setAttribute("aria-pressed", data.following ? "true" : "false");
          b.textContent = data.following ? b.dataset.on : b.dataset.off;
        });
        var cnt = document.querySelector(".js-followers");
        if (cnt && typeof data.followers === "number") cnt.textContent = data.followers;
      })
      .catch(function () { f.submit(); })
      .finally(function () { btn.disabled = false; });
  });

  // --- Carrousel : glisser au doigt (scroll-snap), fleches, points ----------
  document.querySelectorAll("[data-carousel]").forEach(function (car) {
    var track = car.querySelector(".car-track");
    var slides = track.children, n = slides.length;
    var dots = car.querySelectorAll(".car-dots span"), count = car.querySelector(".car-count");
    var prev = car.querySelector(".car-prev"), next = car.querySelector(".car-next");
    function idx() { return Math.round(track.scrollLeft / Math.max(1, track.clientWidth)); }
    function go(i) {
      i = Math.max(0, Math.min(n - 1, i));
      track.scrollTo({ left: i * track.clientWidth, behavior: "smooth" });
    }
    function sync() {
      var i = Math.abs(idx());
      dots.forEach(function (d, k) { d.classList.toggle("on", k === i); });
      if (count) count.textContent = (i + 1) + " / " + n;
      if (prev) prev.disabled = i === 0;
      if (next) next.disabled = i === n - 1;
      // Une video qui sort de l'ecran se met en pause.
      Array.prototype.forEach.call(slides, function (s, k) {
        var v = s.querySelector("video");
        if (v && k !== i && !v.paused) v.pause();
      });
    }
    var t = null;
    track.addEventListener("scroll", function () { clearTimeout(t); t = setTimeout(sync, 60); });
    if (prev) prev.addEventListener("click", function () { go(Math.abs(idx()) - 1); });
    if (next) next.addEventListener("click", function () { go(Math.abs(idx()) + 1); });
    car.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") { e.preventDefault(); go(Math.abs(idx()) - 1); }
      if (e.key === "ArrowRight") { e.preventDefault(); go(Math.abs(idx()) + 1); }
    });
    sync();
  });
})();
