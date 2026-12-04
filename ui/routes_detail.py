"""
ui.routes_detail - Part detail view.
"""

import json
import secrets
from flask import (abort, flash, redirect, render_template, request, send_file,
                   session as browser_session, url_for)
from sqlalchemy.exc import IntegrityError, OperationalError

from ui import ui_bp
from db import get_session
from db.models import Part, PartDocument, PartImage, BoardDesign, DesignProject, PhysicalUnit, LibraryEntry, AssemblyDefinition
from services.parts_service import PartsService
from services import association_service, document_service, usage_service
from services.inventory_service import summary as inventory_summary
from services.design_service import serial_enabled
from services.supply_chain_service import get_pricing
from schema.loader import domain_name, family_name
from schema.templates import get_fields


def parse_distributors(distributor_field: str) -> list:
    """
    Parse the distributor field which can be:
    - Empty/null → []
    - Single URL string (legacy) → []  (handled in template)
    - JSON array of {name, url} objects → list
    """
    if not distributor_field:
        return []
    try:
        data = json.loads(distributor_field)
        if isinstance(data, list):
            return data
        return []
    except (json.JSONDecodeError, TypeError):
        # Not JSON, it's a legacy single URL
        return []


@ui_bp.route("/part/<dmtuid>")
def part_detail(dmtuid: str):
    session = get_session()
    try:
        part = PartsService.get(session, dmtuid)
        if not part:
            abort(404)
        template = get_fields(part.tt, part.ff)
        pricing_data = get_pricing(session, dmtuid)
        images = session.query(PartImage).filter(
            PartImage.dmtuid == dmtuid
        ).order_by(PartImage.position).all()
        return render_template(
            "detail.html",
            part=part,
            template=template,
            domain_name=domain_name,
            family_name=family_name,
            parse_distributors=parse_distributors,
            pricing_data=pricing_data,
            images=images,
            design_boards=session.query(BoardDesign).filter_by(part_id=part.dmtuid).all(),
            serial_units=session.query(PhysicalUnit).filter_by(part_id=part.dmtuid).filter(
                PhysicalUnit.archived.is_(False)).order_by(PhysicalUnit.serial_key).limit(50).all(),
            serial_tracking=serial_enabled(session, part),
            serial_counts={state: session.query(PhysicalUnit).filter_by(part_id=part.dmtuid, status=state, archived=False).count()
                           for state in ("active", "in-test", "faulty", "repaired", "retired", "waste")},
            library_entries=session.query(LibraryEntry).filter_by(part_id=part.dmtuid).all(),
            inventory=inventory_summary(session, part.dmtuid),
            associations=association_service.for_part(session, part.dmtuid),
            documents=document_service.for_part(session, part.dmtuid),
            usages=usage_service.for_part(session, part.dmtuid),
            usage_projects=session.query(DesignProject).filter_by(archived=False).order_by(DesignProject.name).all(),
            document_types=document_service.DOC_TYPES,
            used_assemblies=[a for a in session.query(AssemblyDefinition).all()
                             if any(line.get("part_id") == part.dmtuid for line in json.loads(a.lines_json))],
        )
    finally:
        session.close()


def _change_part(dmtuid: str, change):
    """CSRF-checked POST; change(session, created, obsolete) returns the flash message.
    Files in `created` are removed if saving fails, files in `obsolete` after success."""
    expected = browser_session.get("engineering_csrf")
    if not expected or not secrets.compare_digest(expected.encode(), request.form.get("csrf", "").encode()):
        abort(400, description="Form expired. Reload the page and try again.")
    created, obsolete = [], []
    session = get_session()
    try:
        if not PartsService.get(session, dmtuid):
            abort(404)
        message = change(session, created, obsolete)
        session.commit()
        flash(message, "success")
        for path in obsolete:
            path.unlink(missing_ok=True)
    except (ValueError, IntegrityError, OperationalError) as exc:
        session.rollback()
        for path in created:
            path.unlink(missing_ok=True)
        flash(str(exc) if isinstance(exc, ValueError)
              else "The change could not be saved. Reload and try again.", "danger")
    finally:
        session.close()
    return redirect(url_for("ui.part_detail", dmtuid=dmtuid))


@ui_bp.route("/part/<dmtuid>/associations", methods=["POST"])
def part_association_add(dmtuid: str):
    def change(session, created, obsolete):
        row = association_service.add(session, dmtuid, request.form.get("target", ""),
                                      request.form.get("note", ""))
        return f"Associated {row.associated_dmtuid or association_service.distributor_name(row.url)}."
    return _change_part(dmtuid, change)


@ui_bp.route("/part/<dmtuid>/associations/<int:association_id>/delete", methods=["POST"])
def part_association_delete(dmtuid: str, association_id: int):
    def change(session, created, obsolete):
        association_service.remove(session, dmtuid, association_id)
        return "Association removed."
    return _change_part(dmtuid, change)


@ui_bp.route("/part/<dmtuid>/documents", methods=["POST"])
def part_document_add(dmtuid: str):
    def change(session, created, obsolete):
        doc, path = document_service.add(session, dmtuid, request.form.get("doc_type", ""),
                                         request.files.get("file"))
        created.append(path)
        return f"Uploaded {doc.filename}."
    return _change_part(dmtuid, change)


@ui_bp.route("/part/<dmtuid>/documents/<int:document_id>/delete", methods=["POST"])
def part_document_delete(dmtuid: str, document_id: int):
    def change(session, created, obsolete):
        obsolete.append(document_service.remove(session, dmtuid, document_id))
        return "Document removed."
    return _change_part(dmtuid, change)


@ui_bp.route("/part/<dmtuid>/documents/<int:document_id>")
def part_document(dmtuid: str, document_id: int):
    session = get_session()
    try:
        doc = session.get(PartDocument, document_id)
        if not doc or doc.dmtuid != dmtuid:
            abort(404)
        path = document_service.file_path(doc)
        if not path.is_file():
            abort(404)
        # Only PDFs open in the browser; everything else is a plain download.
        inline = document_service.is_pdf(doc)
        response = send_file(path, mimetype="application/pdf" if inline else "application/octet-stream",
                             as_attachment=not inline, download_name=doc.filename, conditional=True)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
    finally:
        session.close()


@ui_bp.route("/part/<dmtuid>/usage", methods=["POST"])
def part_usage_add(dmtuid: str):
    def change(session, created, obsolete):
        usage_service.record(session, dmtuid, request.form.get("amount"), request.form.get("project_id"),
                             request.form.get("_key", ""))
        return "Use recorded; stock updated."
    return _change_part(dmtuid, change)


@ui_bp.route("/part/<dmtuid>/usage/<int:movement_id>/undo", methods=["POST"])
def part_usage_undo(dmtuid: str, movement_id: int):
    def change(session, created, obsolete):
        usage_service.undo(session, dmtuid, movement_id, request.form.get("_key", ""))
        return "Use undone; stock returned."
    return _change_part(dmtuid, change)
