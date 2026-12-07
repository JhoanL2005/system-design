"""Value objects y errores compartidos por todos los contextos (kernel compartido)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta


# ---------------------------------------------------------------- errores del dominio
class ErrorDeDominio(Exception):
    """Una regla de negocio impidió la operación. El motivo es str(error)."""


class DatosInvalidos(ErrorDeDominio):
    """Los datos no pueden existir (franja, dinero, bloque u horario inválidos)."""


class NoEncontrado(ErrorDeDominio):
    """Lo pedido no existe o no es de quien lo pide."""


class SinPermiso(ErrorDeDominio):
    """Quien pide la operación no tiene el rol necesario."""


class Rechazado(ErrorDeDominio):
    """La operación es válida pero el estado actual no la permite."""


class PagoRechazado(ErrorDeDominio):
    """El cobro de la garantía no se pudo hacer."""


# ---------------------------------------------------------------- identificadores
@dataclass(frozen=True)
class _Id:
    valor: str

    def __post_init__(self):
        if not isinstance(self.valor, str) or not self.valor.strip():
            raise DatosInvalidos(f"{type(self).__name__} vacío")

    def __str__(self) -> str:
        return self.valor


@dataclass(frozen=True)
class IdRecurso(_Id):
    pass


@dataclass(frozen=True)
class IdReserva(_Id):
    pass


@dataclass(frozen=True)
class IdSolicitante(_Id):
    pass


@dataclass(frozen=True)
class IdGarantia(_Id):
    pass


@dataclass(frozen=True)
class IdTitular(_Id):
    pass


# ---------------------------------------------------------------- sede
@dataclass(frozen=True)
class Sede:
    nombre: str

    def __str__(self) -> str:
        return self.nombre


NORTE = Sede("Norte")
SUR = Sede("Sur")


# ---------------------------------------------------------------- franja horaria
@dataclass(frozen=True)
class Franja:
    """Intervalo [inicio, inicio + duración) dentro de una fecha. Una franja inválida no llega a existir."""
    fecha: date
    inicio: time
    duracion_min: int

    def __post_init__(self):
        if not isinstance(self.duracion_min, int) or isinstance(self.duracion_min, bool) or self.duracion_min <= 0:
            raise DatosInvalidos("franja inválida")
        if not isinstance(self.fecha, date) or not isinstance(self.inicio, time):
            raise DatosInvalidos("franja inválida")
        if self.fin_dt() > datetime.combine(self.fecha, time(0)) + timedelta(days=1):
            raise DatosInvalidos("franja inválida")

    def inicio_dt(self) -> datetime:
        return datetime.combine(self.fecha, self.inicio)

    def fin_dt(self) -> datetime:
        return self.inicio_dt() + timedelta(minutes=self.duracion_min)

    def fin(self) -> time:
        return self.fin_dt().time()

    def se_solapa_con(self, otra: "Franja") -> bool:
        return (self.fecha == otra.fecha and self.inicio_dt() < otra.fin_dt()
                and otra.inicio_dt() < self.fin_dt())

    def texto(self) -> str:
        return f"{self.fecha.isoformat()} {self.inicio:%H:%M}–{self.fin():%H:%M}"


# ---------------------------------------------------------------- dinero
@dataclass(frozen=True)
class Dinero:
    """Monto en centavos de una moneda de 3 letras. Nunca es negativo."""
    centavos: int
    moneda: str = "USD"

    def __post_init__(self):
        if not isinstance(self.centavos, int) or isinstance(self.centavos, bool) or self.centavos < 0:
            raise DatosInvalidos("monto inválido")
        if not (isinstance(self.moneda, str) and len(self.moneda) == 3 and self.moneda.isalpha() and self.moneda.isupper()):
            raise DatosInvalidos("moneda inválida")

    @classmethod
    def desde_texto(cls, texto: str, moneda: str = "USD") -> "Dinero":
        partes = str(texto).strip().split(".")
        if len(partes) > 2 or not all(p.isdigit() for p in partes) or (len(partes) == 2 and len(partes[1]) > 2):
            raise DatosInvalidos("monto inválido")
        decimales = (partes[1] + "00")[:2] if len(partes) == 2 else "00"
        return cls(int(partes[0]) * 100 + int(decimales), moneda)

    def _misma_moneda(self, otro: "Dinero") -> None:
        if otro.moneda != self.moneda:
            raise DatosInvalidos("monedas distintas")

    def sumar(self, otro: "Dinero") -> "Dinero":
        self._misma_moneda(otro)
        return Dinero(self.centavos + otro.centavos, self.moneda)

    def restar(self, otro: "Dinero") -> "Dinero":
        self._misma_moneda(otro)
        if otro.centavos > self.centavos:
            raise DatosInvalidos("monto inválido")
        return Dinero(self.centavos - otro.centavos, self.moneda)

    def texto(self) -> str:
        return f"{self.centavos // 100}.{self.centavos % 100:02d}"

    def __str__(self) -> str:
        return f"{self.moneda} {self.texto()}"


# ---------------------------------------------------------------- reglas de una franja
@dataclass(frozen=True)
class ReglaDeBloques:
    """Duraciones y minutos de inicio que admite un tipo de recurso."""
    duraciones_permitidas: tuple[int, ...]
    minutos_de_inicio: tuple[int, ...]

    def permite(self, franja: Franja) -> bool:
        return (franja.duracion_min in self.duraciones_permitidas and franja.inicio.minute in self.minutos_de_inicio
                and franja.inicio.second == 0)


@dataclass(frozen=True)
class HorarioDeSede:
    apertura: time
    cierre: time

    def contiene(self, franja: Franja) -> bool:
        return (franja.inicio_dt() >= datetime.combine(franja.fecha, self.apertura)
                and franja.fin_dt() <= datetime.combine(franja.fecha, self.cierre))
