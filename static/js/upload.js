/* Televersement confortable pour tout <form data-upload> :
   - glisser-deposer sur la zone .dropzone (ou clic pour choisir) ;
   - apercu des fichiers choisis (photo, video, nom et poids), chacun retirable ;
   - barre de progression pendant l'envoi (XHR), puis on suit la redirection
     du serveur comme un envoi classique.
   Sans JavaScript, le formulaire reste un formulaire ordinaire.
   Textes : attributs data-t-* du formulaire (traduits cote serveur).
   data-max-video-s (portfolio, fil) : une video plus longue est retiree avant
   l'envoi, avec un message ; le serveur la couperait de toute facon (videos.py). */
(function () {
  function fmtSize(b) {
    if (b >= 1073741824) return (b / 1073741824).toFixed(1) + " Go";
    if (b >= 1048576) return (b / 1048576).toFixed(1) + " Mo";
    return Math.max(1, Math.round(b / 1024)) + " Ko";
  }

  function setup(form) {
    var input = form.querySelector('input[type="file"]');
    if (!input) return;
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

    function render() {
      dropVideos();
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

    form.addEventListener("submit", function (e) {
      if (e.defaultPrevented || !window.XMLHttpRequest || !window.FormData) return;
      if (!input.files || !input.files.length) return;   // envoi classique (champ requis, etc.)
      e.preventDefault();
      var xhr = new XMLHttpRequest();
      var fill = bar.querySelector(".upl-fill"), pct = bar.querySelector(".upl-pct");
      bar.hidden = false;
      if (submit) { submit.disabled = true; submit.classList.add("busy"); }
      xhr.upload.addEventListener("progress", function (ev) {
        if (!ev.lengthComputable) return;
        var p = Math.round(ev.loaded / ev.total * 100);
        fill.style.width = p + "%";
        pct.textContent = p < 100
          ? (form.dataset.tSending || "Envoi") + " " + p + " % · " + fmtSize(ev.loaded) + " / " + fmtSize(ev.total)
          : (form.dataset.tProcessing || "Traitement…");
      });
      xhr.addEventListener("load", function () {
        if (xhr.status >= 200 && xhr.status < 400 && xhr.responseURL) {
          window.location.assign(xhr.responseURL);
        } else {
          document.open(); document.write(xhr.responseText); document.close();
        }
      });
      xhr.addEventListener("error", function () {
        pct.textContent = form.dataset.tError || "Échec de l'envoi.";
        if (submit) { submit.disabled = false; submit.classList.remove("busy"); }
      });
      xhr.open((form.getAttribute("method") || "POST").toUpperCase(), form.action || location.href);
      xhr.send(new FormData(form));
    });
  }

  document.querySelectorAll("form[data-upload]").forEach(setup);
})();
