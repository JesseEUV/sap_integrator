"""Unit tests for PDMClient."""

from __future__ import annotations

import pytest
import requests_mock as req_mock

from sap_integrator.exceptions import SAPNotFoundError, SAPValidationError
from sap_integrator.pdm import PDMClient
from sap_integrator.pdm.models import (
    BOMCreateRequest,
    BOMItem,
    MaterialCreateRequest,
    MaterialType,
    MaterialUpdateRequest,
    UnitOfMeasure,
)

BASE_URL = "https://sap.example.com"
MAT_SVC = "sap/opu/odata/sap/MM_MATERIAL_SRV"
BOM_SVC = "sap/opu/odata/sap/API_BILL_OF_MATERIAL_SRV"

# Reusable fixtures -------------------------------------------------------


@pytest.fixture()
def pdm() -> PDMClient:
    return PDMClient(base_url=BASE_URL, username="user", password="pass")


def _register_csrf(mock: req_mock.Mocker, service_path: str) -> None:
    mock.get(
        f"{BASE_URL}/{service_path}",
        headers={"X-CSRF-Token": "tok"},
        json={},
    )


MATERIAL_ODATA = {
    "Matnr": "FG-0001",
    "Mtart": "FERT",
    "Mbrsh": "M",
    "Maktx": "Finished good",
    "Spras": "EN",
    "Meins": "EA",
    "Brgew": "5.0",
    "Gewei": "KG",
}

BOM_ODATA = {
    "Stlnr": "00000001",
    "Matnr": "FG-0001",
    "Werks": "1000",
    "Stlan": "1",
    "Stlal": "01",
    "to_BillOfMaterialItem": {
        "results": [
            {
                "Posnr": "0010",
                "Idnrk": "COMP-001",
                "Menge": "2",
                "Meins": "EA",
                "Postp": "L",
            }
        ]
    },
}


# -------------------------------------------------------------------------
# Material master tests
# -------------------------------------------------------------------------


class TestGetMaterial:
    def test_returns_material(self, pdm: PDMClient, requests_mock: req_mock.Mocker) -> None:
        requests_mock.get(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet('FG-0001')",
            json={"d": MATERIAL_ODATA},
        )
        mat = pdm.get_material("fg-0001")  # lowercase input
        assert mat.material_number == "FG-0001"
        assert mat.material_type == "FERT"
        assert mat.weight == 5.0

    def test_raises_not_found_on_404(
        self, pdm: PDMClient, requests_mock: req_mock.Mocker
    ) -> None:
        requests_mock.get(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet('MISSING')",
            status_code=404,
        )
        with pytest.raises(SAPNotFoundError):
            pdm.get_material("MISSING")


class TestListMaterials:
    def test_returns_list(self, pdm: PDMClient, requests_mock: req_mock.Mocker) -> None:
        requests_mock.get(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet",
            json={"d": {"results": [MATERIAL_ODATA, MATERIAL_ODATA]}},
        )
        materials = pdm.list_materials(top=2)
        assert len(materials) == 2
        assert materials[0].material_number == "FG-0001"

    def test_filter_passed_as_query_param(
        self, pdm: PDMClient, requests_mock: req_mock.Mocker
    ) -> None:
        adapter = requests_mock.get(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet",
            json={"d": {"results": []}},
        )
        pdm.list_materials(filter_expr="Mtart eq 'FERT'")
        assert adapter.last_request is not None
        # $filter is URL-encoded as %24filter in the request URL
        assert "filter=" in adapter.last_request.url

    def test_empty_list(self, pdm: PDMClient, requests_mock: req_mock.Mocker) -> None:
        requests_mock.get(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet",
            json={"d": {"results": []}},
        )
        assert pdm.list_materials() == []


class TestCreateMaterial:
    def test_creates_and_returns_material(
        self, pdm: PDMClient, requests_mock: req_mock.Mocker
    ) -> None:
        _register_csrf(requests_mock, MAT_SVC)
        requests_mock.post(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet",
            json={"d": MATERIAL_ODATA},
            status_code=201,
        )
        req = MaterialCreateRequest(
            material_number="FG-0001",
            material_type=MaterialType.FINISHED,
            description="Finished good",
        )
        mat = pdm.create_material(req)
        assert mat.material_number == "FG-0001"

    def test_payload_includes_required_fields(
        self, pdm: PDMClient, requests_mock: req_mock.Mocker
    ) -> None:
        _register_csrf(requests_mock, MAT_SVC)
        post_adapter = requests_mock.post(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet",
            json={"d": MATERIAL_ODATA},
            status_code=201,
        )
        req = MaterialCreateRequest(
            material_number="FG-0001",
            material_type=MaterialType.FINISHED,
            description="Finished good",
            weight=5.0,
            weight_unit="KG",
        )
        pdm.create_material(req)
        sent = post_adapter.last_request.json()
        assert sent["Matnr"] == "FG-0001"
        assert sent["Mtart"] == "FERT"
        assert sent["Brgew"] == "5.0"


