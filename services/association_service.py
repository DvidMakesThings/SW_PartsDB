"""
services.association_service - Associated products of a part.

A row links a part either to another existing part (crosslink, shown on both
parts) or to an external distributor URL.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from db.models import Part, PartAssociation

DMTUID_RE = re.compile(r"\bDMT-\d{11}\b", re.IGNORECASE)
MAX_NOTE = 200
KNOWN_DISTRIBUTORS = {
    "digikey": "DigiKey", "mouser": "Mouser", "lcsc": "LCSC", "farnell": "Farnell",
    "tme": "TME", "rs-online": "RS", "reichelt": "Reichelt", "conrad": "Conrad",
    "arrow": "Arrow", "newark": "Newark", "phoenixcontact": "Phoenix Contact",
}


def distributor_name(url: str) -> str:
    host = (urlparse(url).hostname or url).lower().removeprefix("www.")
    for key, name in KNOWN_DISTRIBUTORS.items():
        if key in host.split("."):
            return name
    return host


def _resolve(session: Session, target: str) -> tuple[Part | None, str]:
    """Return (part, "") for a DMT part, or (None, url) for an external link."""
    if target.lower().startswith(("http://", "https://")):
        parsed = urlparse(target)
        if not parsed.hostname:
            raise ValueError("The link is not a valid URL.")
        # A pasted DMTDB part page URL links the part itself.
        match = DMTUID_RE.search(parsed.path) if "/part/" in parsed.path else None
        if match:
            part = session.get(Part, match.group(0).upper())
            if part:
                return part, ""
        return None, target
    if DMTUID_RE.fullmatch(target):
        part = session.get(Part, target.upper())
        if not part:
            raise ValueError(f"Part {target.upper()} does not exist.")
        return part, ""
    matches = session.query(Part).filter(func.lower(Part.mpn) == target.lower()).limit(2).all()
    if len(matches) == 1:
        return matches[0], ""
    if matches:
        raise ValueError(f"Several parts have MPN {target}; enter the DMTUID instead.")
    raise ValueError(f"No part with DMTUID or MPN '{target}'. "
                     "Enter an existing DMTUID/MPN or a distributor URL (https://...).")


def add(session: Session, dmtuid: str, target: str, note: str = "") -> PartAssociation:
    target, note = (target or "").strip(), (note or "").strip()
    if not session.get(Part, dmtuid):
        raise ValueError(f"Part {dmtuid} does not exist.")
    if not target:
        raise ValueError("Enter a DMTUID, MPN or distributor URL.")
    if len(note) > MAX_NOTE:
        raise ValueError(f"The note is limited to {MAX_NOTE} characters.")
    part, url = _resolve(session, target)
    query = session.query(PartAssociation)
    if part:
        if part.dmtuid == dmtuid:
            raise ValueError("A part cannot be associated with itself.")
        exists = query.filter(or_(
            (PartAssociation.dmtuid == dmtuid) & (PartAssociation.associated_dmtuid == part.dmtuid),
            (PartAssociation.dmtuid == part.dmtuid) & (PartAssociation.associated_dmtuid == dmtuid),
        )).first()
    else:
        exists = query.filter_by(dmtuid=dmtuid, url=url).first()
    if exists:
        raise ValueError("This product is already associated.")
    row = PartAssociation(dmtuid=dmtuid, associated_dmtuid=part.dmtuid if part else None,
                          url=url, note=note)
    session.add(row)
    session.flush()
    return row


def remove(session: Session, dmtuid: str, association_id: int) -> None:
    """Remove a link from either side; a crosslink disappears from both parts."""
    row = session.get(PartAssociation, association_id)
    if not row or dmtuid not in (row.dmtuid, row.associated_dmtuid):
        raise ValueError("This association no longer exists.")
    session.delete(row)
    session.flush()


def for_part(session: Session, dmtuid: str) -> list[dict]:
    rows = session.query(PartAssociation).filter(or_(
        PartAssociation.dmtuid == dmtuid, PartAssociation.associated_dmtuid == dmtuid,
    )).order_by(PartAssociation.id).all()
    result = []
    for row in rows:
        if row.url:
            result.append({"id": row.id, "kind": "url", "url": row.url, "note": row.note,
                           "name": distributor_name(row.url), "part": None, "reverse": False})
        else:
            reverse = row.associated_dmtuid == dmtuid
            other = row.part if reverse else row.associated_part
            result.append({"id": row.id, "kind": "part", "url": "", "note": row.note,
                           "name": other.dmtuid, "part": other, "reverse": reverse})
    # DMT parts first, then external links.
    return sorted(result, key=lambda item: item["kind"] != "part")
