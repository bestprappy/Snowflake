"""Simulations. Each solver module registers what it offers; `SIMULATIONS` lists all of them by name."""

from . import cloth, flat, growth, material, rigid, swarm, waves  # noqa: F401
from .base import SIMULATIONS, Simulation, Take, code, find

__all__ = ["SIMULATIONS", "Simulation", "Take", "code", "find"]
