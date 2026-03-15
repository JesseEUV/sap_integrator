"""SAP PDM sub-package.

Exports the high-level :class:`PDMClient` that ties together material,
BOM, and classification operations.
"""

from sap_integrator.pdm.client import PDMClient

__all__ = ["PDMClient"]
