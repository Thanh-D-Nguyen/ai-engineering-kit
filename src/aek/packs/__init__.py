"""Bundled AEK packs (M1 internal resolution seam for the engineering pack)."""

from __future__ import annotations

from aek.packs.engineering import ENGINEERING_PACK, EngineeringPack


def get_engineering_pack() -> EngineeringPack:
    """Return the bundled engineering pack singleton."""
    return ENGINEERING_PACK


def get_default_pack() -> EngineeringPack:
    """Return the default pack used by v1 flows."""
    return get_engineering_pack()


__all__ = ["EngineeringPack", "get_default_pack", "get_engineering_pack"]
