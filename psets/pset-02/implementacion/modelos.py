"""ReservaU - modelo de dominio y patrones de diseño (PSet 2).

Las reglas de negocio viven en las entidades y en las estrategias; la Facade solo
coordina subsistemas. Los números de las reglas (hora límite, ventanas, límite de
No-Shows, días de suspensión y rango de semanas) viven únicamente en Configuracion.
"""
import copy
import threading
from abc import ABC, abstractmethod
from datetime import date, datetime, time, timedelta
from enum import Enum


_lock_salida = threading.Lock()


def informar(mensaje: str):
    """Imprime una línea completa; evita que dos hilos mezclen sus mensajes."""
    with _lock_salida:
        print(mensaje)


# ==========================================
# 1. SINGLETON (Configuración central) - RNF-05
# ==========================================
class Configuracion:
    """Único lugar donde viven los valores de las reglas.

    El doble chequeo con Lock evita que dos hilos (escenario 7) creen dos
    instancias distintas la primera vez que se pide la configuración.
    """

    _instancia = None
    _lock_creacion = threading.Lock()

    def __new__(cls):
        if cls._instancia is None:
            with cls._lock_creacion:
                if cls._instancia is None:
                    instancia = super().__new__(cls)
                    instancia._cargar_valores_por_defecto()
                    cls._instancia = instancia
        return cls._instancia

    def _cargar_valores_por_defecto(self):
        self.hora_limite_prioridad = 18           # RF-03
        self.ventana_estudiante = timedelta(hours=2)   # RF-05
        self.ventana_capitan = timedelta(hours=24)     # RF-05
        self.limite_no_shows = 3                  # RF-16
        self.dias_suspension = 7                  # RF-16
        self.semanas_min_recurrente = 2           # RF-10
        self.semanas_max_recurrente = 8           # RF-10


class ResultadoCancelacion(Enum):
    ESTANDAR = "estándar (sin penalidad)"
    NO_SHOW = "No-Show"


class EstadoReserva(Enum):
    PENDIENTE = "Pendiente"
    EN_CONFLICTO = "En conflicto"
    CANCELADA = "Cancelada"
    NO_SHOW = "No-Show"
    ANULADA_POR_ADMINISTRACION = "Anulada por administración"


# ==========================================
# 2. STRATEGY (Prioridad y cancelación)
# ==========================================
class ReglaPrioridad(ABC):
    @abstractmethod
    def tiene_prioridad(self, hora_inicio: datetime) -> bool: ...


class SinPrioridad(ReglaPrioridad):
    def tiene_prioridad(self, hora_inicio: datetime) -> bool:
        return False


class PrioridadAntesDeHoraLimite(ReglaPrioridad):
    def tiene_prioridad(self, hora_inicio: datetime) -> bool:
        return hora_inicio.hour < Configuracion().hora_limite_prioridad


class PoliticaCancelacion(ABC):
    @abstractmethod
    def evaluar_penalidad(self, hora_actual: datetime, hora_inicio: datetime) -> ResultadoCancelacion: ...


def _clasificar(hora_actual: datetime, hora_inicio: datetime, ventana: timedelta) -> ResultadoCancelacion:
    """RNF-01: se penaliza cuando t_cancelacion > t_inicio - ventana."""
    if hora_inicio - hora_actual < ventana:
        return ResultadoCancelacion.NO_SHOW
    return ResultadoCancelacion.ESTANDAR


class CancelacionEstudiante(PoliticaCancelacion):
    def evaluar_penalidad(self, hora_actual, hora_inicio):
        return _clasificar(hora_actual, hora_inicio, Configuracion().ventana_estudiante)


class CancelacionCapitan(PoliticaCancelacion):
    def evaluar_penalidad(self, hora_actual, hora_inicio):
        return _clasificar(hora_actual, hora_inicio, Configuracion().ventana_capitan)


class AnulacionAdministrativa(PoliticaCancelacion):
    """RF-14: la anulación administrativa nunca genera No-Show."""

    def evaluar_penalidad(self, hora_actual, hora_inicio):
        return ResultadoCancelacion.ESTANDAR


