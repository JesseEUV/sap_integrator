"""Pydantic models for SAP PDM entities."""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class MaterialType(str, Enum):
    """Common SAP material types (MTART)."""

    FINISHED = "FERT"
    RAW_MATERIAL = "ROH"
    SEMI_FINISHED = "HALB"
    TRADING_GOODS = "HAWA"
    NON_STOCK = "NLAG"
    SERVICE = "DIEN"


class UnitOfMeasure(str, Enum):
    """Common SAP base units of measure (MEINS)."""

    EACH = "EA"
    PIECE = "PC"
    KILOGRAM = "KG"
    GRAM = "G"
    LITER = "L"
    METER = "M"
    SQUARE_METER = "M2"
    CUBIC_METER = "M3"
    HOUR = "H"


class CharacteristicValue(BaseModel):
    """A single characteristic value within a SAP classification."""

    name: str = Field(..., description="Characteristic name (ATNAM)")
    value: str | int | float | None = Field(None, description="Characteristic value")
    unit: str | None = Field(None, description="Unit of measure for numeric characteristics")


class Classification(BaseModel):
    """A SAP classification assignment (class type 001 by default)."""

    class_name: str = Field(..., description="Class name (KLART 001)")
    class_type: str = Field("001", description="Class type (KLART)")
    characteristics: list[CharacteristicValue] = Field(
        default_factory=list,
        description="Characteristic values assigned to this class",
    )


class MaterialCreateRequest(BaseModel):
    """Payload for creating a new SAP material master record."""

    material_number: str = Field(
        ...,
        min_length=1,
        max_length=18,
        description="Material number (MATNR); must be unique within the SAP system",
    )
    material_type: MaterialType = Field(..., description="Material type (MTART)")
    industry_sector: str = Field(
        "M", min_length=1, max_length=1, description="Industry sector (MBRSH)"
    )
    description: str = Field(
        ..., min_length=1, max_length=40, description="Material description (MAKTX)"
    )
    language: str = Field("EN", min_length=2, max_length=2, description="Language key (SPRAS)")
    base_unit: UnitOfMeasure = Field(UnitOfMeasure.EACH, description="Base unit of measure (MEINS)")
    weight: float | None = Field(None, ge=0, description="Gross weight (BRGEW)")
    weight_unit: str | None = Field(None, description="Weight unit (GEWEI)")
    classifications: list[Classification] = Field(
        default_factory=list,
        description="Initial classification assignments",
    )

    @field_validator("material_number")
    @classmethod
    def material_number_upper(cls, v: str) -> str:
        return v.upper().strip()


class MaterialUpdateRequest(BaseModel):
    """Payload for updating an existing SAP material master record.

    Only non-None fields are sent to SAP.
    """

    description: str | None = Field(None, max_length=40, description="New material description")
    weight: float | None = Field(None, ge=0, description="New gross weight")
    weight_unit: str | None = Field(None, description="New weight unit")
    classifications: list[Classification] | None = Field(
        None, description="Updated classification assignments"
    )


class Material(BaseModel):
    """Representation of an SAP material master record returned by the API."""

    material_number: str
    material_type: str
    industry_sector: str
    description: str
    language: str
    base_unit: str
    weight: float | None = None
    weight_unit: str | None = None
    created_on: date | None = None
    changed_on: date | None = None
    classifications: list[Classification] = Field(default_factory=list)

    @classmethod
    def from_odata(cls, data: dict[str, Any]) -> "Material":
        """Construct a :class:`Material` from a raw OData response dict."""
        return cls(
            material_number=data.get("Matnr", "").strip(),
            material_type=data.get("Mtart", "").strip(),
            industry_sector=data.get("Mbrsh", "").strip(),
            description=data.get("Maktx", "").strip(),
            language=data.get("Spras", "").strip(),
            base_unit=data.get("Meins", "").strip(),
            weight=_parse_float(data.get("Brgew")),
            weight_unit=data.get("Gewei"),
            created_on=_parse_date(data.get("Ersda")),
            changed_on=_parse_date(data.get("Laeda")),
        )


# ---------------------------------------------------------------------------
# BOM models
# ---------------------------------------------------------------------------


class BOMItem(BaseModel):
    """A single line item in a SAP Bill of Materials."""

    item_number: str = Field(..., description="BOM item number (POSNR)")
    component: str = Field(..., description="Component material number (IDNRK)")
    quantity: float = Field(..., gt=0, description="Component quantity (MENGE)")
    unit: UnitOfMeasure = Field(UnitOfMeasure.EACH, description="Unit of measure (MEINS)")
    item_category: str = Field("L", description="Item category (POSTP)")
    sort_string: str | None = Field(None, description="Sort string (SORTF)")

    @field_validator("component")
    @classmethod
    def component_upper(cls, v: str) -> str:
        return v.upper().strip()


class BOMCreateRequest(BaseModel):
    """Payload for creating a SAP Bill of Materials header + items."""

    material_number: str = Field(..., description="Header material (MATNR)")
    plant: str = Field(..., min_length=4, max_length=4, description="Plant (WERKS)")
    bom_usage: str = Field("1", description="BOM usage (STLAN); '1' = Production")
    items: list[BOMItem] = Field(..., min_length=1, description="BOM line items")

    @field_validator("material_number")
    @classmethod
    def material_number_upper(cls, v: str) -> str:
        return v.upper().strip()


class BOM(BaseModel):
    """Representation of a SAP BOM header returned by the API."""

    bom_number: str
    material_number: str
    plant: str
    bom_usage: str
    alternative_bom: str
    items: list[BOMItem] = Field(default_factory=list)

    @classmethod
    def from_odata(cls, data: dict[str, Any], items: list[dict[str, Any]] | None = None) -> "BOM":
        """Construct a :class:`BOM` from a raw OData response dict."""
        bom_items: list[BOMItem] = []
        for item in items or []:
            bom_items.append(
                BOMItem(
                    item_number=item.get("Posnr", ""),
                    component=item.get("Idnrk", "").strip(),
                    quantity=float(item.get("Menge", 0)),
                    unit=item.get("Meins", UnitOfMeasure.EACH),
                    item_category=item.get("Postp", "L"),
                    sort_string=item.get("Sortf"),
                )
            )
        return cls(
            bom_number=data.get("Stlnr", "").strip(),
            material_number=data.get("Matnr", "").strip(),
            plant=data.get("Werks", "").strip(),
            bom_usage=data.get("Stlan", "").strip(),
            alternative_bom=data.get("Stlal", "").strip(),
            items=bom_items,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None