class TestUpdateMaterial:
    def test_patches_material(self, pdm: PDMClient, requests_mock: req_mock.Mocker) -> None:
        _register_csrf(requests_mock, MAT_SVC)
        patch_adapter = requests_mock.patch(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet('FG-0001')",
            status_code=204,
        )
        pdm.update_material("FG-0001", MaterialUpdateRequest(description="Updated"))
        assert patch_adapter.called
        sent = patch_adapter.last_request.json()
        assert sent["Maktx"] == "Updated"

    def test_empty_update_raises_validation_error(self, pdm: PDMClient) -> None:
        with pytest.raises(SAPValidationError):
            pdm.update_material("FG-0001", MaterialUpdateRequest())

    def test_not_found_raises_not_found_error(
        self, pdm: PDMClient, requests_mock: req_mock.Mocker
    ) -> None:
        _register_csrf(requests_mock, MAT_SVC)
        requests_mock.patch(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet('MISSING')",
            status_code=404,
        )
        with pytest.raises(SAPNotFoundError):
            pdm.update_material("MISSING", MaterialUpdateRequest(description="X"))


class TestDeleteMaterial:
    def test_deletes_material(self, pdm: PDMClient, requests_mock: req_mock.Mocker) -> None:
        _register_csrf(requests_mock, MAT_SVC)
        delete_adapter = requests_mock.delete(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet('FG-0001')",
            status_code=204,
        )
        pdm.delete_material("FG-0001")
        assert delete_adapter.called

    def test_not_found_raises_not_found_error(
        self, pdm: PDMClient, requests_mock: req_mock.Mocker
    ) -> None:
        _register_csrf(requests_mock, MAT_SVC)
        requests_mock.delete(
            f"{BASE_URL}/{MAT_SVC}/MaterialSet('MISSING')",
            status_code=404,
        )
        with pytest.raises(SAPNotFoundError):
            pdm.delete_material("MISSING")


# -------------------------------------------------------------------------
# BOM tests
# -------------------------------------------------------------------------


class TestGetBOM:
    def test_returns_bom_with_items(
        self, pdm: PDMClient, requests_mock: req_mock.Mocker
    ) -> None:
        requests_mock.get(
            f"{BASE_URL}/{BOM_SVC}/MaterialBOM",
            json={"d": {"results": [BOM_ODATA]}},
        )
        bom = pdm.get_bom("FG-0001", "1000")
        assert bom.bom_number == "00000001"
        assert bom.plant == "1000"
        assert len(bom.items) == 1
        assert bom.items[0].component == "COMP-001"
        assert bom.items[0].quantity == 2.0

    def test_raises_not_found_when_no_results(
        self, pdm: PDMClient, requests_mock: req_mock.Mocker
    ) -> None:
        requests_mock.get(
            f"{BASE_URL}/{BOM_SVC}/MaterialBOM",
            json={"d": {"results": []}},
        )
        with pytest.raises(SAPNotFoundError):
            pdm.get_bom("MISSING", "1000")


class TestCreateBOM:
    def test_creates_and_returns_bom(
        self, pdm: PDMClient, requests_mock: req_mock.Mocker
    ) -> None:
        _register_csrf(requests_mock, BOM_SVC)
        requests_mock.post(
            f"{BASE_URL}/{BOM_SVC}/MaterialBOM",
            json={"d": BOM_ODATA},
            status_code=201,
        )
        req = BOMCreateRequest(
            material_number="FG-0001",
            plant="1000",
            items=[
                BOMItem(
                    item_number="0010",
                    component="COMP-001",
                    quantity=2.0,
                    unit=UnitOfMeasure.EACH,
                )
            ],
        )
        bom = pdm.create_bom(req)
        assert bom.bom_number == "00000001"
        assert len(bom.items) == 1

    def test_payload_structure(
        self, pdm: PDMClient, requests_mock: req_mock.Mocker
    ) -> None:
        _register_csrf(requests_mock, BOM_SVC)
        post_adapter = requests_mock.post(
            f"{BASE_URL}/{BOM_SVC}/MaterialBOM",
            json={"d": BOM_ODATA},
            status_code=201,
        )
        req = BOMCreateRequest(
            material_number="FG-0001",
            plant="1000",
            items=[
                BOMItem(item_number="0010", component="COMP-001", quantity=3.0)
            ],
        )
        pdm.create_bom(req)
        sent = post_adapter.last_request.json()
        assert sent["Material"] == "FG-0001"
        assert sent["Plant"] == "1000"
        items = sent["to_BillOfMaterialItem"]["results"]
        assert items[0]["BillOfMaterialComponent"] == "COMP-001"
        assert items[0]["BillOfMaterialItemQuantity"] == "3.0"
