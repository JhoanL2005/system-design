"""Contexto Notificaciones: a quién y por qué canal se avisa, y cuántas veces se reintenta (RF-26, RNF-21)."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from dominio.comun import IdSolicitante, Sede
from dominio.configuracion import Configuracion


class Canal(Enum):
    CORREO = "correo"
    SMS = "sms"


class EstadoAviso(Enum):
    EN_COLA = "en_cola"
    ENTREGADO = "entregado"
    EN_COLA_MUERTA = "en_cola_muerta"


CANAL_POR_SEDE = {"Norte": Canal.CORREO, "Sur": Canal.SMS}


@dataclass(frozen=True)
class Destinatario:
    id: str
    canal: Canal
    direccion: str

    @classmethod
    def para(cls, id_solicitante: IdSolicitante, sede: Sede) -> "Destinatario":
        id = str(id_solicitante)
        canal = CANAL_POR_SEDE[sede.nombre]
        direccion = f"{id.lower()}@estud.usfq.edu.ec" if canal is Canal.CORREO else f"+593-{id}"
        return cls(id, canal, direccion)


class Aviso:
    def __init__(self, id: str, destinatario: Destinatario, mensaje: str, intentos: int = 0):
        self.id = id
        self.destinatario = destinatario
        self.mensaje = mensaje
        self.intentos = intentos
        self._estado = EstadoAviso.EN_COLA

    @property
    def estado(self) -> EstadoAviso:
        return self._estado

    def registrar_fallo(self) -> bool:
        """Cuenta un intento fallido; True cuando se agotaron los intentos y el aviso debe ir a la cola muerta."""
        self.intentos += 1
        return self.intentos >= Configuracion().intentos_aviso

    def marcar_entregado(self) -> None:
        self._estado = EstadoAviso.ENTREGADO

    def mover_a_cola_muerta(self) -> None:
        self._estado = EstadoAviso.EN_COLA_MUERTA
