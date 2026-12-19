from backend import db as dbmod
from helpers import card_count


def test_phrasebook_lists_only_pack_items(client):
    data = client.get("/api/phrasebook").get_json()
    assert data["total"] == 12
    ids = {item["id"] for item in data["items"]}
    assert "it.item.caffe" in ids
    assert "it.item.buongiorno" in ids
    assert "it.item.ciao" not in ids  # lesson vocab is not a phrasebook entry
    assert "ru.item.privet" in ids
    assert "zh.item.nihao" in ids
    for item in data["items"]:
        assert item["situation"] in ("greetings", "cafe")
        assert item["saved_to_srs"] is False
        assert item["favourite"] is False
        assert item["audio_text"]
    ru = next(i for i in data["items"] if i["id"] == "ru.item.privet")
    assert ru["romanization"] == "privet"

    situations = {s["situation"]: s["count"] for s in data["situations"]}
    assert situations == {"cafe": 4, "greetings": 8}
    assert len(data["packs"]) == 6


def test_phrasebook_filters(client):
    assert client.get("/api/phrasebook?lang=it").get_json()["total"] == 4
    assert client.get("/api/phrasebook?lang=it&situation=cafe").get_json()["total"] == 2
    assert client.get("/api/phrasebook?situation=greetings&lang=ru").get_json()["total"] == 2
    assert client.get("/api/phrasebook?lang=uk").get_json()["total"] == 2
    assert client.get("/api/phrasebook?lang=zh").get_json()["total"] == 2

    q = client.get("/api/phrasebook?q=arrivederci").get_json()
    assert q["total"] == 1
    assert q["items"][0]["id"] == "it.item.arrivederci"

    q = client.get("/api/phrasebook?lang=it&q=coffee").get_json()
    assert {i["id"] for i in q["items"]} == {"it.item.caffe", "it.item.un-caffe"}

    q = client.get("/api/phrasebook?q=caffè").get_json()
    assert q["total"] == 2

    q = client.get("/api/phrasebook?q=privet").get_json()
    assert q["total"] == 1
    assert q["items"][0]["id"] == "ru.item.privet"

    assert client.get("/api/phrasebook?lang=xx").status_code == 400


def test_favourite_toggle_and_filter(client):
    resp = client.post("/api/phrasebook/it.item.caffe/favourite")
    assert resp.status_code == 200
    assert resp.get_json() == {"item_id": "it.item.caffe", "favourite": True}

    favs = client.get("/api/phrasebook?fav=1").get_json()
    assert favs["total"] == 1
    assert favs["items"][0]["id"] == "it.item.caffe"
    assert favs["items"][0]["favourite"] is True

    resp = client.post("/api/phrasebook/it.item.caffe/favourite")
    assert resp.get_json()["favourite"] is False
    assert client.get("/api/phrasebook?fav=1").get_json()["total"] == 0
    assert client.get("/api/phrasebook?fav=true").get_json()["total"] == 0


def test_save_to_srs_toggles_card_due_immediately(client, db):
    resp = client.post("/api/phrasebook/it.item.caffe/save")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["saved"] is True
    assert data["saved_to_srs"] is True
    assert data["card_id"] == "srs:item:it.item.caffe"
    assert data["due_count"] == 1
    assert card_count(db) == 1
    row = db.execute("SELECT * FROM srs_cards WHERE id = 'srs:item:it.item.caffe'").fetchone()
    assert row["language"] == "it"
    assert row["ref_type"] == "item"
    assert row["ref_id"] == "it.item.caffe"
    assert row["source"] == "phrasebook"
    assert row["front"] == "caffè"
    assert row["back"] == "coffee"
    assert row["audio_text"] == "caffè"
    assert row["state"] == "new"
    assert row["ease"] == 2.5
    assert row["reps"] == 0

    listing = client.get("/api/phrasebook?lang=it").get_json()
    item = next(i for i in listing["items"] if i["id"] == "it.item.caffe")
    assert item["saved_to_srs"] is True
    assert item["srs_card_id"] == "srs:item:it.item.caffe"

    due = client.get("/api/srs/due").get_json()
    assert [c["id"] for c in due["cards"]] == ["srs:item:it.item.caffe"]

    # Toggle off removes the card and its reviews
    client.post("/api/srs/srs:item:it.item.caffe/grade", json={"grade": "good"})
    assert db.execute("SELECT COUNT(*) AS n FROM srs_reviews").fetchone()["n"] == 1
    resp = client.post("/api/phrasebook/it.item.caffe/save")
    data = resp.get_json()
    assert data["saved"] is False
    assert data["card_id"] is None
    assert data["due_count"] == 0
    assert card_count(db) == 0
    assert db.execute("SELECT COUNT(*) AS n FROM srs_reviews").fetchone()["n"] == 0

    listing = client.get("/api/phrasebook?lang=it").get_json()
    item = next(i for i in listing["items"] if i["id"] == "it.item.caffe")
    assert item["saved_to_srs"] is False


def test_phrasebook_unknown_items_404(client):
    assert client.post("/api/phrasebook/nope/save").status_code == 404
    assert client.post("/api/phrasebook/nope/favourite").status_code == 404
    # Lesson vocab item is not in the phrasebook
    assert client.post("/api/phrasebook/it.item.ciao/save").status_code == 404
    assert client.post("/api/phrasebook/it.item.ciao/favourite").status_code == 404
