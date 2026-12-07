from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient


def make_artist(client: TestClient, admin: dict[str, str], handle: str = "mira-ko") -> dict:
    response = client.post(
        "/v1/artists",
        json={
            "handle": handle,
            "display_name": "Mira Ko",
            "country": "DE",
            "payout_currency": "EUR",
        },
        headers=admin,
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_listing(client: TestClient, admin: dict[str, str], artist_id: str, **body) -> dict:
    payload = {"kind": "OPEN_PRINT", "title": "Harbour at dusk", "prices": {"EUR": 4500}}
    payload.update(body)
    response = client.post(f"/v1/artists/{artist_id}/listings", json=payload, headers=admin)
    assert response.status_code == 201, response.text
    return response.json()


class TestHealth:
    def test_reports_db_and_redis(self, client: TestClient):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "db": "ok", "redis": "ok"}


class TestArtists:
    def test_create_and_fetch(self, client, admin):
        artist = make_artist(client, admin)
        assert artist["commission_bps"] == 2500
        assert client.get(f"/v1/artists/{artist['id']}").json()["handle"] == "mira-ko"
        assert client.get("/v1/artists", params={"handle": "MIRA-KO"}).json()["id"] == artist["id"]

    def test_requires_admin_key(self, client):
        response = client.post(
            "/v1/artists",
            json={"handle": "anon", "display_name": "A", "country": "US", "payout_currency": "USD"},
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"

    def test_duplicate_handle_conflicts(self, client, admin):
        make_artist(client, admin)
        response = client.post(
            "/v1/artists",
            json={
                "handle": "mira-ko",
                "display_name": "Someone else",
                "country": "FR",
                "payout_currency": "EUR",
            },
            headers=admin,
        )
        assert response.status_code == 409

    def test_unknown_artist(self, client):
        assert client.get(f"/v1/artists/{uuid.uuid4()}").status_code == 404


class TestListings:
    def test_stock_model_per_kind(self, client, admin):
        artist = make_artist(client, admin)
        original = make_listing(client, admin, artist["id"], kind="ORIGINAL", prices={"EUR": 90000})
        edition = make_listing(client, admin, artist["id"], kind="EDITION", edition_size=50)
        open_print = make_listing(client, admin, artist["id"])

        assert original["availability"] == {"unlimited": False, "stock_total": 1, "available": 1}
        assert original["tax_category"] == "ART_ORIGINAL"
        assert original["shipping_class"] == "CRATE"
        assert edition["availability"]["available"] == 50
        assert open_print["availability"]["unlimited"] is True
        assert open_print["status"] == "DRAFT"

    @pytest.mark.parametrize(
        ("body", "fragment"),
        [
            ({"kind": "EDITION"}, "edition_size"),
            ({"kind": "ORIGINAL", "edition_size": 5}, "only valid for EDITION"),
        ],
    )
    def test_invalid_stock_settings(self, client, admin, body, fragment):
        artist = make_artist(client, admin)
        payload = {"title": "x", "prices": {"EUR": 100}, **body}
        response = client.post(
            f"/v1/artists/{artist['id']}/listings", json=payload, headers=admin
        )
        assert response.status_code == 422
        assert fragment in response.json()["error"]["message"]

    def test_unsupported_currency_is_rejected(self, client, admin):
        artist = make_artist(client, admin)
        response = client.post(
            f"/v1/artists/{artist['id']}/listings",
            json={"kind": "OPEN_PRINT", "title": "x", "prices": {"SEK": 100}},
            headers=admin,
        )
        assert response.status_code == 422

    def test_publish_requires_a_price(self, client, admin):
        artist = make_artist(client, admin)
        listing = make_listing(client, admin, artist["id"], prices={})
        response = client.patch(
            f"/v1/listings/{listing['id']}",
            json={"status": "ACTIVE"},
            headers={**admin, "If-Match": f'"{listing["version"]}"'},
        )
        assert response.status_code == 422
        assert "at least one price" in response.json()["error"]["message"]

    def test_update_uses_optimistic_concurrency(self, client, admin):
        artist = make_artist(client, admin)
        listing = make_listing(client, admin, artist["id"])
        url = f"/v1/listings/{listing['id']}"

        assert client.patch(url, json={"title": "No header"}, headers=admin).status_code == 428

        first = client.patch(
            url,
            json={"prices": {"EUR": 5200, "USD": 5900}, "status": "ACTIVE"},
            headers={**admin, "If-Match": '"1"'},
        )
        assert first.status_code == 200, first.text
        assert first.json()["prices"] == {"EUR": 5200, "USD": 5900}
        assert first.json()["version"] == 2
        assert first.headers["ETag"] == '"2"'

        stale = client.patch(url, json={"title": "Stale"}, headers={**admin, "If-Match": '"1"'})
        assert stale.status_code == 412
        assert client.get(url).json()["title"] == "Harbour at dusk"

    def test_price_removal(self, client, admin):
        artist = make_artist(client, admin)
        listing = make_listing(client, admin, artist["id"], prices={"EUR": 4500, "GBP": 3900})
        response = client.patch(
            f"/v1/listings/{listing['id']}",
            json={"prices": {"GBP": 4100}},
            headers={**admin, "If-Match": '"1"'},
        )
        assert response.json()["prices"] == {"GBP": 4100}

    def test_archived_listing_is_frozen(self, client, admin):
        artist = make_artist(client, admin)
        listing = make_listing(client, admin, artist["id"])
        url = f"/v1/listings/{listing['id']}"
        archived = client.patch(
            url, json={"status": "ARCHIVED"}, headers={**admin, "If-Match": '"1"'}
        )
        assert archived.status_code == 200
        response = client.patch(url, json={"title": "Again"}, headers={**admin, "If-Match": '"2"'})
        assert response.status_code == 422

    def test_keyset_pagination_returns_every_listing_once(self, client, admin):
        artist = make_artist(client, admin)
        created = {
            make_listing(client, admin, artist["id"], title=f"Print {i}")["id"] for i in range(7)
        }

        seen: list[str] = []
        cursor = None
        while True:
            params = {"artist_id": artist["id"], "limit": 3}
            if cursor:
                params["cursor"] = cursor
            page = client.get("/v1/listings", params=params).json()
            seen += [item["id"] for item in page["items"]]
            cursor = page["next_cursor"]
            if cursor is None:
                break
        assert len(seen) == len(set(seen)) == 7
        assert set(seen) == created

    def test_malformed_cursor(self, client):
        response = client.get("/v1/listings", params={"cursor": "not-a-cursor"})
        assert response.status_code == 422


class TestCouponsAndCustomers:
    def test_coupon_roundtrip(self, client, admin):
        response = client.post(
            "/v1/admin/coupons",
            json={"code": "spring15", "kind": "PERCENT", "percent": "15",
                  "max_discount": {"USD": 5000}},
            headers=admin,
        )
        assert response.status_code == 201, response.text
        fetched = client.get("/v1/admin/coupons/SPRING15", headers=admin).json()
        assert fetched["code"] == "SPRING15"
        assert fetched["max_discount"] == {"USD": 5000}

    def test_fixed_coupon_needs_amounts(self, client, admin):
        response = client.post(
            "/v1/admin/coupons", json={"code": "TENOFF", "kind": "FIXED"}, headers=admin
        )
        assert response.status_code == 422

    def test_customer_email_is_normalised_and_unique(self, client):
        body = {"email": "Ana@Example.com", "name": "Ana", "default_region": "US-NY"}
        assert client.post("/v1/customers", json=body).json()["email"] == "ana@example.com"
        assert client.post("/v1/customers", json=body).status_code == 409

    def test_customer_region_must_exist(self, client):
        body = {"email": "b@example.com", "name": "B", "default_region": "ATLANTIS"}
        assert client.post("/v1/customers", json=body).status_code == 422


def test_regions_endpoint(client):
    regions = {r["code"]: r for r in client.get("/v1/regions").json()}
    assert regions["JP"]["currency"] == "JPY"
    assert regions["US-CA"]["tax_inclusive"] is False
