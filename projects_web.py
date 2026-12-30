"""Pages des projets partagés (métier et rangement des fichiers : projects.py)."""
from __future__ import annotations

import logging
import re

from flask import abort, flash, g, make_response, redirect, render_template, request, send_file, url_for

import auth
import config
import db
import i18n
import mailer
import projects
import security
import seo

log = logging.getLogger("aubepilot.projets")
PER_PAGE = 24


def _t(key: str, **values) -> str:
    return i18n.t(key, getattr(g, "lang", i18n.DEFAULT), **values)


def _seo(title: str, description: str = "", robots: str = "") -> dict:
    out = {"title": f"{title} | AubePilot"}
    if description:
        out["description"] = description[:160]
    if robots:
        out["robots"] = robots
    return out


def _visible(pid: int) -> dict:
    """Le projet, ou 404 : un brouillon n'existe que pour son auteur (et l'administrateur)."""
    p, user = projects.get(pid), getattr(g, "user", None)
    if not p or not (projects.is_public(p) or (user and (user["id"] == p["owner_id"] or user.get("is_admin")))):
        abort(404)
    return p


def _mine(pid: int) -> dict:
    p = projects.get(pid)
    if not p or p["owner_id"] != g.user["id"] or p["status"] == "hidden":
        abort(404)
    return p


def _say(refused: projects.Refused) -> None:
    flash(_t(refused.key, **refused.values), "error")


def _tell_team(pid: int, title: str) -> None:
    """Un projet devient public : l'équipe reçoit un courriel pour y jeter un œil."""
    try:
        mailer.send(to=config.CONTACT_EMAIL, subject=f"[AubePilot] Projet publié : {title}", template="contact_message",
                    context={"name": g.user.get("full_name") or "", "email": g.user.get("email") or "", "topic": "Projet publié",
                             "body": f"{title}\n{seo.CANONICAL_BASE}/projets/{pid}\n\nBouton « Retirer du site » au bas de la page.",
                             "user": {"id": g.user["id"], "username": g.user.get("username") or ""}, "ip": ""})
    except Exception as exc:
        log.warning("courriel du projet #%s non envoyé : %s", pid, exc)


