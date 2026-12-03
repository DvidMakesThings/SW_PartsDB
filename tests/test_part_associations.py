import pytest

from db import get_session
from db.models import PartAssociation
from services import association_service as associations
from services.parts_service import PartsService
from tests.test_designs import app, post


def make_parts(db, *mpns):
    parts = [PartsService.create(db, {"tt": "09", "ff": "03", "cc": "02", "ss": "01", "MPN": mpn})
             for mpn in mpns]
    db.commit()
    return [p.dmtuid for p in parts]


def test_part_link_is_shown_on_both_parts_and_removed_from_either_side(app):
    with get_session() as db:
        header, plug = make_parts(db, "1720466", "1777723")
    client = app.test_client()
    client.get(f"/part/{header}")
    result = post(client, f"/part/{header}/associations", {"target": "1777723", "note": "Mating plug"})
    assert result.status_code == 302 and result.location.endswith(f"/part/{header}")
    result = post(client, f"/part/{header}/associations",
                  {"target": "https://www.digikey.at/en/products/detail/phoenix-contact/1777723/2528696"})
    assert result.status_code == 302

    header_page = client.get(f"/part/{header}").get_data(as_text=True)
    assert f'href="/part/{plug}"' in header_page and "Mating plug" in header_page
    assert "🔗 DigiKey" in header_page
    plug_page = client.get(f"/part/{plug}").get_data(as_text=True)
    assert f'href="/part/{header}"' in plug_page and "Mating plug" in plug_page
    assert "🔗 DigiKey" not in plug_page

    with get_session() as db:
        link_id = db.query(PartAssociation).filter_by(associated_dmtuid=plug).one().id
    post(client, f"/part/{plug}/associations/{link_id}/delete", {})
    assert f'href="/part/{plug}"' not in client.get(f"/part/{header}").get_data(as_text=True)


def test_invalid_and_duplicate_links_are_rejected(app):
    with get_session() as db:
        a, b, c = make_parts(db, "DUP-1", "DUP-2", "DUP-2")
        associations.add(db, a, b)
        with pytest.raises(ValueError, match="already associated"):
            associations.add(db, b, a.lower())
        with pytest.raises(ValueError, match="itself"):
            associations.add(db, a, f"http://localhost:5000/part/{a}")
        with pytest.raises(ValueError, match="Several parts"):
            associations.add(db, a, "DUP-2")
        with pytest.raises(ValueError, match="No part"):
            associations.add(db, a, "unknown-mpn")
        with pytest.raises(ValueError, match="does not exist"):
            associations.add(db, a, "DMT-99999999999")
        with pytest.raises(ValueError, match="no longer exists"):
            associations.remove(db, c, db.query(PartAssociation).one().id)
        db.commit()
    client = app.test_client()
    client.get(f"/part/{a}")
    assert client.post(f"/part/{a}/associations", data={"target": c}).status_code == 400
    result = post(client, f"/part/{a}/associations", {"target": "nothing-like-this"})
    assert result.status_code == 302
    assert "No part with DMTUID or MPN" in client.get(result.location).get_data(as_text=True)


def test_deleting_a_part_removes_its_links(app):
    with get_session() as db:
        a, b = make_parts(db, "DEL-1", "DEL-2")
        associations.add(db, a, b)
        associations.add(db, b, "https://www.mouser.com/ProductDetail/DEL-2")
        db.commit()
        PartsService.delete(db, PartsService.get(db, b))
        db.commit()
        assert db.query(PartAssociation).count() == 0
        assert associations.for_part(db, a) == []
