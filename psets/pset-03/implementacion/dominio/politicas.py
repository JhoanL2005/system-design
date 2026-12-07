"""Políticas declarativas del PSet 2 (Strategy): cancelación por tipo de reserva y prioridad por rol."""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from enum import Enum

from dominio.configuracion import Configuracion


class ResultadoCancelacion(Enum):
    ESTANDAR = "estandar"
    NO_SHOW = "no_show"


class PoliticaCancelacion(ABC):
    """Se penaliza solo si la cancelación llega dentro de la ventana: ahora > inicio − ventana (RNF-01)."""

    @abstractmethod
    def ventana(self) -> timedelta | None: ...

    def evaluar_penalidad(self, ahora: datetime, inicio: datetime) -> ResultadoCancelacion:
        ventana = self.ventana()
        if ventana is not None and ahora > inicio - ventana:
            return ResultadoCancelacion.NO_SHOW
        return ResultadoCancelacion.ESTANDAR


class CancelacionEstudiante(PoliticaCancelacion):
    def ventana(self) -> timedelta:
        return Configuracion().ventana_estudiante


class CancelacionCapitan(PoliticaCancelacion):
    def ventana(self) -> timedelta:
        return Configuracion().ventana_capitan


class AnulacionAdministrativa(PoliticaCancelacion):
    """Una anulación del administrador nunca penaliza (RF-14)."""

    def ventana(self) -> None:
        return None


class ReglaPrioridad(ABC):
    @abstractmethod
    def tiene_prioridad(self, inicio: datetime) -> bool: ...


class SinPrioridad(ReglaPrioridad):
    def tiene_prioridad(self, inicio: datetime) -> bool:
        return False


class PrioridadAntesDeHoraLimite(ReglaPrioridad):
    def tiene_prioridad(self, inicio: datetime) -> bool:
        return inicio.time() < Configuracion().hora_limite_prioridad
