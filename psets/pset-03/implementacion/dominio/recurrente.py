"""Reserva recurrente del capitán (Builder): pocos datos obligatorios y varios opcionales (RF-21)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time, timedelta

from dominio.comun import DatosInvalidos, Franja, IdRecurso
from dominio.configuracion import Configuracion


@dataclass(frozen=True)
class ReservaRecurrente:
    recurso: IdRecurso
    fecha_inicio: date
    inicio: time
    duracion_min: int
    semanas: int
    equipo: IdRecurso | None
    notas: str

    def franjas(self) -> list[Franja]:
        return [Franja(self.fecha_inicio + timedelta(weeks=i), self.inicio, self.duracion_min)
                for i in range(self.semanas)]


class ReservaRecurrenteBuilder:
    def __init__(self, recurso: IdRecurso, fecha_inicio: date, inicio: time, duracion_min: int):
        self._recurso = recurso
        self._fecha_inicio = fecha_inicio
        self._inicio = inicio
        self._duracion_min = duracion_min
        self._semanas: int | None = None
        self._equipo: IdRecurso | None = None
        self._notas = ""

    def semanas(self, n: int) -> "ReservaRecurrenteBuilder":
        self._semanas = n
        return self

    def equipo(self, id: IdRecurso) -> "ReservaRecurrenteBuilder":
        self._equipo = id
        return self

    def notas(self, t: str) -> "ReservaRecurrenteBuilder":
        self._notas = t
        return self

    def build(self) -> ReservaRecurrente:
        config = Configuracion()
        if not isinstance(self._semanas, int) or not config.semanas_min <= self._semanas <= config.semanas_max:
            raise DatosInvalidos(f"semanas debe estar entre {config.semanas_min} y {config.semanas_max}")
        Franja(self._fecha_inicio, self._inicio, self._duracion_min)  # valida la franja base
        return ReservaRecurrente(self._recurso, self._fecha_inicio, self._inicio, self._duracion_min, self._semanas,
                                 self._equipo, self._notas)