def register(app, *, pages, store_photo) -> None:
    """`pages` et `store_photo` : app._pages et app._store_photo."""
    limit = security.rate_limit

    @app.template_global()
    def proj_cat(code: str) -> str:
        return _t("report.r_other") if code == "other" else _t("proj.cat." + code)

    @app.template_filter("filesize")
    def filesize(n) -> str:
        n = int(n or 0)
        return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, round(n / 1024))} KB"

    @app.route("/projets")
    def projects_list():
        category = request.args.get("cat", "")
        category = category if category in projects.CATEGORIES else ""
        text = (request.args.get("q") or "").strip()[:80]
        sort = "recent" if request.args.get("tri") == "recent" else "stars"
        total = projects.count(category, text)
        pg = pages(total, PER_PAGE)
        page_seo = seo.simple_page(getattr(g, "lang", i18n.DEFAULT), title_key="proj.h1", description_key="proj.lead")
        if category or text or sort != "stars" or pg["page"] > 1:
            page_seo = seo.query_variant(page_seo)
        return render_template("projects.html", items=projects.explore(category, text, sort, PER_PAGE, pg["start"]), total=total,
                               pg=pg, category=category, q=text, sort=sort, categories=projects.CATEGORIES,
                               licences=projects.LICENCES, refs=projects.references(category) if not text and pg["page"] == 1 else None,
                               seo=page_seo)

    @app.route("/projets/<int:pid>")
    def project_detail(pid):
        p, user = _visible(pid), getattr(g, "user", None)
        origin = projects.get(p["copied_from"]) if p["copied_from"] else None
        vs = projects.versions(pid)
        for v in vs:
            for f in v["changed"]:
                f["ext"], f["diffable"] = projects._ext(f["name"]), projects._ext(f["name"]) in projects.TEXTS
        return render_template(
            "project_detail.html", p=p, versions=vs, readme=projects.readme_html(p["readme"]),
            licence=projects.LICENCES[p["licence"]], origin=origin if projects.is_public(origin) else None,
            is_owner=bool(user and user["id"] == p["owner_id"]), is_admin=bool(user and user.get("is_admin")),
            starred=bool(user and projects.starred(pid, user["id"])),
            can_copy=projects.LICENCES[p["licence"]][2] and projects.is_public(p) and not (user and user["id"] == p["owner_id"]),
            comments=projects.comments(pid), comment_max=projects.COMMENT_MAX,
            seo=_seo(p["title"], p["summary"], "" if projects.is_public(p) else "noindex, nofollow"))

    # --- Fichiers -----------------------------------------------------------

    @app.route("/projets/<int:pid>/fichier/<int:fid>")
    def project_file(pid, fid):
        """Toujours en téléchargement ; ?vue=1 montre une image refaite par nous."""
        _visible(pid)
        f = projects.file_of(pid, fid)
        if not f:
            abort(404)
        inline = f["ext"] in projects.IMAGES and request.args.get("vue") == "1"
        mime = {"png": "image/png", "webp": "image/webp"}.get(f["ext"], "image/jpeg") if inline else "application/octet-stream"
        try:
            resp = make_response(send_file(projects.blob_path(f["sha256"]), mimetype=mime, as_attachment=not inline,
                                           download_name=f["name"], etag=f["sha256"], max_age=3600))
        except FileNotFoundError:
            log.error("projet #%s : fichier %s absent du disque", pid, f["sha256"])
            abort(404)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Robots-Tag"] = "noindex"
        return resp

    @app.route("/projets/<int:pid>/voir/<int:fid>")
    def project_file_view(pid, fid):
        p, f = _visible(pid), projects.file_of(pid, fid)
        if not f:
            abort(404)
        old = projects.file_of(pid, request.args.get("avant", type=int) or 0)
        lines = projects.diff(old, f) if old else [(" ", x) for x in projects.text_of(f).splitlines()]
        if not lines:
            abort(404)
        return render_template("project_file.html", p=p, f=f, old=old, lines=lines, seo=_seo(f["name"], robots="noindex, follow"))

    @app.route("/projets/<int:pid>/version/<int:number>.zip")
    @limit(per_minute=6, per_hour=60)
    def project_zip(pid, number):
        p = _visible(pid)
        v = next((v for v in projects.versions(pid) if v["number"] == number and v["files"]), None)
        if not v:
            abort(404)
        name = re.sub(r"[^\w.-]+", "-", f"{p['title']}-{v['name']}").strip("-.")[:80] or f"projet-{pid}"
        resp = make_response(send_file(projects.zip_of(v), mimetype="application/zip", as_attachment=True, download_name=name + ".zip"))
        resp.headers["X-Robots-Tag"] = "noindex"
        return resp

    # --- Gestes des visiteurs connectés ---------------------------------------

    @app.route("/projets/<int:pid>/etoile", methods=["POST"])
    @auth.login_required
    @limit(per_minute=30, per_hour=300)
    def project_star(pid):
        if not projects.is_public(_visible(pid)):
            abort(404)
        projects.toggle_star(pid, g.user["id"])
        return redirect(url_for("project_detail", pid=pid))

    @app.route("/projets/<int:pid>/copier", methods=["POST"])
    @auth.login_required
    @limit(per_minute=5, per_hour=30)
    def project_copy(pid):
        p = _visible(pid)
        if not projects.may_copy(p, g.user["id"]):
            abort(403)
        try:
            new = projects.copy(p, g.user["id"])
        except projects.Refused as exc:
            _say(exc)
            return redirect(url_for("project_detail", pid=pid))
        flash(_t("proj.copied"), "success")
        return redirect(url_for("project_edit", pid=new))

    @app.route("/projets/<int:pid>/questions", methods=["POST"])
    @auth.login_required
    @limit(per_minute=6, per_hour=40)
    def project_comment(pid):
        p = _visible(pid)
        body = request.form.get("body") or ""
        if projects.is_public(p) and projects.add_comment(p, g.user["id"], body) and p["owner_id"] != g.user["id"]:
            try:
                owner = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?", (p["owner_id"],))
                mailer.send_new_contact_message(recipient=dict(owner), sender=dict(g.user), body=f"{p['title']}\n\n{body.strip()[:projects.COMMENT_MAX]}",
                                                thread_path=f"/projets/{pid}#questions")
            except Exception as exc:
                log.warning("courriel de question sur le projet #%s non envoyé : %s", pid, exc)
        return redirect(url_for("project_detail", pid=pid) + "#questions")

    @app.route("/projets/<int:pid>/questions/<int:cid>/supprimer", methods=["POST"])
    @auth.login_required
    def project_comment_delete(pid, cid):
        if not projects.delete_comment(cid, g.user):
            abort(404)
        return redirect(url_for("project_detail", pid=pid) + "#questions")

    # --- Espace de l'auteur -----------------------------------------------------

    @app.route("/espace/projets")
    @auth.login_required
    def my_projects():
        return render_template("my_projects.html", items=projects.of_user(g.user["id"], public_only=False),
                               used=projects.used_bytes(g.user["id"]), quota=projects.ACCOUNT_MB * 1048576,
                               licences=projects.LICENCES, seo=_seo(_t("proj.mine"), robots="noindex, nofollow"))

    def _cover():
        f = request.files.get("cover")
        if not f or not f.filename:
            return None
        rel, err = store_photo(f, "projet", g.user["id"])
        if err:
            raise projects.Refused("proj.err_type", name=f.filename[:80])
        return rel

    def _form(project, form):
        return render_template("project_form.html", project=project, form=form, categories=projects.CATEGORIES,
                               licences=projects.LICENCES, limits=projects,
                               seo=_seo(_t("proj.edit" if project else "proj.new"), robots="noindex, nofollow"))

    @app.route("/projets/nouveau", methods=["GET", "POST"])
    @auth.login_required
    @limit(per_minute=6, per_hour=30, methods=("POST",))
    def project_new():
        if request.method == "GET":
            return _form(None, {"category": "multirotor", "licence": "cc-by-4.0", "is_public": 1})
        try:
            fields = projects.validate(request.form)
            uploads = projects.read_uploads(request.files.getlist("files"), projects.room(g.user["id"]))
            pid = projects.create(g.user["id"], fields, uploads, _cover() or "",
                                  request.form.get("version") or "", request.form.get("notes") or "")
        except projects.Refused as exc:
            _say(exc)
            return _form(None, request.form), 400
        if fields["is_public"]:
            _tell_team(pid, fields["title"])
        flash(_t("proj.saved"), "success")
        return redirect(url_for("project_detail", pid=pid))

    @app.route("/projets/<int:pid>/modifier", methods=["GET", "POST"])
    @auth.login_required
    @limit(per_minute=10, per_hour=60, methods=("POST",))
    def project_edit(pid):
        p = _mine(pid)
        if request.method == "GET":
            return _form(p, p)
        try:
            fields = projects.validate(request.form)
            projects.update(p, fields, _cover())
        except projects.Refused as exc:
            _say(exc)
            return _form(p, request.form), 400
        if fields["is_public"] and not p["is_public"]:
            _tell_team(pid, fields["title"])
        flash(_t("proj.saved"), "success")
        return redirect(url_for("project_detail", pid=pid))

    @app.route("/projets/<int:pid>/version", methods=["GET", "POST"])
    @auth.login_required
    @limit(per_minute=6, per_hour=40, methods=("POST",))
    def project_version(pid):
        p = _mine(pid)
        if request.method == "POST":
            try:
                projects.new_version(p, request.form.get("version") or "", request.form.get("notes") or "",
                                     projects.read_uploads(request.files.getlist("files"), projects.room(g.user["id"])), set(request.form.getlist("remove")))
                flash(_t("proj.saved"), "success")
                return redirect(url_for("project_detail", pid=pid) + "#versions")
            except projects.Refused as exc:
                _say(exc)
        return render_template("project_version.html", p=p, last=projects.latest(pid), limits=projects,
                               seo=_seo(_t("proj.new_version"), robots="noindex, nofollow"))

    @app.route("/projets/<int:pid>/supprimer", methods=["POST"])
    @auth.login_required
    def project_delete(pid):
        projects.delete(_mine(pid))
        flash(_t("proj.deleted"), "info")
        return redirect(url_for("my_projects"))

    @app.route("/admin/projets/<int:pid>/statut", methods=["POST"])
    @auth.admin_required
    def admin_project_status(pid):
        projects.set_hidden(pid, request.form.get("status") == "hidden")
        return redirect(url_for("project_detail", pid=pid))
