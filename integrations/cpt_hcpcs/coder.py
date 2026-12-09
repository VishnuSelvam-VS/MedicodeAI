"""
CPT & HCPCS Procedure Coding Integration Module — v3
Wraps CPTHCPCSAdapter (evidence-grounded, validation-first pipeline).
"""

from typing import Dict, Any, List, Optional
from integrations.coding.cpt_hcpcs_adapter import CPTHCPCSAdapter


class ProcedureCoder:
    """
    Predicts CPT codes (procedures) and HCPCS codes (medications/DME)
    using the evidence-grounded, 10-step validation pipeline.
    """

    def __init__(self):
        self.adapter = CPTHCPCSAdapter()

    def predict_cpt_hcpcs(
        self,
        procedures: List[str],
        medications: List[Any] = None,
        clinical_evidence: List[str] = None,
        clinical_context: List[str] = None,
    ) -> Dict[str, Any]:
        """
        Parameters
        ----------
        procedures        : list of procedure name strings
        medications       : list of medication strings OR MedicationDetail objects
        clinical_evidence : list of evidence sentences from the document
        clinical_context  : list of confirmed diagnosis names (for clinical match)
        """
        return self.adapter.predict_cpt_hcpcs(
            procedures=procedures,
            medications=medications or [],
            clinical_evidence=clinical_evidence or [],
            clinical_context=clinical_context or [],
        )
