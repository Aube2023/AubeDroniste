/* Televersement confortable pour tout <form data-upload> :
   - glisser-deposer sur la zone .dropzone (ou clic pour choisir) ;
   - apercu des fichiers choisis (photo, video, nom et poids), chacun retirable ;
   - barre de progression pendant l'envoi (XHR), puis on suit la redirection
     du serveur comme un envoi classique.
   Sans JavaScript, le formulaire reste un formulaire ordinaire.
   Textes : attributs data-t-* du formulaire (traduits cote serveur).
   data-max-video-s (portfolio, fil) : une video plus longue est retiree avant
   l'envoi, avec un message ; le serveur la couperait de toute facon (videos.py).
   Diagnostic (2026-12-21) :
   - un fichier au mauvais format ou trop lourd (data-formats, data-img-mb) est
     retire tout de suite, avec son nom, son poids et le motif ;
   - les photos JPG/PNG/WebP sont reduites dans le navigateur avant l'envoi
     (cote le plus long data-side) : quelques centaines de Ko au lieu de 5 a
     20 Mo, l'envoi passe meme sur une connexion lente ;
   - un envoi qui echoue (connexion coupee, delai, erreur du serveur) affiche
     le motif precis et est signale a data-diag-url (page /admin/diagnostic). */
(function () {
  function fmtSize(b) {
    if (b >= 1073741824) return (b / 1073741824).toFixed(1) + " Go";
    if (b >= 1048576) return (b / 1048576).toFixed(1) + " Mo";
    return Math.max(1, Math.round(b / 1024)) + " Ko";
  }

  function fill(tpl, vars) {
    return String(tpl || "").replace(/\{(\w+)\}/g, function (m, k) { return vars[k] != null ? vars[k] : m; });
  }
  function extOf(name) { return (String(name).split(".").pop() || "").toLowerCase(); }

  function setup(form) {
    var input = form.querySelector('input[type="file"]');
    if (!input) return;
    var D = form.dataset;
    var formats = (D.formats || "").split(",").filter(Boolean);
    var imgMb = parseFloat(D.imgMb || "0");
    var side = parseInt(D.side || "0", 10);
    function refusedText(f, reasonTpl, vars) {
      return fill(D.tRefused || "{name} ({size}) : {reason}",
                  {name: f.name, size: fmtSize(f.size), reason: fill(reasonTpl, vars || {})});
    }
    function report(reason, files, extra) {
      if (!D.diagUrl || !window.fetch) return;
      var tok = form.querySelector('input[name="csrf_token"]');
      var list = Array.prototype.map.call(files || [], function (f) {
        var o = {name: f.name, size: f.size, reason: reason};
        for (var k in (extra || {})) o[k] = extra[k];
        return o;
      });
      try {
        fetch(D.diagUrl, {method: "POST", credentials: "same-origin", keepalive: true,
          headers: {"Content-Type": "application/json", "X-CSRF-Token": tok ? tok.value : ""},
          body: JSON.stringify({place: D.place || "autre", files: list})});
      } catch (err) { /* le diagnostic ne doit jamais bloquer */ }
    }
    // Zone de depot : .dropzone, ou tout le formulaire s'il porte data-drop-form.
    var zone = form.querySelector(".dropzone") || (form.hasAttribute("data-drop-form") ? form : null);
    var list = form.querySelector(".upl-list");
    if (!list) {
      list = document.createElement("div");
      list.className = "upl-list";
      (zone && zone !== form ? zone : input).insertAdjacentElement("afterend", list);
    }
    var bar = document.createElement("div");
    bar.className = "upl-progress";
    bar.hidden = true;
    bar.innerHTML = '<div class="upl-track"><div class="upl-fill"></div></div><span class="upl-pct mono small"></span>';
    var submit = form.querySelector('button[type="submit"], button:not([type])');
    (submit || list).insertAdjacentElement(submit ? "beforebegin" : "afterend", bar);
    var urls = [];
    var canSet = typeof DataTransfer !== "undefined";
    var maxVideo = parseFloat(form.dataset.maxVideoS || "0");
    var note = document.createElement("p");
    note.className = "upl-note small";
    note.setAttribute("role", "alert");
    note.hidden = true;
    list.insertAdjacentElement("afterend", note);

    // data-no-video : ajout de videos coupe ; on les retire avant l'envoi
    // (le serveur les refuse aussi).
    function dropVideos() {
      if (!form.dataset.noVideo || !canSet) return;
      var dt = new DataTransfer(), removed = false;
      Array.prototype.forEach.call(input.files || [], function (f) {
        if (/^video\//.test(f.type) || /\.(mp4|mov|webm|m4v)$/i.test(f.name)) removed = true;
        else dt.items.add(f);
      });
      if (!removed) return;
      input.files = dt.files;
      note.textContent = form.dataset.noVideo;
      note.hidden = false;
    }

    function tooLong(file) {
      var dt = new DataTransfer();
      Array.prototype.forEach.call(input.files, function (f) { if (f !== file) dt.items.add(f); });
      input.files = dt.files;
      note.textContent = file.name + " : " + (form.dataset.tVideoLong || "");
      note.hidden = false;
      render();
    }

    // Format et poids verifies des le choix : le fichier refuse est retire
    // et le motif s'affiche, avant d'attendre un envoi qui serait refuse.
    function precheck() {
      if (!canSet || (!formats.length && !imgMb)) return;
      var dt = new DataTransfer(), msgs = [], bad = [];
      Array.prototype.forEach.call(input.files || [], function (f) {
        var ext = extOf(f.name), isImg = /^image\//.test(f.type) || /^(jpe?g|png|webp|heic|heif|gif)$/.test(ext);
        if (formats.length && formats.indexOf(ext) < 0) {
          msgs.push(refusedText(f, D.tRFormat, {ext: ext || "?", formats: formats.join(", ").toUpperCase()}));
          bad.push({f: f, r: "format"});
        } else if (isImg && imgMb && f.size > imgMb * 1048576) {
          msgs.push(refusedText(f, D.tRSize, {mb: imgMb}));
          bad.push({f: f, r: "size"});
        } else dt.items.add(f);
      });
      if (!msgs.length) return;
      input.files = dt.files;
      note.textContent = msgs.join(" \u2022 ");
      note.hidden = false;
      bad.forEach(function (b) { report(b.r, [b.f], b.r === "size" ? {mb: imgMb} : {formats: formats.join(", ")}); });
    }

    function render() {
      dropVideos();
      precheck();
      urls.forEach(function (u) { URL.revokeObjectURL(u); });
      urls = [];
      list.innerHTML = "";
      var files = Array.prototype.slice.call(input.files || []);
      list.hidden = !files.length;
      files.forEach(function (f, i) {
        var item = document.createElement("div");
        item.className = "upl-item";
        var media;
        if (/^image\/(jpeg|png|webp|gif)/.test(f.type)) {
          media = document.createElement("img");
          media.alt = "";
        } else if (/^video\//.test(f.type)) {
          media = document.createElement("video");
          media.muted = true; media.preload = "metadata"; media.playsInline = true;
          if (maxVideo && canSet) media.addEventListener("loadedmetadata", function () {
            if (this.duration && this.duration > maxVideo + 0.5) { tooLong(f); }
          });
        } else {
          media = document.createElement("span");
          media.className = "upl-ext mono";
          media.textContent = (f.name.split(".").pop() || "?").toUpperCase().slice(0, 5);
        }
        if (media.tagName !== "SPAN") {
          var u = URL.createObjectURL(f);
          urls.push(u);
          media.src = u;
        }
        var meta = document.createElement("div");
        meta.className = "upl-meta small";
        var nm = document.createElement("div");
        nm.className = "upl-name";
        nm.textContent = f.name;
        var sz = document.createElement("div");
        sz.className = "muted mono";
        sz.textContent = fmtSize(f.size);
        meta.appendChild(nm); meta.appendChild(sz);
        item.appendChild(media); item.appendChild(meta);
        if (canSet) {
          var x = document.createElement("button");
          x.type = "button"; x.className = "upl-x";
          x.textContent = "✕";
          x.setAttribute("aria-label", (form.dataset.tRemove || "Retirer") + " " + f.name);
          x.addEventListener("click", function () { removeAt(i); });
          item.appendChild(x);
        }
        list.appendChild(item);
      });
      if (zone) zone.classList.toggle("has-files", files.length > 0);
    }

    function removeAt(idx) {
      var dt = new DataTransfer();
      Array.prototype.forEach.call(input.files, function (f, i) { if (i !== idx) dt.items.add(f); });
      input.files = dt.files;
      render();
    }

    function addFiles(fileList) {
      if (!canSet) return;
      var dt = new DataTransfer();
      var max = input.multiple ? 20 : 1;
      if (input.multiple) Array.prototype.forEach.call(input.files || [], function (f) { dt.items.add(f); });
      Array.prototype.forEach.call(fileList, function (f) { if (dt.items.length < max) dt.items.add(f); });
      if (!input.multiple && fileList.length) { dt = new DataTransfer(); dt.items.add(fileList[0]); }
      input.files = dt.files;
      render();
    }

    input.addEventListener("change", function () { note.hidden = true; render(); });
    if (zone) {
      ["dragenter", "dragover"].forEach(function (ev) {
        zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add("drag"); });
      });
      ["dragleave", "drop"].forEach(function (ev) {
        zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.remove("drag"); });
      });
      zone.addEventListener("drop", function (e) {
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) addFiles(e.dataTransfer.files);
      });
      if (zone !== form) zone.addEventListener("keydown", function (e) {
        if (e.target === zone && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); input.click(); }
      });
    }

    // Photo reduite dans le navigateur (redressee selon l'EXIF par
    // createImageBitmap). HEIC, GIF, petites photos : envoyees telles quelles,
    // le serveur s'en charge. Un echec garde le fichier d'origine.
    function shrink(f) {
      if (!side || !window.createImageBitmap || !/^image\/(jpeg|png|webp)$/.test(f.type) || f.size < 1200000) {
        return Promise.resolve(f);
      }
      return createImageBitmap(f, {imageOrientation: "from-image"}).then(function (bmp) {
        var k = Math.min(1, side / Math.max(bmp.width, bmp.height));
        var c = document.createElement("canvas");
        c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
        c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
        var png = f.type === "image/png";
        return new Promise(function (res) {
          c.toBlob(function (b) {
            if (!b || b.size >= f.size) return res(f);
            var name = png ? f.name : f.name.replace(/\.(png|webp|jpe?g)$/i, "") + ".jpg";
            res(new File([b], name, {type: b.type, lastModified: f.lastModified}));
          }, png ? "image/png" : "image/jpeg", 0.88);
        });
      }).catch(function () { return f; });
    }

    form.addEventListener("submit", function (e) {
      if (e.defaultPrevented || !window.XMLHttpRequest || !window.FormData) return;
      if (!input.files || !input.files.length) return;   // envoi classique (champ requis, etc.)
      e.preventDefault();
      var files = Array.prototype.slice.call(input.files);
      var fillEl = bar.querySelector(".upl-fill"), pct = bar.querySelector(".upl-pct");
      var sentPct = 0;
      bar.hidden = false;
      note.hidden = true;
      if (submit) { submit.disabled = true; submit.classList.add("busy"); }
      pct.textContent = D.tShrinking || "…";
      function fail(reason, vars) {
        var tpl = {network: D.tRNetwork, timeout: D.tRTimeout, server: D.tRServer, size: D.tRSize}[reason] || D.tError;
        var msgs = files.map(function (f) { return refusedText(f, tpl, vars); });
        pct.textContent = "";
        note.textContent = msgs.length > 2 ? fill(tpl, vars) : msgs.join(" \u2022 ");
        note.hidden = false;
        fillEl.style.width = "0";
        if (submit) { submit.disabled = false; submit.classList.remove("busy"); }
        report(reason, files, vars);
      }
      Promise.all(files.map(shrink)).then(function (ready) {
        var fd = new FormData(form);
        fd.delete(input.name);
        ready.forEach(function (f) { fd.append(input.name, f, f.name); });
        var xhr = new XMLHttpRequest();
        xhr.timeout = 15 * 60 * 1000;
        xhr.upload.addEventListener("progress", function (ev) {
          if (!ev.lengthComputable) return;
          var p = Math.round(ev.loaded / ev.total * 100);
          sentPct = p;
          fillEl.style.width = p + "%";
          pct.textContent = p < 100
            ? (D.tSending || "Envoi") + " " + p + " % · " + fmtSize(ev.loaded) + " / " + fmtSize(ev.total)
            : (D.tProcessing || "Traitement…");
        });
        xhr.addEventListener("load", function () {
          if (xhr.status >= 200 && xhr.status < 400 && xhr.responseURL) {
            window.location.assign(xhr.responseURL);
          } else if (xhr.status === 413) {
            fail("size", {mb: imgMb || "?", code: 413});
          } else if (xhr.status >= 500 || xhr.status === 0) {
            fail("server", {code: xhr.status});
          } else {
            document.open(); document.write(xhr.responseText); document.close();
          }
        });
        xhr.addEventListener("error", function () { fail("network", {pct: sentPct}); });
        xhr.addEventListener("timeout", function () { fail("timeout", {pct: sentPct}); });
        xhr.open((form.getAttribute("method") || "POST").toUpperCase(), form.action || location.href);
        xhr.send(fd);
      });
    });
  }

  document.querySelectorAll("form[data-upload]").forEach(setup);
})();
