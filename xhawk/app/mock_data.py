"""Compatibility import for the MVP mock repository.

New code should import MockGraphRepository from xhawk.app.repository.
"""
from __future__ import annotations

from .repository import MockGraphRepository

__all__ = ["MockGraphRepository"]
