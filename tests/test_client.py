"""Unit tests for the low-level SAPClient."""

from __future__ import annotations

import pytest
import requests_mock as req_mock

from sap_integrator.client import SAPClient
from sap_integrator.exceptions import SAPAuthError, SAPRequestError

BASE_URL = "https://sap.example.com"
MATERIAL_PATH = "sap/opu/odata/sap/MM_MATERIAL_SRV/MaterialSet"


@pytest.fixture()
def client() -> SAPClient:
    return SAPClient(base_url=BASE_URL, username="user", password="pass")


class TestGetRequest:
    def test_returns_parsed_json(self, client: SAPClient, requests_mock: req_mock.Mocker) -> None:
        requests_mock.get(
            f"{BASE_URL}/{MATERIAL_PATH}",
            json={"d": {"results": []}},
        )
        result = client.get(MATERIAL_PATH)
        assert result == {"d": {"results": []}}

    def test_raises_auth_error_on_401(
        self, client: SAPClient, requests_mock: req_mock.Mocker
    ) -> None:
        requests_mock.get(f"{BASE_URL}/{MATERIAL_PATH}", status_code=401)
        with pytest.raises(SAPAuthError):
            client.get(MATERIAL_PATH)

    def test_raises_auth_error_on_403(
        self, client: SAPClient, requests_mock: req_mock.Mocker
    ) -> None:
        requests_mock.get(f"{BASE_URL}/{MATERIAL_PATH}", status_code=403)
        with pytest.raises(SAPAuthError):
            client.get(MATERIAL_PATH)

    def test_raises_request_error_on_500(
        self, client: SAPClient, requests_mock: req_mock.Mocker
    ) -> None:
        # Disable retry adapter for this test to get immediate failure
        requests_mock.get(f"{BASE_URL}/{MATERIAL_PATH}", status_code=500)
        with pytest.raises(SAPRequestError):
            client.get(MATERIAL_PATH)

    def test_passes_query_params(
        self, client: SAPClient, requests_mock: req_mock.Mocker
    ) -> None:
        adapter = requests_mock.get(
            f"{BASE_URL}/{MATERIAL_PATH}",
            json={"d": {"results": []}},
        )
        client.get(MATERIAL_PATH, params={"$top": 10, "$format": "json"})
        assert adapter.last_request is not None
        # $top is URL-encoded as %24top in the request URL
        assert "top=10" in adapter.last_request.url


class TestPostRequest:
    def _register_csrf(self, requests_mock: req_mock.Mocker, service_path: str) -> None:
        requests_mock.get(
            f"{BASE_URL}/{service_path}",
            headers={"X-CSRF-Token": "test-token"},
            json={},
        )

    def test_sends_json_payload(
        self, client: SAPClient, requests_mock: req_mock.Mocker
    ) -> None:
        self._register_csrf(requests_mock, MATERIAL_PATH)
        post_adapter = requests_mock.post(
            f"{BASE_URL}/{MATERIAL_PATH}",
            json={"d": {"Matnr": "MAT-001"}},
            status_code=201,
        )
        result = client.post(MATERIAL_PATH, {"Matnr": "MAT-001"}, service_path=MATERIAL_PATH)
        assert result == {"d": {"Matnr": "MAT-001"}}
        assert post_adapter.last_request is not None
        assert post_adapter.last_request.headers["X-CSRF-Token"] == "test-token"

    def test_raises_auth_error_on_csrf_rejection(
        self, client: SAPClient, requests_mock: req_mock.Mocker
    ) -> None:
        self._register_csrf(requests_mock, MATERIAL_PATH)
        requests_mock.post(f"{BASE_URL}/{MATERIAL_PATH}", status_code=403)
        with pytest.raises(SAPAuthError):
            client.post(MATERIAL_PATH, {}, service_path=MATERIAL_PATH)

    def test_post_empty_response_returns_empty_dict(
        self, client: SAPClient, requests_mock: req_mock.Mocker
    ) -> None:
        self._register_csrf(requests_mock, MATERIAL_PATH)
        requests_mock.post(
            f"{BASE_URL}/{MATERIAL_PATH}",
            status_code=201,
            text="",
        )
        result = client.post(MATERIAL_PATH, {}, service_path=MATERIAL_PATH)
        assert result == {}


class TestCsrfToken:
    def test_csrf_token_is_cached(
        self, client: SAPClient, requests_mock: req_mock.Mocker
    ) -> None:
        csrf_adapter = requests_mock.get(
            f"{BASE_URL}/{MATERIAL_PATH}",
            [
                {"headers": {"X-CSRF-Token": "token-1"}, "json": {}},
                {"headers": {"X-CSRF-Token": "token-2"}, "json": {}},
            ],
        )
        requests_mock.post(
            f"{BASE_URL}/{MATERIAL_PATH}",
            json={},
            status_code=201,
        )
        client.post(MATERIAL_PATH, {}, service_path=MATERIAL_PATH)
        client.post(MATERIAL_PATH, {}, service_path=MATERIAL_PATH)
        # CSRF should only be fetched once
        assert csrf_adapter.call_count == 1

    def test_csrf_token_refreshed_after_invalidation(
        self, client: SAPClient, requests_mock: req_mock.Mocker
    ) -> None:
        requests_mock.get(
            f"{BASE_URL}/{MATERIAL_PATH}",
            headers={"X-CSRF-Token": "fresh-token"},
            json={},
        )
        requests_mock.post(f"{BASE_URL}/{MATERIAL_PATH}", json={}, status_code=201)
        client._csrf_token = None
        client.post(MATERIAL_PATH, {}, service_path=MATERIAL_PATH)
        assert client._csrf_token == "fresh-token"
