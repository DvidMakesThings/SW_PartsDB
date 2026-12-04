import io
import json

from db import get_session
from db.models import AssemblyDefinition, DesignArtifact, DesignRelease
from services.parts_service import PartsService
from tests.test_designs import app, post, zip_bytes

JLC_BOM = (b'Comment,Designator,Footprint,LCSC,Quantity\n'
           b'100K 1%,R2,R_0402_1005Metric,C25741,1\n'
           b'1074,BAT1,BAT_1074,C964752,1\n'
           b'12pF 50V,"C7,C8",C_0402_1005Metric,C1547,2\n')


def test_one_form_creates_version_reads_bom_and_adds_versions(app):
    with get_session() as db:
        resistor = PartsService.create(db, {"tt": "01", "ff": "02", "cc": "01", "ss": "01", "MPN": "RC0402-100K"})
        resistor.kicad_libref = "C25741"
        holder = PartsService.create(db, {"tt": "27", "ff": "04", "cc": "01", "ss": "02", "MPN": "1074"})
        db.commit()
        resistor, holder = resistor.dmtuid, holder.dmtuid
    client = app.test_client()
    client.get("/designs")
    # No role fields: roles come from the filenames.
    result = post(client, "/designs", {
        "document_id": "DMT-HW-CHTR-SCH-V200", "name": "Christmas Tree",
        "files": [(io.BytesIO(JLC_BOM), "BOM-DMT-HW-CHTR-PBOM-V200.csv"),
                  (io.BytesIO(zip_bytes()), "GERBER-DMT-HW-CHTR-PBOM-V200.zip")]})
    assert result.status_code == 303
    release_url = result.location
    page = client.get(release_url).get_data(as_text=True)
    assert "DMT-HW-CHTR-PBOM-V200" in page and "100K 1%" in page and "C25741" in page
    with get_session() as db:
        release = db.query(DesignRelease).one()
        assert (release.revision, release.board.code, release.board.project.code) == ("V200", "01", "CHTR")
        assert {a.filename: a.role for a in db.query(DesignArtifact)} == {
            "BOM-DMT-HW-CHTR-PBOM-V200.csv": "bom", "GERBER-DMT-HW-CHTR-PBOM-V200.zip": "manufacturing"}
        lines = json.loads(db.query(AssemblyDefinition).one().lines_json)
    assert [l["part_id"] for l in lines] == [resistor, holder, ""]
    assert {l["source"] for l in lines} == {"external"}

    # Unmatched lines can be linked by MPN; the same DOCUMENT_ID adds files to the version.
    form = {"action": "bom_map", "part_0": resistor, "part_1": holder, "part_2": "C1547"}
    assert post(client, release_url, form).status_code == 400
    form["part_2"] = "1074"
    assert post(client, release_url, form).status_code == 303
    result = post(client, "/designs", {"document_id": "DMT-HW-CHTR-PBOM-V200",
                                       "files": [(io.BytesIO(b"%PDF-1.4"), "DMT-HW-CHTR-SCH-V200.pdf")],
                                       "role_0": "notes"})
    assert result.location == release_url
    result = post(client, "/designs", {"document_id": "DMT-HW-CHTR-PBOM-V210"})
    assert result.status_code == 303 and result.location != release_url
    with get_session() as db:
        assert db.query(DesignArtifact).filter_by(filename="DMT-HW-CHTR-SCH-V200.pdf").one().role == "notes"
        assert sorted(r.revision for r in db.query(DesignRelease)) == ["V200", "V210"]
    assert b"project name" in post(client, "/designs", {"document_id": "DMT-HW-NEWP-PBOM-V100"}).data


