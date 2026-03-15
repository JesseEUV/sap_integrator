# sap_integrator

A Python library for integrating with SAP **Product Data Management (PDM)** via SAP's standard OData APIs.

## Features

- **Material Master** – create, retrieve, list, update, and delete SAP material master records (MM module)
- **Bill of Materials (BOM)** – create, retrieve, and delete production BOMs with line items
- **Classifications & Characteristics** – attach class assignments and characteristic values to materials
- **CSRF token management** – automatic fetch and caching of SAP X-CSRF tokens for write operations
- **Retry logic** – configurable HTTP retry with back-off for transient server errors
- **Pydantic models** – fully typed request/response objects with validation

## Requirements

- Python 3.9+
- `requests >= 2.31`
- `pydantic >= 2.0`

## Installation

```bash
pip install sap_integrator
```

For development (includes test dependencies):

```bash
pip install -e ".[dev]"
```

## Quick Start

```python
from sap_integrator import PDMClient
from sap_integrator.pdm.models import MaterialCreateRequest, MaterialType

pdm = PDMClient(
    base_url="https://my.sap.host",
    username="SAPUSER",
    password="secret",
    client="100",          # SAP mandant
)

# --- Material Master -------------------------------------------------

# Create a material
req = MaterialCreateRequest(
    material_number="FG-0001",
    material_type=MaterialType.FINISHED,
    description="My finished product",
    weight=1.5,
    weight_unit="KG",
)
material = pdm.create_material(req)

# Read a material
material = pdm.get_material("FG-0001")
print(material.description)

# List materials (with optional OData filter)
materials = pdm.list_materials(top=100, filter_expr="Mtart eq 'FERT'")

# Update a material
from sap_integrator.pdm.models import MaterialUpdateRequest
pdm.update_material("FG-0001", MaterialUpdateRequest(description="Updated name"))

# Delete a material
pdm.delete_material("FG-0001")

# --- Bill of Materials -----------------------------------------------

from sap_integrator.pdm.models import BOMCreateRequest, BOMItem, UnitOfMeasure

bom_req = BOMCreateRequest(
    material_number="FG-0001",
    plant="1000",
    bom_usage="1",   # 1 = Production
    items=[
        BOMItem(
            item_number="0010",
            component="ROH-0001",
            quantity=2.0,
            unit=UnitOfMeasure.EACH,
        ),
    ],
)
bom = pdm.create_bom(bom_req)

# Read a BOM
bom = pdm.get_bom("FG-0001", plant="1000")
for item in bom.items:
    print(item.component, item.quantity)

# Delete a BOM
pdm.delete_bom("FG-0001", plant="1000")
```

## Exception Handling

| Exception | When raised |
|-----------|------------|
| `SAPConnectionError` | Network-level failure (DNS, TCP timeout) |
| `SAPAuthError` | HTTP 401 / 403 or CSRF token rejection |
| `SAPNotFoundError` | HTTP 404 – resource does not exist |
| `SAPRequestError` | Any other HTTP error |
| `SAPValidationError` | Invalid input before the request is sent |

```python
from sap_integrator.exceptions import SAPNotFoundError, SAPAuthError

try:
    material = pdm.get_material("DOES-NOT-EXIST")
except SAPNotFoundError:
    print("Material not found")
except SAPAuthError:
    print("Check your credentials")
```

## Running Tests

```bash
pytest
```

## Project Structure

```
sap_integrator/
├── client.py          # Low-level SAP HTTP client (OData, CSRF)
├── exceptions.py      # Exception hierarchy
└── pdm/
    ├── client.py      # High-level PDMClient
    └── models.py      # Pydantic models (Material, BOM, …)
tests/
├── test_client.py
└── pdm/
    ├── test_models.py
    └── test_pdm_client.py
```