# ==========================================
# 3. ENTIDADES DE DOMINIO
# ==========================================
class Usuario(ABC):
    def __init__(self, id_usuario: str, nombre: str, regla_prioridad: ReglaPrioridad):
        self.id_usuario = id_usuario
        self.nombre = nombre
        self.regla_prioridad = regla_prioridad
        self.fechas_no_show: list[datetime] = []
        self.suspendido_hasta: datetime | None = None

    def tiene_prioridad(self, hora_inicio: datetime) -> bool:
        return self.regla_prioridad.tiene_prioridad(hora_inicio)

    # --- No-Shows y suspensión (RF-15, RF-16) ---
    def no_shows_del_mes(self, fecha: datetime) -> int:
        return sum(1 for f in self.fechas_no_show if (f.year, f.month) == (fecha.year, fecha.month))

    def registrar_no_show(self, fecha: datetime) -> bool:
        """Registra el No-Show; devuelve True si con él el usuario queda suspendido."""
        self.fechas_no_show.append(fecha)
        config = Configuracion()
        if self.no_shows_del_mes(fecha) >= config.limite_no_shows:
            self.suspender(fecha, config.dias_suspension)
            return True
        return False

    def suspender(self, desde: datetime, dias: int):
        self.suspendido_hasta = desde + timedelta(days=dias)

    def esta_suspendido(self, ahora: datetime) -> bool:
        return self.suspendido_hasta is not None and ahora < self.suspendido_hasta

    # --- Capacidades del rol: polimorfismo en vez de condicionales por rol (RNF-02) ---
    def creador_de_reservas(self) -> "ReservaCreator":
        """Único punto donde se decide el tipo de reserva (RF-13): cada rol declara su creador."""
        return CreadorReservaRegular()

    def puede_reservar_recurrente(self) -> bool:
        return False

    def puede_administrar(self) -> bool:
        return False


class Estudiante(Usuario):
    def __init__(self, id_usuario: str, nombre: str):
        super().__init__(id_usuario, nombre, SinPrioridad())


class Capitan(Usuario):
    def __init__(self, id_usuario: str, nombre: str):
        super().__init__(id_usuario, nombre, PrioridadAntesDeHoraLimite())

    def creador_de_reservas(self) -> "ReservaCreator":
        return CreadorReservaEquipoOficial()

    def puede_reservar_recurrente(self) -> bool:
        return True


class Administrador(Usuario):
    def __init__(self, id_usuario: str, nombre: str):
        super().__init__(id_usuario, nombre, SinPrioridad())

    def puede_administrar(self) -> bool:
        return True


class Cancha:
    def __init__(self, codigo: str, sede: str):
        self.codigo = codigo
        self.sede = sede


class Reserva(ABC):
    """Producto del Factory Method. La política se fija al crearla y no cambia (A-2)."""

    TIPO = "Reserva"
    _ESTADO_SEGUN_RESULTADO = {
        ResultadoCancelacion.ESTANDAR: EstadoReserva.CANCELADA,
        ResultadoCancelacion.NO_SHOW: EstadoReserva.NO_SHOW,
    }

    def __init__(self, codigo: str, cancha: Cancha, solicitante: Usuario,
                 fecha_hora: datetime, politica: PoliticaCancelacion):
        self.codigo = codigo
        self.cancha = cancha
        self.solicitante = solicitante
        self.fecha_hora = fecha_hora
        self.politica = politica
        self.politica_anulacion: PoliticaCancelacion = AnulacionAdministrativa()
        self.estado = EstadoReserva.PENDIENTE
        self.equipo_prestado: str | None = None
        self.notas_conserje: str | None = None
        self.motivo_anulacion: str | None = None

    def pertenece_a(self, usuario: Usuario) -> bool:
        return self.solicitante is usuario

    def admite_cambios(self, ahora: datetime) -> bool:
        """Solo una reserva pendiente que aún no inicia se puede cancelar o anular (ME-01)."""
        return self.estado is EstadoReserva.PENDIENTE and ahora < self.fecha_hora

    def cancelar(self, ahora: datetime) -> ResultadoCancelacion:
        """CU-02/CU-04: la política que recibió al crearse decide; Reserva no pregunta quién la creó."""
        resultado = self.politica.evaluar_penalidad(ahora, self.fecha_hora)
        self.estado = self._ESTADO_SEGUN_RESULTADO[resultado]
        return resultado

    def anular(self, motivo: str, ahora: datetime) -> ResultadoCancelacion:
        """CU-09: aplica la política de anulación administrativa sin tocar self.politica."""
        resultado = self.politica_anulacion.evaluar_penalidad(ahora, self.fecha_hora)
        self.estado = EstadoReserva.ANULADA_POR_ADMINISTRACION
        self.motivo_anulacion = motivo
        return resultado

    def marcar_en_conflicto(self):
        self.estado = EstadoReserva.EN_CONFLICTO

    def confirmar(self):
        self.estado = EstadoReserva.PENDIENTE


