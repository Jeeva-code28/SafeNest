from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import check_child_access, get_accessible_child_ids, get_current_user
from app.core.database import get_db
from app.models import Contact, User
from app.schemas import ContactCreate, ContactResponse, ContactUpdate

router = APIRouter(prefix="/contacts", tags=["contacts"])


def _to_response(c: Contact) -> ContactResponse:
    return ContactResponse(
        id=c.id,
        child_id=c.child_id,
        name=c.name,
        relationship=c.relationship_label,
        phone=c.phone,
        phone_verified=bool(c.phone_verified),
        verified_at=c.verified_at,
        email=c.email,
        priority=c.priority,
        notify_on_warning=c.notify_on_warning,
        notify_on_emergency=c.notify_on_emergency,
        created_by=c.created_by,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


@router.get("", response_model=list[ContactResponse])
def list_contacts(
    child_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ContactResponse]:
    q = db.query(Contact)
    if child_id is not None:
        check_child_access(db, current_user, child_id)
        q = q.filter(Contact.child_id == child_id)
    else:
        allowed = get_accessible_child_ids(db, current_user)
        if allowed is not None:
            q = q.filter(Contact.child_id.in_(allowed)) if allowed else q.filter(False)
    return [_to_response(c) for c in q.order_by(Contact.priority.asc(), Contact.created_at.asc()).all()]


@router.post("", response_model=ContactResponse, status_code=status.HTTP_201_CREATED)
def create_contact(
    payload: ContactCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ContactResponse:
    check_child_access(db, current_user, payload.child_id)
    contact = Contact(
        child_id=payload.child_id,
        name=payload.name,
        relationship_label=payload.relationship,
        phone=payload.phone,
        email=payload.email,
        priority=payload.priority,
        notify_on_warning=payload.notify_on_warning,
        notify_on_emergency=payload.notify_on_emergency,
        created_by=current_user.id,
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return _to_response(contact)


@router.get("/{contact_id}", response_model=ContactResponse)
def get_contact(
    contact_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ContactResponse:
    contact = db.query(Contact).filter(Contact.id == contact_id).first()
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found.")
    check_child_access(db, current_user, contact.child_id)
    return _to_response(contact)


def _apply_contact_update(contact: Contact, payload: ContactUpdate, db: Session) -> ContactResponse:
    data = payload.model_dump(exclude_unset=True)
    if "relationship" in data:
        contact.relationship_label = data.pop("relationship")
    for k, v in data.items():
        setattr(contact, k, v)
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return _to_response(contact)


@router.put("/{contact_id}", response_model=ContactResponse)
def replace_contact(
    contact_id: str,
    payload: ContactUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ContactResponse:
    contact = db.query(Contact).filter(Contact.id == contact_id).first()
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found.")
    check_child_access(db, current_user, contact.child_id)
    return _apply_contact_update(contact, payload, db)


@router.patch("/{contact_id}", response_model=ContactResponse)
def update_contact(
    contact_id: str,
    payload: ContactUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ContactResponse:
    contact = db.query(Contact).filter(Contact.id == contact_id).first()
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found.")
    check_child_access(db, current_user, contact.child_id)
    return _apply_contact_update(contact, payload, db)


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(
    contact_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    contact = db.query(Contact).filter(Contact.id == contact_id).first()
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found.")
    check_child_access(db, current_user, contact.child_id)
    db.delete(contact)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
