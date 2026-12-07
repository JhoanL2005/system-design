"""Lista de espera por franja exacta y su oferta con plazo (máquina de estados del PDF 7).

La oferta empieza ABIERTA y termina en uno de tres estados finales: ACEPTADA, EXPIRADA o PERDIDA. El servicio
ListaDeEsperaConPlazo es observador del calendario: cuando una franja se libera se la ofrece al primero de la fila que
puede tomarla, y cuando se ocupa cierra la oferta abierta que la afectaba.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta, date
from enum import Enum
from typing import Callable

from dominio.comun import Franja, IdRecurso, IdSolicitante, NoEncontrado, Rechazado
from dominio.configuracion import Configuracion
from dominio.reservas import AvisoSolicitado, FranjaLiberada, FranjaOcupada, ObservadorDeCalendario


class EstadoOferta(Enum):
    ABIERTA = "abierta"
    ACEPTADA = "aceptada"
    EXPIRADA = "expirada"
    PERDIDA = "perdida"


@dataclass(frozen=True)
class VistaOferta:
    titular: IdSolicitante
    vence_en: datetime
    estado: EstadoOferta


class _Oferta:
    def __init__(self, titular: IdSolicitante, vence_en: datetime, estado: EstadoOferta = EstadoOferta.ABIERTA,
                 motivo: str = ""):
        self.titular = titular
        self.vence_en = vence_en
        self.estado = estado
        self.motivo = motivo

    def vista(self) -> VistaOferta:
        return VistaOferta(self.titular, self.vence_en, self.estado)


class ListaDeEspera:
    def __init__(self, recurso: IdRecurso, unidades: tuple[str, ...], franja: Franja, recurso_reservado: IdRecurso):
        self.recurso = recurso
        self.unidades = tuple(unidades)
        self.franja = franja
        self.recurso_reservado = recurso_reservado
        self._fila: list[IdSolicitante] = []
        self._oferta: _Oferta | None = None

    @property
    def clave(self) -> str:
        return f"{self.recurso}|{'+'.join(self.unidades)}|{self.franja.texto()}"

    @property
    def fila(self) -> tuple[IdSolicitante, ...]:
        return tuple(self._fila)

    @property
    def oferta(self) -> VistaOferta | None:
        return self._oferta.vista() if self._oferta else None

    @property
    def oferta_abierta(self) -> VistaOferta | None:
        return self._oferta.vista() if self._abierta() else None

    def _abierta(self) -> bool:
        return self._oferta is not None and self._oferta.estado is EstadoOferta.ABIERTA

    # ---- transiciones
    def anotar(self, solicitante: IdSolicitante, franja_libre: bool) -> int:
        """Una franja libre sin oferta abierta se reserva directamente; con oferta abierta para otro se hace fila."""
        if franja_libre and not self._abierta():
            raise Rechazado("puede reservarla directamente")
        if solicitante in self._fila or (self._abierta() and self._oferta.titular == solicitante):
            raise Rechazado("ya está en la fila")
        self._fila.append(solicitante)
        return len(self._fila)

    def ofrecer(self, ahora: datetime, plazo: timedelta,
                puede_tomar: Callable[[IdSolicitante], bool]) -> VistaOferta | None:
        """T1: saca de la fila, en orden, a quien no puede tomarla y abre la oferta al primero que sí puede."""
        if self._abierta():
            return None
        while self._fila:
            candidato = self._fila.pop(0)
            if puede_tomar(candidato):
                self._oferta = _Oferta(candidato, ahora + plazo)
                return self._oferta.vista()
        return None

    def aceptar(self, solicitante: IdSolicitante, ahora: datetime) -> None:
        """T2: solo el titular, y solo antes de que venza (verificación perezosa, RF-31)."""
        if not self._abierta() or self._oferta.titular != solicitante:
            raise Rechazado("no tienes una oferta")
        if ahora >= self._oferta.vence_en:
            raise Rechazado("oferta vencida")
        self._oferta.estado = EstadoOferta.ACEPTADA

    def expirar_si_vencio(self, ahora: datetime) -> bool:
        """T3 y T4: la oferta abierta vencida pasa a EXPIRADA; una oferta cerrada no cambia."""
        if self._abierta() and ahora >= self._oferta.vence_en:
            self._oferta.estado = EstadoOferta.EXPIRADA
            return True
        return False

    def perder(self, motivo: str) -> bool:
        """T5 y T6: la franja la tomó otra persona, un bloqueo o el titular ya no puede tomarla."""
        if self._abierta():
            self._oferta.estado = EstadoOferta.PERDIDA
            self._oferta.motivo = motivo
            return True
        return False

    # ---- persistencia
    def instantanea(self) -> dict:
        o = self._oferta
        return {"recurso": str(self.recurso), "unidades": list(self.unidades),
                "franja": {"fecha": self.franja.fecha.isoformat(), "inicio": self.franja.inicio.isoformat(),
                           "duracion_min": self.franja.duracion_min},
                "recurso_reservado": str(self.recurso_reservado), "fila": [str(s) for s in self._fila],
                "oferta": None if o is None else {"titular": str(o.titular), "vence_en": o.vence_en.isoformat(),
                                                  "estado": o.estado.name, "motivo": o.motivo}}

    @classmethod
    def restaurar(cls, d: dict) -> "ListaDeEspera":
        f = d["franja"]
        lista = cls(IdRecurso(d["recurso"]), tuple(d["unidades"]),
                    Franja(date.fromisoformat(f["fecha"]), time.fromisoformat(f["inicio"]), f["duracion_min"]),
                    IdRecurso(d["recurso_reservado"]))
        lista._fila = [IdSolicitante(s) for s in d["fila"]]
        if d["oferta"] is not None:
            o = d["oferta"]
            lista._oferta = _Oferta(IdSolicitante(o["titular"]), datetime.fromisoformat(o["vence_en"]),
                                    EstadoOferta[o["estado"]], o["motivo"])
        return lista


class ListaDeEsperaConPlazo(ObservadorDeCalendario):
    """Servicio de dominio: une los eventos del calendario con las listas de espera (CU-14 y CU-15)."""

    def __init__(self, listas, calendarios, solicitantes, publicador, sede_de, reloj, bitacora):
        self._listas = listas
        self._calendarios = calendarios
        self._solicitantes = solicitantes
        self._publicador = publicador
        self._sede_de = sede_de
        self._reloj = reloj
        self._bitacora = bitacora

    # ---- avisos
    def _avisar(self, lista: ListaDeEspera, destinatario: IdSolicitante, mensaje: str) -> None:
        aviso = AvisoSolicitado(destinatario, self._sede_de(lista.recurso_reservado), mensaje)
        self._publicador.publicar("avisos", aviso.a_mensaje())

    @staticmethod
    def _que(lista: ListaDeEspera) -> str:
        return f"{lista.recurso_reservado} el {lista.franja.texto()}"

    @staticmethod
    def _afecta(lista: ListaDeEspera, unidades: tuple[str, ...], franja: Franja) -> bool:
        return bool(set(lista.unidades) & set(unidades)) and lista.franja.se_solapa_con(franja)

    # ---- observador del calendario
    def al_liberarse(self, e: FranjaLiberada) -> None:
        ahora = self._reloj.ahora()
        calendario = self._calendarios.obtener(e.recurso, e.franja.fecha)
        for lista in self._listas.de_calendario(e.recurso, e.franja.fecha):
            if (self._afecta(lista, e.unidades, e.franja) and lista.oferta_abierta is None and lista.fila
                    and calendario.esta_libre(lista.franja, lista.unidades)):
                self.ofrecer_franja(lista, ahora)

    def al_ocuparse(self, e: FranjaOcupada) -> None:
        ahora = self._reloj.ahora()
        for lista in self._listas.de_calendario(e.recurso, e.franja.fecha):
            oferta = lista.oferta_abierta
            if oferta is None or not self._afecta(lista, e.unidades, e.franja):
                continue
            aviso = None
            if lista.expirar_si_vencio(ahora):
                aviso = f"Venció tu oferta de {self._que(lista)}."
                self._bitacora.registrar(f"  [lista de espera] Oferta de {oferta.titular} para {lista.clave}: expirada")
            elif (e.solicitante == oferta.titular and tuple(e.unidades) == lista.unidades
                  and e.franja == lista.franja):
                lista.aceptar(oferta.titular, ahora)
                self._bitacora.registrar(f"  [lista de espera] Oferta de {oferta.titular} para {lista.clave}: aceptada")
            else:
                lista.perder("ocupada")
                aviso = f"Ya no está disponible {self._que(lista)}: la ocupó otra reserva o un bloqueo."
                self._bitacora.registrar(f"  [lista de espera] Oferta de {oferta.titular} para {lista.clave}: perdida")
            self._listas.guardar(lista)
            if aviso:
                self._avisar(lista, oferta.titular, aviso)

    # ---- operaciones del servicio
    def ofrecer_franja(self, lista: ListaDeEspera, ahora: datetime) -> VistaOferta | None:
        """Ofrece la franja al siguiente que puede tomarla, si sigue libre y no hay otra oferta abierta."""
        if lista.oferta_abierta is not None or not lista.fila or lista.franja.inicio_dt() <= ahora:
            return None
        calendario = self._calendarios.obtener(lista.recurso, lista.franja.fecha)
        if not calendario.esta_libre(lista.franja, lista.unidades):
            return None
        descartados: list[tuple[IdSolicitante, str]] = []

        def puede_tomar(s: IdSolicitante) -> bool:
            """CU-14 paso 4: no suspendido y dentro del límite diario (A-16)."""
            try:
                suspendido = self._solicitantes.obtener(s).esta_suspendido(ahora)
            except NoEncontrado:
                suspendido = True
            if suspendido:
                descartados.append((s, "estás suspendido"))
                return False
            if not calendario.cupo_disponible(s, lista.unidades):
                descartados.append((s, "alcanzaste tu límite diario"))
                return False
            return True

        plazo = Configuracion().plazo_oferta
        oferta = lista.ofrecer(ahora, plazo, puede_tomar)
        self._listas.guardar(lista)
        for s, motivo in descartados:
            self._avisar(lista, s, f"No puedes tomar esta franja ({self._que(lista)}): {motivo} y saliste de la fila.")
        if oferta is not None:
            minutos = int(plazo.total_seconds() // 60)
            self._bitacora.registrar(f"  [lista de espera] Oferta para {lista.clave}: {oferta.titular} hasta {oferta.vence_en:%H:%M}")
            self._avisar(lista, oferta.titular, f"Tienes {minutos} minutos para aceptar {self._que(lista)}.")
        return oferta

    def revisar_vencidas(self, ahora: datetime) -> int:
        """CU-15: expira las ofertas vencidas, guarda, avisa y ofrece al siguiente si la franja sigue libre."""
        vencidas = 0
        for lista in self._listas.con_oferta_abierta():
            titular = lista.oferta_abierta.titular
            if not lista.expirar_si_vencio(ahora):
                continue
            vencidas += 1
            self._listas.guardar(lista)
            self._bitacora.registrar(f"  [lista de espera] Oferta de {titular} para {lista.clave}: expirada")
            self._avisar(lista, titular, f"Venció tu oferta de {self._que(lista)}.")
            self.ofrecer_franja(lista, ahora)
        return vencidas