def test_serial_labels_continue_numbering_and_keep_project_digits(app):
    from services.serial_label_service import computed_code
    client = app.test_client()
    client.get("/designs")
    post(client, "/designs", {"document_id": "DMT-HW-CHTR-PBOM-V200", "name": "Christmas Tree"})
    post(client, "/designs", {"document_id": "DMT-HW-CHTR-PBOM-V210"})
    post(client, "/designs", {"document_id": "DMT-HW-SMLL-PBOM-V100", "name": "Small"})
    code = computed_code("DMT-HW-CHTR-PBOM-V200")
    page = client.get("/labels/serials?release_id=1&digits=8&count=10").get_data(as_text=True)
    assert f"SN{code}0001" in page and f"SN{code}0010" in page

    first = post(client, "/labels/serials/batches", {"release_id": "1", "digits": "8", "count": "10", "cut": "1"})
    printed = client.get(first.json["print_url"]).get_data(as_text=True)
    assert printed.count("<svg") == 1 and f"SN{code}0010" in printed and "size: 76mm 50mm" in printed
    second = post(client, "/labels/serials/batches", {"release_id": "1", "digits": "8", "count": "12"})
    printed = client.get(second.json["print_url"]).get_data(as_text=True)
    assert printed.count("<svg") == 2 and f"SN{code}0011" in printed and f"SN{code}0022" in printed

    # The project keeps 8 digits for its other versions, even if 6 is requested.
    other = post(client, "/labels/serials/batches", {"release_id": "2", "digits": "6", "count": "1"})
    assert len(client.get(other.json["print_url"]).get_data(as_text=True).split("SN")[1].split("<")[0]) == 8
    assert post(client, "/labels/serials/batches", {"release_id": "3", "digits": "6", "count": "100"}).status_code == 400
    assert post(client, "/labels/serials/batches", {"release_id": "3", "digits": "6", "count": "99"}).status_code == 200


def test_serial_design_code_collision_uses_next_free_code(app):
    from services import serial_label_service as serials
    from services.design_service import open_design
    with get_session() as db:
        first = open_design(db, "DMT-HW-AAAA-PBOM-V100", "A")
        second = open_design(db, "DMT-HW-BBBB-PBOM-V100", "B")
        db.add(serials.SerialLabelBatch(release_id=first.id, digits=8, first_number=1, count=1,
                                        design_code=serials.computed_code("DMT-HW-BBBB-PBOM-V100")))
        db.flush()
        info = serials.series(db, second)
        expected = f"{(int(serials.computed_code('DMT-HW-BBBB-PBOM-V100')) + 1) % 10000:04d}"
        assert info["collision"] and info["design_code"] == expected
        assert serials.create_batch(db, second.id, 8, 1).design_code == expected


def test_register_printed_serial_on_draft_version(app):
    from db.models import PhysicalUnit
    from services.serial_label_service import computed_code
    client = app.test_client()
    client.get("/designs")
    post(client, "/designs", {"document_id": "DMT-HW-CHTR-PBOM-V200", "name": "Christmas Tree"})
    post(client, "/labels/serials/batches", {"release_id": "1", "digits": "8", "count": "2"})
    serial = f"SN{computed_code('DMT-HW-CHTR-PBOM-V200')}0001"
    assert serial in client.get("/prototypes").get_data(as_text=True)
    unit = post(client, "/prototypes", {"release_id": "1", "serial": serial, "stage": "prototype", "location": "BX11-PROTO"})
    assert unit.status_code == 303
    page = client.get(unit.location).get_data(as_text=True)
    assert "DMT-HW-CHTR-PBOM-V200" in page and "BX11-PROTO" in page
    with get_session() as db:
        stored = db.query(PhysicalUnit).one()
        assert (stored.release_id, stored.historical) == (1, True)
    listing = client.get("/prototypes").get_data(as_text=True)
    assert f'"{serial}"' not in listing.split('id="printedData">')[1] and serial[:-1] + "2" in listing


def test_dmt_file_names_and_complete_version():
    from services.design_service import guess_role, missing_roles
    names = {"DMT-HW-CHTR-SCH-V200.pdf": "schematic_pdf", "DMT-HW-CHTR-PCB-V200.pdf": "pcb",
             "GERBER-DMT-HW-CHTR-PBOM-V200.zip": "manufacturing", "BOM-DMT-HW-CHTR-PBOM-V200.csv": "bom",
             "CPL-DMT-HW-CHTR-PBOM-V200.csv": "placement", "Christmas Tree_DMT-HW-CHTR-MF-V200.pdf": "manufacturing_doc",
             "DMT-HW-CHTR-PBOM-V200.zip": "source_snapshot"}
    assert {name: guess_role(name) for name in names} == names
    assert missing_roles(set(names.values())) == []
    assert missing_roles({"submitted_manufacturing", "bom", "placement"}) == ["schematic_pdf", "pcb", "manufacturing_doc"]
    from types import SimpleNamespace
    from services.design_service import present_roles
    project_zip = SimpleNamespace(role="source_snapshot", filename="project.zip", archive_manifest='[{"name": "Board_v200.kicad_pcb", "size": 1}]')
    assert "pcb" in present_roles([project_zip])


