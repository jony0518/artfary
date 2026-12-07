"""Coupons and customers."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from artfary.api.deps import AdminDep, SessionDep
from artfary.api.schemas import CouponCreate, CouponOut, CustomerCreate, CustomerOut
from artfary.services import catalog

router = APIRouter(prefix="/v1")


@router.post("/admin/coupons", response_model=CouponOut, status_code=status.HTTP_201_CREATED)
def create_coupon(body: CouponCreate, session: SessionDep, _admin: AdminDep) -> CouponOut:
    row = catalog.create_coupon(session, **body.model_dump())
    session.refresh(row)
    return CouponOut.model_validate(row)


@router.get("/admin/coupons/{code}", response_model=CouponOut)
def get_coupon(code: str, session: SessionDep, _admin: AdminDep) -> CouponOut:
    return CouponOut.model_validate(catalog.get_coupon(session, code))


@router.post("/customers", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(body: CustomerCreate, session: SessionDep) -> CustomerOut:
    customer = catalog.create_customer(session, **body.model_dump())
    session.refresh(customer)
    return CustomerOut.model_validate(customer)


@router.get("/customers/{customer_id}", response_model=CustomerOut)
def get_customer(customer_id: uuid.UUID, session: SessionDep, _admin: AdminDep) -> CustomerOut:
    return CustomerOut.model_validate(catalog.get_customer(session, customer_id))
