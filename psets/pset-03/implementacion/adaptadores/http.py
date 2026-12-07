"""Mensajes HTTP simulados: la simulación habla con ReservaU solo a través de ellos."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SolicitudHttp:
    metodo: str
    ruta: str                                   # incluye la consulta: /v1/disponibilidad?nodo=…
    cuerpo: dict | None = None
    cabeceras: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RespuestaHttp:
    estado: int
    cuerpo: dict


class InstanciaCaida(Exception):
    """La instancia no respondió (proceso caído)."""
