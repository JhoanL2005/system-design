"""Contexto Pagos: la garantía de USD 5.00 se cobra una vez y se resuelve una vez según el desenlace (RF-34)."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from dominio.comun import DatosInvalidos, Dinero, IdGarantia, IdReserva, IdTitular
from dominio.reservas import Desenlace, DesenlaceDeReserva


class EstadoGarantia(Enum):
    COBRADA = "cobrada"
    REEMBOLSADA = "reembolsada"
    RETENIDA = "retenida"


class TipoMovimiento(Enum):
    CARGO = "cargo"
    REEMBOLSO = "reembolso"


@dataclass(frozen=True)
class Movimiento:
    tipo: TipoMovimiento
    monto: Dinero
    referencia_pasarela: str


@dataclass(frozen=True)
class TarjetaRegistrada:
    token: str
    ultimos4: str


@dataclass
class Titular:
    id: IdTitular
    tarjeta: TarjetaRegistrada | None

    def puede_pagar(self) -> bool:
        return self.tarjeta is not None


class Garantia:
    _REEMBOLSABLES = (Desenlace.CANCELACION_A_TIEMPO, Desenlace.ANULACION, Desenlace.COMPLETADA)

    def __init__(self, id: IdGarantia, reserva: IdReserva, titular: IdTitular, monto: Dinero,
                 estado: EstadoGarantia, movimientos: tuple[Movimiento, ...]):
        self.id = id
        self.reserva = reserva
        self.titular = titular
        self.monto = monto
        self._estado = estado
        self._movimientos = tuple(movimientos)

    @classmethod
    def cobrada(cls, id: IdGarantia, reserva: IdReserva, titular: IdTitular, monto: Dinero,
                referencia: str) -> "Garantia":
        return cls(id, reserva, titular, monto, EstadoGarantia.COBRADA,
                   (Movimiento(TipoMovimiento.CARGO, monto, referencia),))

    @property
    def estado(self) -> EstadoGarantia:
        return self._estado

    @property
    def movimientos(self) -> tuple[Movimiento, ...]:
        return self._movimientos

    def debe_reembolsar(self, d: DesenlaceDeReserva) -> bool:
        return d.desenlace in self._REEMBOLSABLES

    def resolver(self, d: DesenlaceDeReserva, referencia: str = "") -> Dinero:
        """Reembolso total o retención total; una garantía ya resuelta no vuelve a cambiar."""
        if d.id_reserva != self.reserva:
            raise DatosInvalidos("el desenlace es de otra reserva")
        if self._estado is not EstadoGarantia.COBRADA:
            return Dinero(0, self.monto.moneda)
        if self.debe_reembolsar(d):
            self._movimientos += (Movimiento(TipoMovimiento.REEMBOLSO, self.monto, referencia),)
            self._estado = EstadoGarantia.REEMBOLSADA
            return self.monto
        self._estado = EstadoGarantia.RETENIDA
        return Dinero(0, self.monto.moneda)

    def instantanea(self) -> dict:
        return {"id": str(self.id), "reserva": str(self.reserva), "titular": str(self.titular),
                "monto": {"centavos": self.monto.centavos, "moneda": self.monto.moneda},
                "estado": self._estado.name,
                "movimientos": [{"tipo": m.tipo.name, "centavos": m.monto.centavos, "moneda": m.monto.moneda,
                                 "referencia": m.referencia_pasarela} for m in self._movimientos]}

    @classmethod
    def restaurar(cls, d: dict) -> "Garantia":
        return cls(IdGarantia(d["id"]), IdReserva(d["reserva"]), IdTitular(d["titular"]),
                   Dinero(d["monto"]["centavos"], d["monto"]["moneda"]), EstadoGarantia[d["estado"]],
                   tuple(Movimiento(TipoMovimiento[m["tipo"]], Dinero(m["centavos"], m["moneda"]), m["referencia"])
                         for m in d["movimientos"]))
