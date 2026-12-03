import io

import config
from db import get_session
from db.models import PartDocument
from services.parts_service import PartsService
from tests.test_designs import app, post


def test_documents_upload_open_download_and_delete(app, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PART_DOCUMENTS_DIR", tmp_path / "docs")
    with get_session() as db:
        uid = PartsService.create(db, {"tt": "03", "ff": "05", "cc": "14", "ss": "02", "MPN": "DOC-1"}).dmtuid
        db.commit()
    client = app.test_client()
    client.get(f"/part/{uid}")
    for name, data in [("NDA datasheet.pdf", b"%PDF-1.4 secret"), ("design.zip", b"PK\x03\x04zip")]:
        result = post(client, f"/part/{uid}/documents",
                      {"doc_type": "Datasheet", "file": (io.BytesIO(data), name)})
        assert result.status_code == 302 and result.location.endswith(f"/part/{uid}")
    with get_session() as db:
        docs = {d.filename: d for d in db.query(PartDocument).all()}
        pdf, archive = docs["NDA datasheet.pdf"], docs["design.zip"]
    page = client.get(f"/part/{uid}").get_data(as_text=True)
    assert "NDA datasheet.pdf" in page and "design.zip" in page

    response = client.get(f"/part/{uid}/documents/{pdf.id}")
    assert response.mimetype == "application/pdf" and response.data == b"%PDF-1.4 secret"
    assert response.headers["Content-Disposition"].startswith("inline")
    response = client.get(f"/part/{uid}/documents/{archive.id}")
    assert response.mimetype == "application/octet-stream" and response.data == b"PK\x03\x04zip"
    assert response.headers["Content-Disposition"].startswith("attachment")
    assert client.get(f"/part/OTHER/documents/{pdf.id}").status_code == 404

    stored = tmp_path / "docs" / uid / pdf.stored_name
    assert stored.is_file()
    post(client, f"/part/{uid}/documents/{pdf.id}/delete", {})
    assert not stored.is_file()
    assert client.get(f"/part/{uid}/documents/{pdf.id}").status_code == 404

    result = post(client, f"/part/{uid}/documents", {"doc_type": "", "file": (io.BytesIO(b"x"), "a.pdf")})
    assert "Enter a document type" in client.get(result.location).get_data(as_text=True)
    assert len(list((tmp_path / "docs" / uid).iterdir())) == 1

    assert post(client, f"/part/{uid}/delete", {}).status_code == 302
    assert not (tmp_path / "docs" / uid).exists()
    with get_session() as db:
        assert db.query(PartDocument).count() == 0
