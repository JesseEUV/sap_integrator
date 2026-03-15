"""High-level SAP PDM client.

Provides :class:`PDMClient` which wraps the low-level :class:`SAPClient` with
domain-specific methods for material master data, bill-of-materials (BOM)
management, and classification/characteristics.
"""

from __future__ import annotations

import logging
from typing import Any

from sap_integrator.client import SAPClient
from sap_integrator.exceptions import SAPNotFoundError, SAPRequestError, SAPValidationError
from sap_integrator.pdm.models import (
    BOM,
    BOMCreateRequest,
    Material,
    MaterialCreateRequest,
    MaterialUpdateRequest,
)

logger = logging.getLogger(__name__)

# OData service root paths
_MATERIAL_SERVICE = "sap/opu/odata/sap/MM_MATERIAL_SRV"
_BOM_SERVICE = "sap/opu/odata/sap/API_BILL_OF_MATERIAL_SRV"


class PDMClient:
    """SAP PDM (Product Data Management) client.

    Exposes high-level methods for managing materials, BOMs, and
    classifications through SAP's standard OData APIs.

    Args:
        base_url: Root URL of the SAP system, e.g. ``https://my.sap.host``.
        username: SAP user name.
        password: SAP password.
        client: SAP client/mandant (default ``"100"``).
        timeout: HTTP timeout in seconds (default ``30``).
        verify_ssl: Whether to verify TLS certificates (default ``True``).

    Example::

        from sap_integrator import PDMClient

        pdm = PDMClient(
            base_url="https://my.sap.host",
            username="SAPUSER",
            password="secret",
        )
        material = pdm.get_material("FG-0001")
    """

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        *,
        client: str = "100",
        timeout: int = 30,
        verify_ssl: bool = True,
    ) -> None:
        self._http = SAPClient(
            base_url=base_url,
            username=username,
            password=password,
            client=client,
            timeout=timeout,
            verify_ssl=verify_ssl,
        )

    # ------------------------------------------------------------------
    # Material Master
    # ------------------------------------------------------------------

    def get_material(self, material_number: str) -> Material:
        """Retrieve a single material master record by material number.

        Args:
            material_number: The SAP material number (MATNR), case-insensitive.

        Returns:
            A :class:`~sap_integrator.pdm.models.Material` instance.

        Raises:
            SAPNotFoundError: If no material with the given number exists.
            SAPAuthError: If credentials are invalid.
            SAPRequestError: For other HTTP errors.
        """
        mat = material_number.upper().strip()
        path = f"{_MATERIAL_SERVICE}/MaterialSet('{mat}')"
        try:
            data = self._http.get(path, params={"$format": "json"})
        except SAPRequestError as exc:
            if "404" in str(exc):
                raise SAPNotFoundError(f"Material '{mat}' not found") from exc
            raise
        return Material.from_odata(data.get("d", data))

    def list_materials(
        self,
        *,
        top: int = 50,
        skip: int = 0,
        filter_expr: str | None = None,
    ) -> list[Material]:
        """List material master records with optional OData filtering.

        Args:
            top: Maximum number of results (``$top``).
            skip: Number of results to skip for pagination (``$skip``).
            filter_expr: OData filter expression, e.g. ``"Mtart eq 'FERT'"``.

        Returns:
            List of :class:`~sap_integrator.pdm.models.Material` instances.
        """
        params: dict[str, Any] = {
            "$format": "json",
            "$top": top,
            "$skip": skip,
        }
        if filter_expr:
            params["$filter"] = filter_expr
        path = f"{_MATERIAL_SERVICE}/MaterialSet"
        data = self._http.get(path, params=params)
        results = data.get("d", {}).get("results", [])
        return [Material.from_odata(r) for r in results]

    def create_material(self, request: MaterialCreateRequest) -> Material:
        """Create a new material master record.

        Args:
            request: A :class:`~sap_integrator.pdm.models.MaterialCreateRequest`.

        Returns:
            The newly created :class:`~sap_integrator.pdm.models.Material`.

        Raises:
            SAPValidationError: If request data fails pre-flight validation.
            SAPAuthError: If credentials or CSRF token are invalid.
            SAPRequestError: For other HTTP errors.
        """
        payload = self._material_create_payload(request)
        path = f"{_MATERIAL_SERVICE}/MaterialSet"
        data = self._http.post(path, payload, service_path=_MATERIAL_SERVICE)
        return Material.from_odata(data.get("d", data))

    def update_material(
        self, material_number: str, request: MaterialUpdateRequest
    ) -> None:
        """Update fields of an existing material master record.

        Args:
            material_number: The SAP material number (MATNR).
            request: A :class:`~sap_integrator.pdm.models.MaterialUpdateRequest`
                with the fields to change (``None`` fields are ignored).

        Raises:
            SAPNotFoundError: If the material does not exist.
            SAPAuthError: If credentials or CSRF token are invalid.
            SAPRequestError: For other HTTP errors.
        """
        mat = material_number.upper().strip()
        payload = request.model_dump(exclude_none=True)
        if not payload:
            raise SAPValidationError("No fields provided to update")
        path = f"{_MATERIAL_SERVICE}/MaterialSet('{mat}')"
        try:
            self._http.patch(
                path, _to_odata_material_patch(payload), service_path=_MATERIAL_SERVICE
            )
        except SAPRequestError as exc:
            if "404" in str(exc):
                raise SAPNotFoundError(f"Material '{mat}' not found") from exc
            raise

    def delete_material(self, material_number: str) -> None:
        """Delete a material master record.

        Args:
            material_number: The SAP material number (MATNR).

        Raises:
            SAPNotFoundError: If the material does not exist.
            SAPAuthError: If credentials or CSRF token are invalid.
            SAPRequestError: For other HTTP errors.
        """
        mat = material_number.upper().strip()
        path = f"{_MATERIAL_SERVICE}/MaterialSet('{mat}')"
        try:
            self._http.delete(path, service_path=_MATERIAL_SERVICE)
        except SAPRequestError as exc:
            if "404" in str(exc):
                raise SAPNotFoundError(f"Material '{mat}' not found") from exc
            raise

    # ------------------------------------------------------------------
    # Bill of Materials
    # ------------------------------------------------------------------

    def get_bom(self, material_number: str, plant: str, bom_usage: str = "1") -> BOM:
        """Retrieve a BOM header and its items.

        Args:
            material_number: Header material number (MATNR).
            plant: SAP plant code (WERKS).
            bom_usage: BOM usage indicator (STLAN); default ``"1"`` (Production).

        Returns:
            A :class:`~sap_integrator.pdm.models.BOM` instance with items.

        Raises:
            SAPNotFoundError: If no BOM is found for the given key.
            SAPRequestError: For other HTTP errors.
        """
        mat = material_number.upper().strip()
        params: dict[str, Any] = {
            "$format": "json",
            "$expand": "to_BillOfMaterialItem",
            "$filter": (
                f"Material eq '{mat}' and Plant eq '{plant}' and BOMUsage eq '{bom_usage}'"
            ),
        }
        path = f"{_BOM_SERVICE}/MaterialBOM"
        data = self._http.get(path, params=params)
        results = data.get("d", {}).get("results", [])
        if not results:
            raise SAPNotFoundError(
                f"BOM not found for material='{mat}', plant='{plant}', usage='{bom_usage}'"
            )
        header = results[0]
        raw_items = header.get("to_BillOfMaterialItem", {}).get("results", [])
        return BOM.from_odata(header, raw_items)

    def create_bom(self, request: BOMCreateRequest) -> BOM:
        """Create a new BOM with its line items.

        Args:
            request: A :class:`~sap_integrator.pdm.models.BOMCreateRequest`.

        Returns:
            The newly created :class:`~sap_integrator.pdm.models.BOM`.

        Raises:
            SAPValidationError: If request data fails pre-flight validation.
            SAPAuthError: If credentials or CSRF token are invalid.
            SAPRequestError: For other HTTP errors.
        """
        payload = self._bom_create_payload(request)
        path = f"{_BOM_SERVICE}/MaterialBOM"
        data = self._http.post(path, payload, service_path=_BOM_SERVICE)
        header = data.get("d", data)
        raw_items = header.get("to_BillOfMaterialItem", {}).get("results", [])
        return BOM.from_odata(header, raw_items)

    def delete_bom(self, material_number: str, plant: str, bom_usage: str = "1") -> None:
        """Delete a BOM.

        Args:
            material_number: Header material number (MATNR).
            plant: SAP plant code (WERKS).
            bom_usage: BOM usage indicator (STLAN).

        Raises:
            SAPNotFoundError: If no BOM is found for the given key.
            SAPRequestError: For other HTTP errors.
        """
        bom = self.get_bom(material_number, plant, bom_usage)
        key = (
            f"BillOfMaterial='{bom.bom_number}',BOMCategory='M',"
            f"BOMUsage='{bom_usage}',BOMAlternativeNumber='{bom.alternative_bom}'"
        )
        path = f"{_BOM_SERVICE}/MaterialBOM({key})"
        try:
            self._http.delete(path, service_path=_BOM_SERVICE)
        except SAPRequestError as exc:
            if "404" in str(exc):
                raise SAPNotFoundError(f"BOM '{bom.bom_number}' not found") from exc
            raise

    # ------------------------------------------------------------------
    # Payload builders
    # ------------------------------------------------------------------

    @staticmethod
    def _material_create_payload(req: MaterialCreateRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "Matnr": req.material_number,
            "Mtart": req.material_type.value,
            "Mbrsh": req.industry_sector,
            "Meins": req.base_unit.value,
            "to_MaterialDescription": {
                "results": [
                    {"Maktx": req.description, "Spras": req.language}
                ]
            },
        }
        if req.weight is not None:
            payload["Brgew"] = str(req.weight)
        if req.weight_unit:
            payload["Gewei"] = req.weight_unit
        if req.classifications:
            payload["to_MaterialClassification"] = {
                "results": [
                    {
                        "ClassName": cls.class_name,
                        "ClassType": cls.class_type,
                        "to_CharacteristicValue": {
                            "results": [
                                {
                                    "CharcInternalID": cv.name,
                                    "CharcValue": str(cv.value) if cv.value is not None else "",
                                }
                                for cv in cls.characteristics
                            ]
                        },
                    }
                    for cls in req.classifications
                ]
            }
        return payload

    @staticmethod
    def _bom_create_payload(req: BOMCreateRequest) -> dict[str, Any]:
        return {
            "Material": req.material_number,
            "Plant": req.plant,
            "BOMUsage": req.bom_usage,
            "to_BillOfMaterialItem": {
                "results": [
                    {
                        "BillOfMaterialItemNumber": item.item_number,
                        "BillOfMaterialComponent": item.component,
                        "BillOfMaterialItemQuantity": str(item.quantity),
                        "BillOfMaterialItemUnit": item.unit.value,
                        "BillOfMaterialItemCategory": item.item_category,
                    }
                    for item in req.items
                ]
            },
        }


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _to_odata_material_patch(fields: dict[str, Any]) -> dict[str, Any]:
    """Map Python field names to SAP OData field names for PATCH."""
    mapping = {
        "description": "Maktx",
        "weight": "Brgew",
        "weight_unit": "Gewei",
    }
    odata: dict[str, Any] = {}
    for python_key, value in fields.items():
        if python_key in mapping:
            odata[mapping[python_key]] = str(value) if isinstance(value, float) else value
    return odata
