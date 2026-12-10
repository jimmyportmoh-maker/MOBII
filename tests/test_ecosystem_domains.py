from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.models import User
from app.security import current_user
from app.ecosystem_domains import router


def make_client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    db = Session()
    first = User(email="one@example.test", name="One", password_hash="x", role="customer", status="active")
    second = User(email="two@example.test", name="Two", password_hash="x", role="customer", status="active")
    db.add_all([first, second])
    db.commit()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: first
    return TestClient(app), db, first, second, app


def test_tenant_creation_and_member_scoped_shipment_access():
    client, db, owner, other, app = make_client()
    tenant = client.post("/api/ecosystem/tenants", json={"name": "Example Org", "slug": "example-org"})
    assert tenant.status_code == 201
    tenant_id = tenant.json()["id"]
    created = client.post(f"/api/ecosystem/tenants/{tenant_id}/shipments",
                          json={"reference": "ORDER-1", "carrier": "Demo Carrier", "tracking_code": "TRACK-1"})
    assert created.status_code == 201
    app.dependency_overrides[current_user] = lambda: other
    denied = client.get(f"/api/ecosystem/tenants/{tenant_id}/shipments")
    assert denied.status_code == 403
    db.close()


def test_health_partner_must_be_approved_before_travel_offer():
    client, db, owner, _, _ = make_client()
    tenant = client.post("/api/ecosystem/tenants", json={"name": "Travel Org", "slug": "travel-org"}).json()
    partner = client.post(f"/api/ecosystem/tenants/{tenant['id']}/partners",
                          json={"category": "airline", "name": "Demo Airline"}).json()
    rejected = client.post(f"/api/ecosystem/tenants/{tenant['id']}/travel-offers",
                           json={"partner_id": partner["id"], "offer_type": "flight", "title": "Nairobi to Mombasa"})
    assert rejected.status_code == 400
    db.close()
