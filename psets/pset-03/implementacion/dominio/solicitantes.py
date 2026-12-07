"""Solicitante (raíz de su propio agregado): No-Show del mes, suspensión y lo que su rol le permite."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from dominio.comun import IdSolicitante
from dominio.configuracion import Configuracion
from dominio.politicas import PrioridadAntesDeHoraLimite, ReglaPrioridad, SinPrioridad
from dominio.reservas import CreadorDeReservas, CreadorReservaEquipoOficial, CreadorReservaRegular


class Solicitante:
    ROL = ""

    def __init__(self, id: IdSolicitante, nombre: str, regla_prioridad: ReglaPrioridad,
                 fechas_no_show: tuple[date, ...] = (), suspendido_hasta: datetime | None = None):
        self.id = id
        self.nombre = nombre
        self._regla_prioridad = regla_prioridad
        self._fechas_no_show = tuple(fechas_no_show)
        self._suspendido_hasta = suspendido_hasta

    @property
    def fechas_no_show(self) -> tuple[date, ...]:
        return self._fechas_no_show

    @property
    def suspendido_hasta(self) -> datetime | None:
        return self._suspendido_hasta

    def no_shows_del_mes(self, fecha: date) -> int:
        return sum(1 for f in self._fechas_no_show if (f.year, f.month) == (fecha.year, fecha.month))

    def registrar_no_show(self, fecha: datetime) -> bool:
        """Anota el No-Show; al llegar al límite del mes calendario suspende desde esa fecha (RF-16)."""
        config = Configuracion()
        self._fechas_no_show = self._fechas_no_show + (fecha.date(),)
        if self.no_shows_del_mes(fecha) >= config.limite_no_shows:
            self._suspendido_hasta = fecha + timedelta(days=config.dias_suspension)
            return True
        return False

    def esta_suspendido(self, ahora: datetime) -> bool:
        return self._suspendido_hasta is not None and ahora < self._suspendido_hasta

    def tiene_prioridad(self, inicio: datetime) -> bool:
        return self._regla_prioridad.tiene_prioridad(inicio)

    def creador_de_reservas(self) -> CreadorDeReservas:
        raise NotImplementedError

    def puede_reservar_recurrente(self) -> bool:
        return False

    def instantanea(self) -> dict:
        return {"rol": self.ROL, "id": str(self.id), "nombre": self.nombre,
                "fechas_no_show": [f.isoformat() for f in self._fechas_no_show],
                "suspendido_hasta": self._suspendido_hasta.isoformat() if self._suspendido_hasta else None}

    @classmethod
    def restaurar(cls, d: dict) -> "Solicitante":
        clase = ROLES[d["rol"]]
        hasta = datetime.fromisoformat(d["suspendido_hasta"]) if d["suspendido_hasta"] else None
        return clase(IdSolicitante(d["id"]), d["nombre"],
                     tuple(date.fromisoformat(f) for f in d["fechas_no_show"]), hasta)


class Estudiante(Solicitante):
    ROL = "estudiante"
    REGLA_PRIORIDAD: type[ReglaPrioridad] = SinPrioridad

    def __init__(self, id: IdSolicitante, nombre: str, fechas_no_show: tuple[date, ...] = (),
                 suspendido_hasta: datetime | None = None):
        super().__init__(id, nombre, self.REGLA_PRIORIDAD(), fechas_no_show, suspendido_hasta)

    def creador_de_reservas(self) -> CreadorDeReservas:
        return CreadorReservaRegular(True)


class Capitan(Estudiante):
    """El capitán es un estudiante con prioridad antes de la hora límite, reservas de equipo oficial y recurrentes."""
    ROL = "capitan"
    REGLA_PRIORIDAD = PrioridadAntesDeHoraLimite

    def creador_de_reservas(self) -> CreadorDeReservas:
        return CreadorReservaEquipoOficial()

    def puede_reservar_recurrente(self) -> bool:
        return True


ROLES = {"estudiante": Estudiante, "capitan": Capitan}
