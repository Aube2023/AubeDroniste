"""Un même justificatif pour plusieurs brevets (A1/A3 et A2, STS-01 et STS-02) :
le pilote le reprend sans le renvoyer, et la revue admin signale les fichiers
identiques."""
import io

import app as A
import services


def test_reprise_du_justificatif_et_jumeaux(make_user, auth_client, app_ctx):
    pilote = make_user("reprise", role="pilot")
    client = auth_client(pilote["id"])
    r = client.post("/espace/pilote/certification", data={
        "authority": "EASA", "title": "Categorie Ouverte A2", "reference": "FRA-RP-1",
        "document": (io.BytesIO(b"%PDF-1.4 brevet"), "brevet.pdf")},
        content_type="multipart/form-data")
    assert r.status_code in (302, 303)
    premier = services.list_certifications(pilote["id"])[0]
    assert premier["document_path"]
    client.post("/espace/pilote/certification", data={
        "authority": "EASA", "title": "Categorie Ouverte A1/A3", "reference": "FRA-RP-1",
        "reuse_document": str(premier["id"])})
    certs = services.list_certifications(pilote["id"])
    assert len(certs) == 2 and len({c["document_path"] for c in certs}) == 1
    twins = services.certification_document_twins(certs, A.UPLOAD_DIR)
    assert set(twins) == {c["id"] for c in certs}


def test_reprise_refusee_pour_le_brevet_d_un_autre(make_user, auth_client, app_ctx):
    autre = make_user("autre_pilote", role="pilot")
    services.add_certification(autre["id"], authority="EASA", title="A2", reference="X",
                               issued_at="", expires_at="", document_path="uploads/autre.pdf")
    cert_autre = services.list_certifications(autre["id"])[0]
    moi = make_user("moi_pilote", role="pilot")
    auth_client(moi["id"]).post("/espace/pilote/certification", data={
        "authority": "EASA", "title": "A2", "reuse_document": str(cert_autre["id"])})
    mien = services.list_certifications(moi["id"])[0]
    assert not mien["document_path"]
