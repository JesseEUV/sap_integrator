"""Unit tests for PDM models."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sap_integrator.pdm.models import (
    BOMCreateRequest,
    BOMItem,
    CharacteristicValue,
    Classification,
    Material,
    MaterialCreateRequest,
    MaterialType,
    MaterialUpdateRequest,
    UnitOfMeasure,
    _parse_date,
    _parse_float,
)


class TestMaterialCreateRequest:
    def test_valid_minimal(self) -> None:
        req = MaterialCreateRequest(
            material_number="fg-0001",
            material_type=MaterialType.FINISHED,
            description="Finished Good 1",
        )
        assert req.material_number == "FG-0001"  # uppercased
        assert req.base_unit == UnitOfMeasure.EACH

    def test_material_number_normalised_to_uppercase(self) -> None:
        req = MaterialCreateRequest(
            material_number="  mat-001  ",
            material_type=MaterialType.RAW_MATERIAL,
            description="Raw material",
        )
        assert req.material_number == "MAT-001"

    def test_too_long_material_number_raises(self) -> None:
        with pytest.raises(ValidationError):
            MaterialCreateRequest(
                material_number="A" * 19,
                material_type=MaterialType.FINISHED,
                description="X",
            )

    def test_negative_weight_raises(self) -> None:
        with pytest.raises(ValidationError):
            MaterialCreateRequest(
                material_number="M001",
                material_type=MaterialType.FINISHED,
                description="X",
                weight=-1.0,
            )

    def test_classification_included(self) -> None:
        cls = Classification(
            class_name="VEHICLE",
            characteristics=[CharacteristicValue(name="COLOR", value="red")],
        )
        req = MaterialCreateRequest(
            material_number="M001",
            material_type=MaterialType.FINISHED,
            description="With class",
            classifications=[cls],
        )
        assert len(req.classifications) == 1
        assert req.classifications[0].class_name == "VEHICLE"


class TestMaterialUpdateRequest:
    def test_all_fields_optional(self) -> None:
        req = MaterialUpdateRequest()
        assert req.description is None
        assert req.weight is None

    def test_partial_update(self) -> None:
        req = MaterialUpdateRequest(description="New description")
        dumped = req.model_dump(exclude_none=True)
        assert dumped == {"description": "New description"}


class TestMaterialFromOdata:
    def test_basic_mapping(self) -> None:
        data = {
            "Matnr": "  FG-0001  ",
            "Mtart": "FERT",
            "Mbrsh": "M",
            "Maktx": "Finished Good 1",
            "Spras": "EN",
            "Meins": "EA",
            "Brgew": "12.5",
            "Gewei": "KG",
            "Ersda": "2024-01-15",
            "Laeda": "2024-06-01",
        }
        mat = Material.from_odata(data)
        assert mat.material_number == "FG-0001"
        assert mat.material_type == "FERT"
        assert mat.weight == 12.5
        assert mat.created_on is not None
        assert mat.created_on.year == 2024

    def test_missing_optional_fields(self) -> None:
        data = {
            "Matnr": "ROH-001",
            "Mtart": "ROH",
            "Mbrsh": "M",
            "Maktx": "Raw mat",
            "Spras": "EN",
            "Meins": "KG",
        }
        mat = Material.from_odata(data)
        assert mat.weight is None
        assert mat.created_on is None


class TestBOMCreateRequest:
    def test_valid(self) -> None:
        req = BOMCreateRequest(
            material_number="FG-0001",
            plant="1000",
            items=[
                BOMItem(
                    item_number="0010",
                    component="comp-001",
                    quantity=2.0,
                    unit=UnitOfMeasure.EACH,
                )
            ],
        )
        assert req.material_number == "FG-0001"
        assert req.items[0].component == "COMP-001"

    def test_empty_items_raises(self) -> None:
        with pytest.raises(ValidationError):
            BOMCreateRequest(material_number="FG-0001", plant="1000", items=[])

    def test_zero_quantity_raises(self) -> None:
        with pytest.raises(ValidationError):
            BOMItem(item_number="0010", component="COMP-001", quantity=0.0)

    def test_plant_must_be_4_chars(self) -> None:
        with pytest.raises(ValidationError):
            BOMCreateRequest(
                material_number="FG-0001",
                plant="10",  # too short
                items=[BOMItem(item_number="0010", component="C", quantity=1)],
            )


class TestParseHelpers:
    def test_parse_float_valid(self) -> None:
        assert _parse_float("3.14") == 3.14

    def test_parse_float_none(self) -> None:
        assert _parse_float(None) is None

    def test_parse_float_invalid(self) -> None:
        assert _parse_float("not-a-number") is None

    def test_parse_date_valid(self) -> None:
        d = _parse_date("2024-01-15")
        assert d is not None
        assert d.year == 2024 and d.month == 1 and d.day == 15

    def test_parse_date_none(self) -> None:
        assert _parse_date(None) is None
        assert _parse_date("") is None

    def test_parse_date_invalid(self) -> None:
        assert _parse_date("not-a-date") is None
