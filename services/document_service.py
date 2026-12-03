"""
services.document_service - Uploaded documentation files of a part.

Files are stored as PART_DOCUMENTS_DIR/<dmtuid>/<random name><ext>; the
original filename is kept in the database for downloads.
"""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

import config
from db.models import Part, PartDocument

MAX_TYPE = 100
MAX_FILENAME = 300
DOC_TYPES = ["Datasheet", "Reference manual", "Application note", "Errata", "User guide",
             "Design files", "Schematic", "CAD model", "Certificate", "Other"]


def file_path(doc: PartDocument) -> Path:
    return config.PART_DOCUMENTS_DIR / doc.dmtuid / doc.stored_name


def is_pdf(doc: PartDocument) -> bool:
    return doc.filename.lower().endswith(".pdf")


def add(session: Session, dmtuid: str, doc_type: str, upload) -> tuple[PartDocument, Path]:
    """Store the upload and add its row. Caller deletes the returned path if commit fails."""
    doc_type = (doc_type or "").strip()
    filename = Path((upload.filename or "").replace("\\", "/")).name.strip() if upload else ""
    if not session.get(Part, dmtuid):
        raise ValueError(f"Part {dmtuid} does not exist.")
    if not doc_type:
        raise ValueError("Enter a document type.")
    if len(doc_type) > MAX_TYPE:
        raise ValueError(f"The document type is limited to {MAX_TYPE} characters.")
    if not filename:
        raise ValueError("Choose a file to upload.")
    if len(filename) > MAX_FILENAME:
        raise ValueError(f"The filename is limited to {MAX_FILENAME} characters.")
    suffix = Path(filename).suffix.lower()
    stored_name = uuid.uuid4().hex + (suffix if suffix.isascii() and len(suffix) <= 10 else "")
    directory = config.PART_DOCUMENTS_DIR / dmtuid
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / stored_name
    upload.save(path)
    size = path.stat().st_size
    if size == 0:
        path.unlink(missing_ok=True)
        raise ValueError("The uploaded file is empty.")
    doc = PartDocument(dmtuid=dmtuid, doc_type=doc_type, filename=filename,
                       stored_name=stored_name, size=size)
    session.add(doc)
    session.flush()
    return doc, path


def remove(session: Session, dmtuid: str, document_id: int) -> Path:
    """Delete the row; caller removes the returned file after commit."""
    doc = session.get(PartDocument, document_id)
    if not doc or doc.dmtuid != dmtuid:
        raise ValueError("This document no longer exists.")
    path = file_path(doc)
    session.delete(doc)
    session.flush()
    return path


def for_part(session: Session, dmtuid: str) -> list[PartDocument]:
    return session.query(PartDocument).filter_by(dmtuid=dmtuid).order_by(
        PartDocument.doc_type, PartDocument.filename).all()


def remove_part_files(dmtuid: str) -> None:
    """Remove the stored files of a deleted part."""
    directory = config.PART_DOCUMENTS_DIR / dmtuid
    if directory.resolve().parent == config.PART_DOCUMENTS_DIR.resolve():
        shutil.rmtree(directory, ignore_errors=True)
