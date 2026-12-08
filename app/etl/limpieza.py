"""Limpieza de columnas de las inversiones antes de guardarlas (ver docs/base_de_datos.md, "Limpieza que hace app al cargar").

Los CSV no se modifican: aquí se normaliza la fecha.
"""
import re
from datetime import date


def fecha_iso(s):
    """'2026-11-06' -> date; '2025' (solo el año) o vacío -> None."""
    s = (s or "").strip()[:10]
    return date.fromisoformat(s) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else None


def limpiar(a):
    """Aplica la limpieza a una inversión leída del CSV (modifica el dict)."""
    a["fecha"] = fecha_iso(a["fecha"])