class ReservaRegular(Reserva):
    TIPO = "Regular"

    def __init__(self, codigo, cancha, solicitante, fecha_hora):
        super().__init__(codigo, cancha, solicitante, fecha_hora, CancelacionEstudiante())


class ReservaEquipoOficial(Reserva):
    TIPO = "Equipo oficial"

    def __init__(self, codigo, cancha, solicitante, fecha_hora):
        super().__init__(codigo, cancha, solicitante, fecha_hora, CancelacionCapitan())


# ==========================================
# 4. ABSTRACT FACTORY (Sedes) - RF-20, RF-21, RF-22, RNF-06
# ==========================================
class ValidadorHorario(ABC):
    @abstractmethod
    def es_valido(self, hora: datetime) -> bool: ...


class Notificador(ABC):
    @abstractmethod
    def notificar(self, mensaje: str): ...


class FabricaSede(ABC):
    @abstractmethod
    def crear_validador(self) -> ValidadorHorario: ...

    @abstractmethod
    def crear_notificador(self) -> Notificador: ...


class FabricaNorte(FabricaSede):
    class ValidadorNorte(ValidadorHorario):
        def es_valido(self, hora: datetime) -> bool:
            return 6 <= hora.hour < 22

    class NotificadorNorte(Notificador):
        def notificar(self, mensaje: str):
            informar(f"[Correo Institucional - Norte] {mensaje}")

    def crear_validador(self):
        return self.ValidadorNorte()

    def crear_notificador(self):
        return self.NotificadorNorte()


class FabricaSur(FabricaSede):
    class ValidadorSur(ValidadorHorario):
        def es_valido(self, hora: datetime) -> bool:
            return 7 <= hora.hour < 23

    class NotificadorSur(Notificador):
        def notificar(self, mensaje: str):
            informar(f"[SMS - Sur] {mensaje}")

    def crear_validador(self):
        return self.ValidadorSur()

    def crear_notificador(self):
        return self.NotificadorSur()


# Agregar una sede = escribir su fábrica y registrarla aquí (RNF-07).
FABRICAS_POR_SEDE: dict[str, FabricaSede] = {"Norte": FabricaNorte(), "Sur": FabricaSur()}


def fabrica_de(cancha: Cancha) -> FabricaSede:
    try:
        return FABRICAS_POR_SEDE[cancha.sede]
    except KeyError:
        raise ValueError(f"Sede desconocida: {cancha.sede}") from None


# ==========================================
# 5. FACTORY METHOD - RF-13, RNF-07
# ==========================================
class ReservaCreator(ABC):
    """Creator: define el factory method y la operación que lo usa."""

    def nueva_reserva(self, codigo: str, cancha: Cancha, solicitante: Usuario, fecha_hora: datetime,
                      equipo_prestado: str | None = None, notas_conserje: str | None = None) -> Reserva:
        reserva = self.crear_reserva(codigo, cancha, solicitante, fecha_hora)
        reserva.equipo_prestado = equipo_prestado
        reserva.notas_conserje = notas_conserje
        return reserva

    @abstractmethod
    def crear_reserva(self, codigo: str, cancha: Cancha, solicitante: Usuario, fecha_hora: datetime) -> Reserva:
        """Factory method: cada creador concreto decide qué subclase de Reserva instanciar."""


class CreadorReservaRegular(ReservaCreator):
    def crear_reserva(self, codigo, cancha, solicitante, fecha_hora) -> Reserva:
        return ReservaRegular(codigo, cancha, solicitante, fecha_hora)


class CreadorReservaEquipoOficial(ReservaCreator):
    def crear_reserva(self, codigo, cancha, solicitante, fecha_hora) -> Reserva:
        return ReservaEquipoOficial(codigo, cancha, solicitante, fecha_hora)


