"""Deterministic, offline citation/evidence verification and safety checks.

Implements docs/quality/VERIFICATION_CONTRACT.md. Never calls an LLM or a network service.
"""

from .verify import verify_response

__all__ = ["verify_response"]