def test_draft_files_can_change_role_or_be_removed_published_cannot(app):
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    client = app.test_client()
    client.get("/designs")
    release = post(client, "/designs", {"document_id": "DMT-HW-CHTR-PBOM-V200", "name": "Christmas Tree", "notes": "v2",
        "files": [(io.BytesIO(b"%PDF-1.4"), "Christmas Tree_DMT-HW-CHTR-MF-V200.pdf"),
                  (io.BytesIO(JLC_BOM), "BOM-DMT-HW-CHTR-PBOM-V200.csv")], "role_0": "manufacturing",
        "desc_0": "Assembly drawing", "desc_1": "BOM for JLC"}).location
    page = client.get(release).get_data(as_text=True)
    assert "Assembly drawing" in page and "BOM for JLC" in page
    with get_session() as db:
        mf, bom = (db.query(DesignArtifact).filter_by(filename=n).one().id for n in
                   ("Christmas Tree_DMT-HW-CHTR-MF-V200.pdf", "BOM-DMT-HW-CHTR-PBOM-V200.csv"))
    assert post(client, release, {"action": "artifact_role", "artifact_id": str(mf), "role": "manufacturing_doc"}).status_code == 303
    assert post(client, release, {"action": "artifact_remove", "artifact_id": str(bom)}).status_code == 303
    with get_session() as db:
        assert db.get(DesignArtifact, mf).role == "manufacturing_doc"
        assert db.get(DesignArtifact, bom) is None and db.query(AssemblyDefinition).count() == 0
    assert post(client, release, {"action": "publish", "missing_reason": "Test version"}).status_code == 303
    assert post(client, release, {"action": "artifact_remove", "artifact_id": str(mf)}).status_code == 400
    with get_session() as db:
        for statement in ["UPDATE design_artifacts SET role='notes'", "DELETE FROM design_artifacts"]:
            with pytest.raises(IntegrityError):
                db.execute(text(statement))
            db.rollback()


def test_project_zip_alone_completes_version_and_provides_bom(app):
    import zipfile
    from services.design_service import missing_roles, present_roles
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        for name, data in {"Board_v200.kicad_pro": b"{}", "Board_v200.kicad_sch": b"(kicad_sch)",
                           "Board_v200.kicad_pcb": b"(kicad_pcb)", "Doc/DMT-HW-CHTR-SCH-V200.pdf": b"%PDF",
                           "Fabrication/GERBER-DMT-HW-CHTR-PBOM-V200.zip": b"PK",
                           "Fabrication/BOM-DMT-HW-CHTR-PBOM-V200.csv": JLC_BOM,
                           "Fabrication/JLC/BOM_JLC-DMT-HW-CHTR-PBOM-V200.csv": b"broken",
                           "Fabrication/CPL-DMT-HW-CHTR-PBOM-V200.csv": b"Designator,Mid X\n",
                           "Fabrication/Christmas Tree_DMT-HW-CHTR-MF-V200.pdf": b"%PDF"}.items():
            z.writestr(name, data)
    client = app.test_client()
    client.get("/designs")
    release = post(client, "/designs", {"document_id": "DMT-HW-CHTR-PBOM-V200", "name": "Christmas Tree",
                                        "files": [(io.BytesIO(raw.getvalue()), "DMT-HW-CHTR-PBOM-V200.zip")]}).location
    page = client.get(release).get_data(as_text=True)
    assert "Missing</strong>" not in page and "Fabrication/BOM-DMT-HW-CHTR-PBOM-V200.csv" in page and "100K 1%" in page
    with get_session() as db:
        assert missing_roles(present_roles(db.query(DesignArtifact).all())) == []
        assert len(json.loads(db.query(AssemblyDefinition).one().lines_json)) == 3
    assert post(client, release, {"action": "bom_reread"}).status_code == 303


