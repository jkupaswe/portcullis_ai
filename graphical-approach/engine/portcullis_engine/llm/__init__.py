"""LLM integration for ontology generation and report synthesis.

Used ONLY for:
- Proposing an initial ontology YAML when none exists (onboarding)
- Transforming raw analysis output into a human-readable report

Never used in the deterministic analysis pipeline itself.
"""

from portcullis_engine.llm.ontology_generator import generate_ontology
from portcullis_engine.llm.report_generator import generate_report

__all__ = ["generate_ontology", "generate_report"]