# ==========================================
# 6. BUILDER (Reserva recurrente) - RF-10, RF-11
# ==========================================
class ReservaRecurrente:
    """Producto del Builder: N semanas con los mismos datos opcionales (A-8)."""

    def __init__(self, cancha: Cancha, solicitante: Usuario, fecha_inicio: datetime, semanas: int,
                 equipo_prestado: str | None, notas_conserje: str | None):
        self.cancha = cancha
        self.solicitante = solicitante
        self.fecha_inicio = fecha_inicio
        self.semanas = semanas
        self.equipo_prestado = equipo_prestado
        self.notas_conserje = notas_conserje

    def fechas(self) -> list[datetime]:
        return [self.fecha_inicio + timedelta(weeks=i) for i in range(self.semanas)]

    def generar_ocurrencias(self, codigo_base: str) -> list[Reserva]:
        creador = self.solicitante.creador_de_reservas()
        return [
            creador.nueva_reserva(f"{codigo_base}-S{i}", self.cancha, self.solicitante, fecha,
                                  self.equipo_prestado, self.notas_conserje)
            for i, fecha in enumerate(self.fechas(), start=1)
        ]


class ReservaRecurrenteBuilder:
    """Datos obligatorios en el constructor; opcionales con métodos encadenables."""

    def __init__(self, cancha: Cancha, solicitante: Usuario, fecha_inicio: datetime):
        self._cancha = cancha
        self._solicitante = solicitante
        self._fecha_inicio = fecha_inicio
        self._semanas = Configuracion().semanas_min_recurrente  # A-6
        self._equipo_prestado: str | None = None
        self._notas_conserje: str | None = None

    def set_semanas(self, n: int) -> "ReservaRecurrenteBuilder":
        config = Configuracion()
        if not config.semanas_min_recurrente <= n <= config.semanas_max_recurrente:
            raise ValueError(
                f"número de semanas fuera de rango ({n}; permitido "
                f"{config.semanas_min_recurrente} a {config.semanas_max_recurrente})"
            )
        self._semanas = n
        return self

    def set_equipo_prestado(self, equipo: str) -> "ReservaRecurrenteBuilder":
        self._equipo_prestado = equipo
        return self

    def set_notas(self, notas: str) -> "ReservaRecurrenteBuilder":
        self._notas_conserje = notas
        return self

    def build(self) -> ReservaRecurrente:
        return ReservaRecurrente(self._cancha, self._solicitante, self._fecha_inicio, self._semanas,
                                 self._equipo_prestado, self._notas_conserje)


# ==========================================
# 7. PROTOTYPE (Plantilla de bloqueo) - RF-17, RF-18
# ==========================================
class Bloqueo:
    def __init__(self, motivo: str, hora_inicio: time, equipo_montaje: list[str]):
        self.motivo = motivo
        self.hora_inicio = hora_inicio
        self.equipo_montaje = equipo_montaje   # lista mutable: por eso el clon usa deepcopy
        self.cancha: Cancha | None = None
        self.fecha_hora: datetime | None = None

    def clonar(self, cancha: Cancha, fecha: date) -> "Bloqueo":
        """Copia profunda: el clon no comparte la lista de equipo con la plantilla."""
        clon = copy.deepcopy(self)
        clon.cancha = cancha
        clon.fecha_hora = datetime.combine(fecha, self.hora_inicio)
        return clon


# ==========================================
# 8. SUBSISTEMA CALENDARIO
# ==========================================
class Calendario:
    """Ocupación por (cancha, inicio de franja) e índice de reservas por código.

    No sincroniza por sí mismo: la Facade lo usa siempre dentro de su RLock.
    """

    def __init__(self):
        self._reservas_activas: dict[tuple[str, datetime], Reserva] = {}
        self._bloqueos: dict[tuple[str, datetime], Bloqueo] = {}
        self._por_codigo: dict[str, Reserva] = {}

    @staticmethod
    def _clave(cancha: Cancha, fecha_hora: datetime) -> tuple[str, datetime]:
        return (cancha.codigo, fecha_hora)

    def esta_libre(self, cancha: Cancha, fecha_hora: datetime) -> bool:
        clave = self._clave(cancha, fecha_hora)
        return clave not in self._reservas_activas and clave not in self._bloqueos

    def reserva_en(self, cancha: Cancha, fecha_hora: datetime) -> Reserva | None:
        return self._reservas_activas.get(self._clave(cancha, fecha_hora))

    def registrar(self, reserva: Reserva):
        self._reservas_activas[self._clave(reserva.cancha, reserva.fecha_hora)] = reserva
        self._por_codigo[reserva.codigo] = reserva

    def indexar(self, reserva: Reserva):
        """Guarda una reserva que todavía no ocupa la franja (p. ej. en conflicto)."""
        self._por_codigo[reserva.codigo] = reserva

    def liberar(self, reserva: Reserva):
        clave = self._clave(reserva.cancha, reserva.fecha_hora)
        if self._reservas_activas.get(clave) is reserva:
            del self._reservas_activas[clave]

    def colocar_bloqueo(self, bloqueo: Bloqueo):
        self._bloqueos[self._clave(bloqueo.cancha, bloqueo.fecha_hora)] = bloqueo

    def buscar(self, codigo: str) -> Reserva | None:
        return self._por_codigo.get(codigo)


