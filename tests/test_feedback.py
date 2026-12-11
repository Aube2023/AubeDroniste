"""Page « Donner mon avis » (/espace/avis) : un usager connecté envoie une idée
ou un problème ; le retour arrive dans la boîte /admin/messages et l'usager le
retrouve, avec notre réponse, sur la même page."""
import services


def test_visiteur_redirige_vers_connexion(client):
    r = client.get("/espace/avis")
    assert r.status_code in (302, 303)


def test_envoi_et_historique(make_user, auth_client, app_ctx):
    user = make_user("avis")
    client = auth_client(user["id"])
    r = client.get("/espace/avis")
    assert r.status_code == 200 and "Aidez-nous à améliorer AubePilot." in r.get_data(as_text=True)
    r = client.post("/espace/avis", data={"kind": "idea", "page": "/pilotes",
                                          "message": "Ajouter un filtre par type de drone."},
                    follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Votre retour a été envoyé" in html
    assert "Ajouter un filtre par type de drone." in html and "Langue du site" not in html
    rows = services.list_user_feedback(user["id"])
    assert len(rows) == 1 and rows[0]["topic"] == "Avis : Idée d'amélioration"
    assert services.count_contact_messages("new") >= 1


def test_message_trop_court_refuse(make_user, auth_client):
    client = auth_client(make_user("avis_court")["id"])
    r = client.post("/espace/avis", data={"kind": "bug", "message": "court"})
    assert r.status_code == 400