def test_zip_unpacked_size_limit(tmp_path, monkeypatch):
    import zipfile
    import pytest
    from services import design_service
    path = tmp_path / "project.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr("big.step", b"x" * 3000)
    monkeypatch.setattr(design_service, "ZIP_MAX_EXPANDED", 4000)
    assert design_service._inspect_zip(path)[0]["size"] == 3000
    monkeypatch.setattr(design_service, "ZIP_MAX_EXPANDED", 2000)
    with pytest.raises(ValueError, match="more than 1 GB"):
        design_service._inspect_zip(path)


def test_files_inside_zip_can_be_opened(app):
    import zipfile
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr("Doc/DMT-HW-CHTR-SCH-V200.pdf", b"%PDF-1.4 schematic")
        z.writestr("Fabrication/CPL-DMT-HW-CHTR-PBOM-V200.csv", b"Designator\n")
    client = app.test_client()
    client.get("/designs")
    release = post(client, "/designs", {"document_id": "DMT-HW-CHTR-PBOM-V200", "name": "Christmas Tree",
                                        "files": [(io.BytesIO(raw.getvalue()), "DMT-HW-CHTR-PBOM-V200.zip")]}).location
    page = client.get(release).get_data(as_text=True)
    link = "/designs/artifacts/1/entry?name=Doc/DMT-HW-CHTR-SCH-V200.pdf"
    assert link in page
    pdf = client.get(link)
    assert pdf.mimetype == "application/pdf" and pdf.data == b"%PDF-1.4 schematic"
    assert pdf.headers["Content-Disposition"].startswith("inline")
    csv = client.get("/designs/artifacts/1/entry?name=Fabrication/CPL-DMT-HW-CHTR-PBOM-V200.csv")
    assert csv.headers["Content-Disposition"].startswith("attachment") and csv.data == b"Designator\n"
    assert client.get("/designs/artifacts/1/entry?name=../secret.pdf").status_code == 404


def test_board_pdf_is_pcb_and_named_schematic_comes_first():
    import json
    from types import SimpleNamespace
    from services.design_service import version_contents
    names = ["Doc/PDNode-Mini_100_Board.pdf", "Doc/PDNode-Mini_100_Schematic.pdf", "Doc/Notes.pdf"]
    project = SimpleNamespace(role="source_snapshot", filename="p.zip", id=1,
                              archive_manifest=json.dumps([{"name": n, "size": 1} for n in names]))
    contents = version_contents([project])
    assert [x["entry"] for x in contents["schematic_pdf"]] == ["Doc/PDNode-Mini_100_Schematic.pdf", "Doc/Notes.pdf"]
    assert [x["entry"] for x in contents["pcb"]] == ["Doc/PDNode-Mini_100_Board.pdf"]


def test_event_with_several_photos_shows_thumbnails(app):
    from db.models import UnitEvent
    client = app.test_client()
    client.get("/designs")
    post(client, "/designs", {"document_id": "DMT-HW-CHTR-PBOM-V200", "name": "Christmas Tree"})
    unit = post(client, "/prototypes", {"release_id": "1", "serial": "SN00010001"}).location
    png = b"\\x89PNG\\r\\n\\x1a\\n" + b"0" * 20
    result = post(client, unit, {"action": "event", "kind": "repair", "title": "TP301 short repair",
        "files": [(io.BytesIO(png), "fault.png"), (io.BytesIO(png), "fixed.jpg"), (io.BytesIO(b"fw"), "app.uf2")]})
    assert result.status_code == 303
    with get_session() as db:
        event = db.query(UnitEvent).filter_by(title="TP301 short repair").one()
        assert sorted((a.filename, a.role) for a in event.artifacts) == [
            ("app.uf2", "firmware_binary"), ("fault.png", "board_preview"), ("fixed.jpg", "board_preview")]
        ids = [a.id for a in event.artifacts if a.filename != "app.uf2"]
    page = client.get(unit).get_data(as_text=True)
    for artifact_id in ids:
        assert f'<img src="/designs/artifacts/{artifact_id}/download?preview=1"' in page
    assert "app.uf2" in page