# ==========================================
# 9. FACADE Y CONCURRENCIA
# ==========================================
class ReservaFacade:
    """Punto de entrada único. Coordina subsistemas; las reglas viven en el dominio."""

    def __init__(self):
        self._calendario = Calendario()
        self._historial: list[Reserva] = []
        self._conflictos: list[Reserva] = []
        # Bloqueo pesimista: verificar + registrar es indivisible. Reentrante porque CU-07 y
        # CU-08 llaman a anular_reserva (CU-09) cuando ya tienen el lock.
        self._lock = threading.RLock()

    # ---------- CU-01 Reservar cancha ----------
    def reservar_cancha(self, codigo_reserva: str, cancha: Cancha, solicitante: Usuario,
                        fecha_hora: datetime, ahora: datetime | None = None) -> bool:
        ahora = ahora or datetime.now()
        if solicitante.esta_suspendido(ahora):
            informar(f"Rechazo {codigo_reserva}: solicitante suspendido ({solicitante.nombre}, "
                     f"hasta {solicitante.suspendido_hasta:%Y-%m-%d %H:%M}).")
            return False

        fabrica = fabrica_de(cancha)
        if not fabrica.crear_validador().es_valido(fecha_hora):
            informar(f"Rechazo {codigo_reserva}: {fecha_hora:%H:%M} fuera del horario de la sede {cancha.sede}.")
            return False

        creador = solicitante.creador_de_reservas()
        with self._lock:
            if not self._calendario.esta_libre(cancha, fecha_hora):
                if solicitante.tiene_prioridad(fecha_hora) and self._calendario.reserva_en(cancha, fecha_hora):
                    conflicto = creador.nueva_reserva(codigo_reserva, cancha, solicitante, fecha_hora)
                    conflicto.marcar_en_conflicto()
                    self._calendario.indexar(conflicto)
                    self._conflictos.append(conflicto)
                    self._historial.append(conflicto)
                    informar(f"Conflicto {codigo_reserva}: cancha ocupada, pero {solicitante.nombre} tiene "
                             f"prioridad antes de las {Configuracion().hora_limite_prioridad}:00. "
                             f"Queda para resolución del administrador.")
                    return True
                informar(f"Rechazo {codigo_reserva}: cancha no disponible ({cancha.codigo} {fecha_hora:%Y-%m-%d %H:%M}).")
                return False

            reserva = creador.nueva_reserva(codigo_reserva, cancha, solicitante, fecha_hora)
            self._calendario.registrar(reserva)
            self._historial.append(reserva)

        # RNF-03 (d): la confirmación sale solo después de registrar.
        fabrica.crear_notificador().notificar(
            f"Reserva {codigo_reserva} ({reserva.TIPO}) confirmada para {solicitante.nombre}.")
        return True

    # ---------- CU-02 Cancelar reserva (incluye CU-04 Detectar No-Show) ----------
    def cancelar_reserva(self, solicitante: Usuario, codigo_reserva: str, ahora: datetime | None = None) -> bool:
        ahora = ahora or datetime.now()
        with self._lock:
            reserva = self._calendario.buscar(codigo_reserva)
            if reserva is None or not reserva.pertenece_a(solicitante):
                informar(f"Rechazo cancelación {codigo_reserva}: reserva inexistente o ajena.")
                return False
            if not reserva.admite_cambios(ahora):
                informar(f"Rechazo cancelación {codigo_reserva}: reserva ya cancelada, completada o iniciada.")
                return False

            restante = reserva.fecha_hora - ahora
            resultado = reserva.cancelar(ahora)
            self._calendario.liberar(reserva)
            informar(f"Cancelación {codigo_reserva} ({reserva.TIPO}, {_duracion(restante)} antes del inicio, "
                     f"política {type(reserva.politica).__name__}) -> {reserva.estado.value}.")
            self._aplicar_consecuencias(reserva, resultado, ahora)
        return True

    # ---------- CU-09 Anular reserva sin penalidad ----------
    def anular_reserva(self, administrador: Usuario, codigo_reserva: str, motivo: str,
                       ahora: datetime | None = None) -> bool:
        """También la invocan CU-07 y CU-08 (ref CU-09) mientras ya tienen el lock: por eso RLock."""
        ahora = ahora or datetime.now()
        if not administrador.puede_administrar():
            informar(f"Rechazo anulación {codigo_reserva}: {administrador.nombre} no es administrador.")
            return False
        with self._lock:
            reserva = self._calendario.buscar(codigo_reserva)
            if reserva is None or not reserva.admite_cambios(ahora):
                informar(f"Rechazo anulación {codigo_reserva}: reserva inexistente o ya no anulable.")
                return False
            resultado = reserva.anular(motivo, ahora)   # AnulacionAdministrativa: nunca NO_SHOW
            self._calendario.liberar(reserva)
            informar(f"Anulación {reserva.codigo} -> {reserva.estado.value} (motivo: {motivo}).")
            self._aplicar_consecuencias(reserva, resultado, ahora)
        fabrica_de(reserva.cancha).crear_notificador().notificar(
            f"{reserva.solicitante.nombre}: tu reserva {reserva.codigo} fue anulada por administración "
            f"({motivo}). Sin penalidad.")
        return True

    def _aplicar_consecuencias(self, reserva: Reserva, resultado: ResultadoCancelacion, ahora: datetime):
        """Ejecuta lo que la política decidió; la Facade no decide la regla."""
        if resultado is not ResultadoCancelacion.NO_SHOW:
            return
        usuario = reserva.solicitante
        quedo_suspendido = usuario.registrar_no_show(ahora)
        informar(f"  No-Show registrado a {usuario.nombre}: {usuario.no_shows_del_mes(ahora)}/"
                 f"{Configuracion().limite_no_shows} en {ahora:%m/%Y}.")
        if quedo_suspendido:
            informar(f"  {usuario.nombre} alcanzó el límite: suspendido hasta {usuario.suspendido_hasta:%Y-%m-%d %H:%M}.")

    # ---------- CU-03 Reservar de forma recurrente ----------
    def reservar_recurrente(self, codigo_base: str, solicitante: Usuario, cancha: Cancha,
                            fecha_inicio: datetime, semanas: int | None = None,
                            equipo_prestado: str | None = None, notas_conserje: str | None = None,
                            ahora: datetime | None = None) -> bool:
        ahora = ahora or datetime.now()
        if not solicitante.puede_reservar_recurrente():
            informar(f"Rechazo recurrente {codigo_base}: solicitante sin rol de capitán ({solicitante.nombre}).")
            return False

        builder = ReservaRecurrenteBuilder(cancha, solicitante, fecha_inicio)
        try:
            if semanas is not None:
                builder.set_semanas(semanas)
        except ValueError as error:
            informar(f"Rechazo recurrente {codigo_base}: {error}.")
            return False
        if equipo_prestado:
            builder.set_equipo_prestado(equipo_prestado)
        if notas_conserje:
            builder.set_notas(notas_conserje)
        recurrente = builder.build()

        if solicitante.esta_suspendido(ahora):
            informar(f"Rechazo recurrente {codigo_base}: solicitante suspendido ({solicitante.nombre}).")
            return False
        fabrica = fabrica_de(cancha)
        if not fabrica.crear_validador().es_valido(fecha_inicio):
            informar(f"Rechazo recurrente {codigo_base}: {fecha_inicio:%H:%M} fuera del horario de la sede {cancha.sede}.")
            return False

        # RF-12 / RNF-08: verificar las N semanas y registrarlas en una sola sección crítica.
        with self._lock:
            for i, fecha in enumerate(recurrente.fechas(), start=1):
                if not self._calendario.esta_libre(cancha, fecha):
                    informar(f"Rechazo recurrente {codigo_base}: la semana {i} ({fecha:%Y-%m-%d}) choca con otra "
                             f"reserva. No se registra ninguna semana.")
                    return False
            ocurrencias = recurrente.generar_ocurrencias(codigo_base)
            for reserva in ocurrencias:
                self._calendario.registrar(reserva)
                self._historial.append(reserva)

        fabrica.crear_notificador().notificar(
            f"Reserva recurrente {codigo_base} confirmada: {recurrente.semanas} semanas desde "
            f"{fecha_inicio:%Y-%m-%d %H:%M}, equipo: {recurrente.equipo_prestado or 'ninguno'}, "
            f"notas: {recurrente.notas_conserje or 'ninguna'}.")
        return True

    # ---------- CU-08 Bloquear canchas para eventos ----------
    def aplicar_bloqueo(self, administrador: Usuario, plantilla: Bloqueo, canchas: list[Cancha],
                        fechas: list[date], ahora: datetime | None = None) -> list[Bloqueo]:
        ahora = ahora or datetime.now()
        if not administrador.puede_administrar():
            informar(f"Rechazo bloqueo: {administrador.nombre} no es administrador.")
            return []
        if not canchas or not fechas:
            informar("Rechazo bloqueo: seleccione al menos una cancha y una fecha.")
            return []

        aplicados = []
        for cancha in canchas:
            for fecha in fechas:
                clon = plantilla.clonar(cancha, fecha)
                with self._lock:
                    afectada = self._calendario.reserva_en(cancha, clon.fecha_hora)
                    if afectada is not None:  # RF-19: ref CU-09 (re-entra al RLock)
                        self.anular_reserva(administrador, afectada.codigo, f"bloqueo: {plantilla.motivo}", ahora)
                    self._calendario.colocar_bloqueo(clon)
                aplicados.append(clon)
                informar(f"Bloqueo '{clon.motivo}' aplicado en {cancha.codigo} {clon.fecha_hora:%Y-%m-%d %H:%M} "
                         f"(equipo: {', '.join(clon.equipo_montaje)}).")
        return aplicados

    # ---------- CU-07 Gestionar conflictos ----------
    def resolver_conflictos(self, administrador: Usuario, ahora: datetime | None = None):
        ahora = ahora or datetime.now()
        informar("--- Resolución de conflictos (Administrador) ---")
        if not administrador.puede_administrar():
            informar(f"Rechazo: {administrador.nombre} no es administrador.")
            return
        with self._lock:
            if not self._conflictos:
                informar("No hay conflictos pendientes.")
                return
            confirmadas = []
            for conflicto in self._conflictos:
                anterior = self._calendario.reserva_en(conflicto.cancha, conflicto.fecha_hora)
                if anterior is not None:  # RF-07: ref CU-09 (re-entra al RLock)
                    self.anular_reserva(administrador, anterior.codigo, "prioridad de equipo oficial", ahora)
                conflicto.confirmar()
                self._calendario.registrar(conflicto)
                confirmadas.append(conflicto)
            self._conflictos.clear()
        for reserva in confirmadas:  # RNF-03 (d): confirmar fuera del lock, ya registrada
            fabrica_de(reserva.cancha).crear_notificador().notificar(
                f"Reserva {reserva.codigo} ({reserva.TIPO}) confirmada para {reserva.solicitante.nombre}.")

    # ---------- CU-05 Consultar historial ----------
    def buscar_reserva(self, codigo_reserva: str) -> Reserva | None:
        with self._lock:
            return self._calendario.buscar(codigo_reserva)

    def consultar_historial(self, usuario: Usuario):
        informar(f"--- Historial de {usuario.nombre} ---")
        with self._lock:
            mias = [r for r in self._historial if r.pertenece_a(usuario)]
        if not mias:
            informar("El historial está vacío.")
            return
        for r in mias:
            informar(f"[{r.estado.value}] {r.codigo} ({r.TIPO}) - {r.cancha.codigo} {r.fecha_hora:%Y-%m-%d %H:%M}")


def _duracion(delta: timedelta) -> str:
    minutos = int(delta.total_seconds() // 60)
    horas, resto = divmod(minutos, 60)
    if resto == 0:
        return f"{horas} h"
    return f"{minutos} min" if horas == 0 else f"{horas} h {resto} min"
