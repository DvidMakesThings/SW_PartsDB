from db import get_session
from db.models import Part
from services.design_service import create_project
from services.parts_service import PartsService
from tests.test_designs import app, post


def test_used_in_updates_stock_links_project_and_undoes(app):
    with get_session() as db:
        uid = PartsService.create(db, {"tt": "01", "ff": "02", "cc": "01", "ss": "01", "MPN": "R-USE"}).dmtuid
        project = create_project(db, "DMT-HW-CHTR-PBOM-V200", "Christmas Tree")
        db.commit()
        project_id = project.id
    client = app.test_client()
    client.get(f"/part/{uid}")
    assert "no stock count" in client.get(post(client, f"/part/{uid}/usage", {"amount": "3", "_key": "k0"}).location).get_data(as_text=True)

    edit = client.get(f"/part/{uid}/edit").get_data(as_text=True)
    import re
    version = re.search(r'name="_stock_version" value="([^"]+)"', edit)[1]
    client.post(f"/part/{uid}/edit", data={"Quantity": "20", "Location": "Drawer", "_inventory_key": "count", "_stock_version": version})

    post(client, f"/part/{uid}/usage", {"amount": "5", "project_id": str(project_id), "_key": "k1"})
    post(client, f"/part/{uid}/usage", {"amount": "2", "project_id": "", "_key": "k2"})
    assert "Only 13 available" in client.get(post(client, f"/part/{uid}/usage", {"amount": "99", "_key": "k3"}).location).get_data(as_text=True)
    with get_session() as db:
        assert db.get(Part, uid).quantity == "13"
    page = client.get(f"/part/{uid}").get_data(as_text=True)
    assert "Christmas Tree" in page and "No project" in page
    project_page = client.get(f"/designs/{project_id}").get_data(as_text=True)
    assert uid in project_page and "<td>5</td>" in project_page

    movement = re.search(rf'/part/{uid}/usage/(\d+)/undo', page)[1]
    post(client, f"/part/{uid}/usage/{movement}/undo", {"_key": "k4"})
    with get_session() as db:
        quantity = db.get(Part, uid).quantity
    assert quantity == "15"
    assert post(client, f"/part/{uid}/usage/{movement}/undo", {"_key": "k5"}).status_code == 302
