"""Adaptador de entrada: la API REST /v1 y /v2 de ReservaU (contrato del plan, D-11).

Cada instancia es sin estado: todo lo que recuerda (reservas, claves de idempotencia, sesiones) vive en los
repositorios y en el almacén compartido, así que el balanceador puede mandar cualquier solicitud a cualquiera.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, time
from urllib.parse import parse_qs, urlsplit

from adaptadores.http import InstanciaCaida, RespuestaHttp, SolicitudHttp
from casos_de_uso.administracion import (BloquearRecursos, CompletarReservasFinalizadas, GenerarReporteSemanal,
                                         GestionarConflictos, ReservarDeFormaRecurrente)
from casos_de_uso.espacios import BuscarEspaciosDisponibles, GestionarEspacios
from casos_de_uso.idempotencia import ProcesadorIdempotente
from casos_de_uso.lista_de_espera import AceptarOferta, ExpirarOfertasVencidas, UnirseAListaDeEspera
from casos_de_uso.notificaciones import EntregarAviso
from casos_de_uso.pagos import CobrarGarantia, ConsultarGarantia, ReembolsarORetenerGarantia
from casos_de_uso.puertos import Bitacora, ProveedorNoDisponible, RespuestaPerdida
from casos_de_uso.reservas import (AnularReserva, CancelarReserva, ConsultarHistorial, ReservarCancha,
                                   ReservarRecurso)
from dominio.comun import (DatosInvalidos, Dinero, ErrorDeDominio, Franja, IdRecurso, IdReserva, IdSolicitante,
                           IdTitular, NoEncontrado, NORTE, PagoRechazado, Rechazado, SinPermiso, SUR)
from dominio.espacios import EstadoOperativo, NivelEspacial, TipoRecurso
from dominio.recurrente import ReservaRecurrenteBuilder
from dominio.reservas import EstadoReserva, PlantillaDeBloqueo, VistaReserva


@dataclass
class CasosDeUso:
    """Los casos de uso que comparten las 3 instancias."""
    buscar: BuscarEspaciosDisponibles
    gestionar: GestionarEspacios
    reservar_cancha: ReservarCancha
    reservar_recurso: ReservarRecurso
    cancelar: CancelarReserva
    anular: AnularReserva
    historial: ConsultarHistorial
    recurrente: ReservarDeFormaRecurrente
    unirse: UnirseAListaDeEspera
    aceptar: AceptarOferta
    expirar: ExpirarOfertasVencidas
    bloquear: BloquearRecursos
    conflictos: GestionarConflictos
    reporte: GenerarReporteSemanal
    completar: CompletarReservasFinalizadas
    cobrar: CobrarGarantia
    consultar_garantia: ConsultarGarantia
    reembolsar: ReembolsarORetenerGarantia
    entregar: EntregarAviso


ERRORES = ((PagoRechazado, 402), (DatosInvalidos, 400), (SinPermiso, 403), (NoEncontrado, 404), (Rechazado, 409))
CLAVE_OBLIGATORIA = {("POST", "/v2/reservas"), ("POST", "/v2/lista-de-espera/aceptacion"), ("POST", "/v2/pagos")}
CANCHAS = (TipoRecurso.CANCHA, TipoRecurso.MEDIA_CANCHA)
SEDES = {"Norte": NORTE, "Sur": SUR}
PUBLICO = "publico"
ADMIN = ("administrador",)
SUPERVISION = ("administrador", "coordinador")


@dataclass(frozen=True)
class _Peticion:
    """Lo que un manejador necesita de una solicitud; vive solo mientras se atiende."""
    usuario: IdSolicitante
    rol: str
    cuerpo: dict
    consulta: dict
    grupos: tuple

    @property
    def supervisa(self) -> bool:
        return self.rol in SUPERVISION


# ---------------------------------------------------------------- lectura y escritura del JSON
def _campo(datos: dict, nombre: str):
    if not isinstance(datos, dict) or nombre not in datos:
        raise DatosInvalidos(f"falta el campo {nombre}")
    return datos[nombre]


def _fecha(texto) -> date:
    try:
        return date.fromisoformat(str(texto))
    except ValueError:
        raise DatosInvalidos(f"fecha inválida: {texto}") from None


def _hora(texto) -> time:
    if not re.fullmatch(r"\d{2}:\d{2}", str(texto)):
        raise DatosInvalidos(f"hora inválida: {texto}")
    try:
        return time.fromisoformat(str(texto))
    except ValueError:
        raise DatosInvalidos(f"hora inválida: {texto}") from None


def _entero(valor) -> int:
    if isinstance(valor, bool) or not (isinstance(valor, int) or re.fullmatch(r"-?\d+", str(valor))):
        raise DatosInvalidos(f"se esperaba un entero: {valor}")
    return int(valor)


def _enum(clase, texto):
    try:
        return clase[str(texto).upper().replace(" ", "_")]
    except KeyError:
        raise DatosInvalidos(f"valor inválido: {texto}") from None


def _franja(version: str, datos: dict) -> Franja:
    """/v1 usa una hora entera y 60 min; /v2, inicio HH:MM y duración (A-20)."""
    fecha = _fecha(_campo(datos, "fecha"))
    if version == "1":
        hora = _entero(_campo(datos, "hora"))
        if not 0 <= hora <= 23:
            raise DatosInvalidos("franja inválida")
        return Franja(fecha, time(hora), 60)
    return Franja(fecha, _hora(_campo(datos, "inicio")), _entero(_campo(datos, "duracion_min")))


def reserva_v2(v: VistaReserva) -> dict:
    return {"id": str(v.id), "recurso": str(v.recurso), "fecha": v.franja.fecha.isoformat(),
            "inicio": f"{v.franja.inicio:%H:%M}", "duracion_min": v.franja.duracion_min,
            "fin": f"{v.franja.fin():%H:%M}", "estado": v.estado.value, "tipo": v.tipo,
            "requiere_garantia": v.requiere_garantia}


def reserva_v1(v: VistaReserva) -> dict:
    """La hora de /v1 es un entero truncado; inicio y duración son campos aditivos (A-20)."""
    return {"id": str(v.id), "recurso": str(v.recurso), "fecha": v.franja.fecha.isoformat(),
            "hora": v.franja.inicio.hour, "inicio": f"{v.franja.inicio:%H:%M}",
            "duracion_min": v.franja.duracion_min, "estado": v.estado.value}


FORMATOS = {"1": reserva_v1, "2": reserva_v2}


class ApiReservaU:
    def __init__(self, nombre: str, casos: CasosDeUso, idempotencia: ProcesadorIdempotente,
                 directorio: dict[str, str], bitacora: Bitacora):
        self._nombre = nombre
        self._casos = casos
        self._idempotencia = idempotencia
        self._directorio = directorio
        self._bitacora = bitacora
        self._viva = True
        self._caer_tras_procesar = False
        self._rutas = [(metodo, re.compile(patron), manejador, roles) for metodo, patron, manejador, roles in (
            ("GET", r"^/salud$", self._salud, PUBLICO),
            ("GET", r"^/v(1|2)/disponibilidad$", self._disponibilidad, None),
            ("POST", r"^/v(1|2)/reservas$", self._reservar, None),
            ("GET", r"^/v(1|2)/reservas/([^/]+)$", self._reserva, None),
            ("GET", r"^/v(1|2)/mis-reservas$", self._mis_reservas, None),
            ("POST", r"^/v(1|2)/reservas/([^/]+)/cancelacion$", self._cancelar, None),
            ("POST", r"^/v2/reservas-recurrentes$", self._recurrente, None),
            ("POST", r"^/v2/lista-de-espera$", self._unirse, None),
            ("POST", r"^/v2/lista-de-espera/aceptacion$", self._aceptar, None),
            ("POST", r"^/v2/pagos$", self._pagar, None),
            ("GET", r"^/v2/garantias/([^/]+)$", self._garantia, None),
            ("GET", r"^/v2/cargos$", self._cargos, None),
            ("POST", r"^/v2/admin/espacios$", self._agregar_espacio, ADMIN),
            ("POST", r"^/v2/admin/espacios/([^/]+)/estado$", self._estado_espacio, ADMIN),
            ("POST", r"^/v2/admin/espacios/([^/]+)/baja$", self._baja, ADMIN),
            ("POST", r"^/v2/admin/bloqueos$", self._bloquear, ADMIN),
            ("POST", r"^/v2/admin/reservas/([^/]+)/anulacion$", self._anular, ADMIN),
            ("GET", r"^/v2/admin/conflictos$", self._conflictos, ADMIN),
            ("POST", r"^/v2/admin/conflictos/([^/]+)/resolucion$", self._resolver, ADMIN),
            ("GET", r"^/v2/admin/reporte-semanal$", self._reporte, SUPERVISION),
        )]

    # ---- control de la simulación
    @property
    def nombre(self) -> str:
        return self._nombre

    @property
    def viva(self) -> bool:
        return self._viva

    def caer(self) -> None:
        self._viva = False

    def levantar(self) -> None:
        self._viva = True

    def caer_tras_procesar(self) -> None:
        self._caer_tras_procesar = True

    # ---- atención
    def atender(self, sol: SolicitudHttp) -> RespuestaHttp:
        if not self._viva:
            raise InstanciaCaida(self._nombre)
        respuesta = self._procesar(sol)
        if self._caer_tras_procesar:
            self._caer_tras_procesar = False
            self._viva = False
            self._bitacora.registrar(f"  [{self._nombre}] procesó la solicitud y se cayó antes de responder")
            raise InstanciaCaida(self._nombre)
        return respuesta

    def _procesar(self, sol: SolicitudHttp) -> RespuestaHttp:
        partes = urlsplit(sol.ruta)
        ruta = partes.path
        consulta = {k: v[-1] for k, v in parse_qs(partes.query).items()}
        for metodo, patron, manejador, roles in self._rutas:
            coincidencia = patron.match(ruta)
            if coincidencia and metodo == sol.metodo:
                break
        else:
            return RespuestaHttp(404, {"error": "ruta inexistente"})
        if roles == PUBLICO:
            return RespuestaHttp(*manejador(None))
        usuario = sol.cabeceras.get("Autorizacion")
        rol = self._directorio.get(usuario) if usuario else None
        if rol is None:
            return RespuestaHttp(401, {"error": "falta la cabecera Autorizacion o el usuario no existe"})
        if roles and rol not in roles:
            return RespuestaHttp(403, {"error": "sin permiso"})
        clave = sol.cabeceras.get("Idempotency-Key")
        if (sol.metodo, ruta) in CLAVE_OBLIGATORIA and not clave:
            return RespuestaHttp(400, {"error": "falta la cabecera Idempotency-Key"})
        peticion = _Peticion(IdSolicitante(usuario), rol, sol.cuerpo or {}, consulta, coincidencia.groups())

        def operar() -> tuple[int, dict]:
            return self._ejecutar(manejador, peticion)

        if clave and sol.metodo == "POST":
            return RespuestaHttp(*self._idempotencia.ejecutar(f"{usuario} POST {ruta}", clave, sol.cuerpo or {}, operar))
        return RespuestaHttp(*operar())

    @staticmethod
    def _ejecutar(manejador, peticion: _Peticion) -> tuple[int, dict]:
        try:
            return manejador(peticion)
        except (RespuestaPerdida, ProveedorNoDisponible):
            return 503, {"error": "un servicio externo no respondió; reintenta con la misma Idempotency-Key"}
        except ErrorDeDominio as error:
            for tipo, estado in ERRORES:
                if isinstance(error, tipo):
                    return estado, {"error": str(error)}
            raise

    # ---- manejadores: devuelven (estado, cuerpo)
    def _salud(self, _p) -> tuple[int, dict]:
        return 200, {"estado": "ok", "instancia": self._nombre}

    def _disponibilidad(self, p: _Peticion) -> tuple[int, dict]:
        version = p.grupos[0]
        nodo = IdRecurso(str(_campo(p.consulta, "nodo")))
        franja = _franja(version, p.consulta)
        libres = [str(x) for x in self._casos.buscar.ejecutar(nodo, franja)]
        cuerpo = {"nodo": str(nodo), "fecha": franja.fecha.isoformat()}
        if version == "1":
            cuerpo["hora"] = franja.inicio.hour
        else:
            cuerpo.update(inicio=f"{franja.inicio:%H:%M}", duracion_min=franja.duracion_min)
        return 200, {**cuerpo, "libres": libres}

    def _reservar(self, p: _Peticion) -> tuple[int, dict]:
        version = p.grupos[0]
        recurso = IdRecurso(str(_campo(p.cuerpo, "recurso")))
        franja = _franja(version, p.cuerpo)
        caso = (self._casos.reservar_cancha if self._casos.gestionar.tipo_de(recurso) in CANCHAS
                else self._casos.reservar_recurso)
        vista = caso.ejecutar(p.usuario, recurso, franja)
        return (202 if vista.estado is EstadoReserva.EN_CONFLICTO else 201), FORMATOS[version](vista)

    def _reserva(self, p: _Peticion) -> tuple[int, dict]:
        version, id = p.grupos
        vista = self._casos.historial.reserva(IdReserva(id), None if p.supervisa else p.usuario)
        return 200, FORMATOS[version](vista)

    def _mis_reservas(self, p: _Peticion) -> tuple[int, dict]:
        formato = FORMATOS[p.grupos[0]]
        return 200, {k: [formato(v) for v in lista] for k, lista in self._casos.historial.ejecutar(p.usuario).items()}

    def _cancelar(self, p: _Peticion) -> tuple[int, dict]:
        desenlace = self._casos.cancelar.ejecutar(IdReserva(p.grupos[1]), p.usuario)
        return 200, {"resultado": desenlace.value}

    def _recurrente(self, p: _Peticion) -> tuple[int, dict]:
        d = p.cuerpo
        constructor = ReservaRecurrenteBuilder(IdRecurso(str(_campo(d, "recurso"))), _fecha(_campo(d, "fecha_inicio")),
                                               _hora(_campo(d, "inicio")), _entero(_campo(d, "duracion_min")))
        constructor.semanas(_entero(_campo(d, "semanas")))
        if d.get("equipo"):
            constructor.equipo(IdRecurso(str(d["equipo"])))
        if d.get("notas"):
            constructor.notas(str(d["notas"]))
        vistas = self._casos.recurrente.ejecutar(p.usuario, constructor.build())
        return 201, {"reservas": [reserva_v2(v) for v in vistas]}

    def _unirse(self, p: _Peticion) -> tuple[int, dict]:
        posicion = self._casos.unirse.ejecutar(p.usuario, IdRecurso(str(_campo(p.cuerpo, "recurso"))),
                                               _franja("2", p.cuerpo))
        return 201, {"posicion": posicion}

    def _aceptar(self, p: _Peticion) -> tuple[int, dict]:
        vista = self._casos.aceptar.ejecutar(p.usuario, IdRecurso(str(_campo(p.cuerpo, "recurso"))),
                                             _franja("2", p.cuerpo))
        return 201, reserva_v2(vista)

    def _pagar(self, p: _Peticion) -> tuple[int, dict]:
        titular = str(_campo(p.cuerpo, "titular"))
        if titular != str(p.usuario) and p.rol not in ADMIN:
            raise SinPermiso("solo puedes pagar con tu propia tarjeta")
        garantia = self._casos.cobrar.ejecutar(IdReserva(str(_campo(p.cuerpo, "reserva"))), IdTitular(titular),
                                               Dinero.desde_texto(str(_campo(p.cuerpo, "monto"))))
        return 201, {"garantia": str(garantia.id), "reserva": str(garantia.reserva), "estado": garantia.estado.value,
                     "monto": garantia.monto.texto()}

    def _garantia(self, p: _Peticion) -> tuple[int, dict]:
        garantia = self._casos.consultar_garantia.de_reserva(IdReserva(p.grupos[0]))
        if str(garantia.titular) != str(p.usuario) and not p.supervisa:
            raise NoEncontrado("garantía inexistente")
        return 200, {"garantia": str(garantia.id), "estado": garantia.estado.value,
                     "movimientos": [{"tipo": m.tipo.value, "monto": m.monto.texto()} for m in garantia.movimientos]}

    def _cargos(self, p: _Peticion) -> tuple[int, dict]:
        titular = str(p.consulta.get("titular", p.usuario))
        if titular != str(p.usuario) and not p.supervisa:
            raise SinPermiso("solo puedes ver tus propios cargos")
        cargos = self._casos.consultar_garantia.cargos_de(IdTitular(titular))
        return 200, {"titular": titular, "cargos": [{"reserva": str(r), "monto": m.texto()} for r, m in cargos]}

    def _agregar_espacio(self, p: _Peticion) -> tuple[int, dict]:
        d = p.cuerpo
        padre, codigo = IdRecurso(str(_campo(d, "padre"))), IdRecurso(str(_campo(d, "codigo")))
        nombre = str(_campo(d, "nombre"))
        if "tipo" in d:
            self._casos.gestionar.agregar_recurso(padre, codigo, nombre, _enum(TipoRecurso, d["tipo"]))
        else:
            self._casos.gestionar.agregar_agrupacion(padre, codigo, nombre, _enum(NivelEspacial, _campo(d, "nivel")))
        return 201, {"codigo": str(codigo)}

    def _estado_espacio(self, p: _Peticion) -> tuple[int, dict]:
        estado = _enum(EstadoOperativo, _campo(p.cuerpo, "estado"))
        self._casos.gestionar.cambiar_estado(IdRecurso(p.grupos[0]), estado)
        return 200, {"codigo": p.grupos[0], "estado": estado.name}

    def _baja(self, p: _Peticion) -> tuple[int, dict]:
        self._casos.gestionar.dar_de_baja(IdRecurso(p.grupos[0]))
        return 200, {"codigo": p.grupos[0]}

    def _bloquear(self, p: _Peticion) -> tuple[int, dict]:
        d = p.cuerpo
        plantilla = PlantillaDeBloqueo(str(_campo(d, "motivo")), _hora(_campo(d, "inicio")),
                                       _entero(_campo(d, "duracion_min")), tuple(str(e) for e in d.get("equipo", [])))
        anuladas = self._casos.bloquear.ejecutar(plantilla, [IdRecurso(str(r)) for r in _campo(d, "recursos")],
                                                 [_fecha(f) for f in _campo(d, "fechas")])
        return 201, {"anuladas": [str(v.id) for v in anuladas]}

    def _anular(self, p: _Peticion) -> tuple[int, dict]:
        desenlace = self._casos.anular.ejecutar(IdReserva(p.grupos[0]), str(_campo(p.cuerpo, "motivo")))
        return 200, {"resultado": desenlace.value}

    def _conflictos(self, p: _Peticion) -> tuple[int, dict]:
        pendientes = self._casos.conflictos.pendientes(_fecha(_campo(p.consulta, "desde")),
                                                       _fecha(_campo(p.consulta, "hasta")))
        return 200, {"conflictos": [reserva_v2(v) for v in pendientes]}

    def _resolver(self, p: _Peticion) -> tuple[int, dict]:
        anuladas = self._casos.conflictos.resolver(IdReserva(p.grupos[0]))
        return 200, {"anuladas": [str(v.id) for v in anuladas]}

    def _reporte(self, p: _Peticion) -> tuple[int, dict]:
        sede = SEDES.get(str(_campo(p.consulta, "sede")))
        if sede is None:
            raise DatosInvalidos("sede inválida")
        return 200, self._casos.reporte.ejecutar(sede, _fecha(_campo(p.consulta, "desde")))
