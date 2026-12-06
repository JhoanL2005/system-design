# ReservaU: Sistema de Gestión y Reserva de Canchas (PSet 2)

ReservaU gestiona las reservas de canchas deportivas de la universidad en dos sedes (Campus Norte y Campus Sur). Esta versión del PSet 2 agrega reservas recurrentes, políticas de cancelación por rol, suspensión por reincidencia, bloqueos replicables para torneos, configuración centralizada y una garantía de no duplicidad de reservas bajo concurrencia.

Este README explica qué patrón resuelve cada requerimiento, por qué se tomaron las decisiones de diseño (copia profunda, Singleton y bloqueo pesimista) y cómo se recorre en la simulación el caso de los tres No-Shows.

## Estructura del proyecto

```text
psets/pset-02/
├── README.md
├── Requerimientos.pdf                 SRS v2.0 (continúa la numeración del PSet 1)
├── 1. Diagrama_De_Dominio.pdf
├── 2. Diagrama_Casos_De_Usos.pdf
├── 3. Diagrama_De_Flujo.pdf
├── 4. Diagrama_De_Secuencia.pdf
├── 5. Diagrama_De_Actividad.pdf
├── 6. Maquina_De_Estados.pdf
├── 7. Diagrama_De_Robustez.pdf        CU-02 Cancelar Reserva (con «include» CU-04)
└── implementacion/
    ├── Dockerfile
    ├── modelos.py                     dominio, patrones y Facade
    └── simulacion.py                  los siete escenarios
```

## Cómo ejecutar

Con Python 3.12 o superior:

```bash
cd psets/pset-02/implementacion
python simulacion.py
```

Con Docker (RNF-09):

```bash
cd psets/pset-02/implementacion
docker build -t reservau-v2 .
docker run --rm reservau-v2
```

La simulación usa un reloj simulado: cada operación recibe la hora en el parámetro `ahora`. Por eso la salida es la misma en cualquier fecha en que se ejecute.

## Patrones de diseño: requerimiento, problema y clases

Cada fila sigue la cadena Requerimiento → Patrón → Clase → Escenario de la sección 5 del SRS.

| Patrón o decisión | Requerimientos | Problema que evita | Clases en `modelos.py` | Escenario |
| --- | --- | --- | --- | --- |
| Abstract Factory | RF-20, RF-21, RF-22, RNF-06 | Validar una reserva con el horario de una sede y notificarla por el canal de la otra. El cliente no puede combinar el validador de una sede con el notificador de otra. | `FabricaSede`, `FabricaNorte`, `FabricaSur`, `ValidadorHorario`, `Notificador`, `FABRICAS_POR_SEDE` | 1 y 2 |
| Factory Method | RF-13, RNF-07 | Un `isinstance` por tipo de solicitante repetido en cada lugar que crea reservas. Agregar un tipo de reserva obligaría a editar ese condicional. | `ReservaCreator` (abstracto), `CreadorReservaRegular`, `CreadorReservaEquipoOficial`, `ReservaRegular`, `ReservaEquipoOficial`, `Usuario.creador_de_reservas()` | 1, 3 y 4 |
| Strategy (cancelación) | RF-04, RF-05, RF-14, RNF-01, RNF-07 | Un `if` por tipo de solicitante dentro de `Reserva` para decidir si una cancelación es No-Show. | `PoliticaCancelacion`, `CancelacionEstudiante`, `CancelacionCapitan`, `AnulacionAdministrativa` | 4 |
| Strategy (prioridad) | RF-03, RNF-02 | Condicionales por rol en el motor de reservas y una hora límite escrita a mano en el código. | `ReglaPrioridad`, `SinPrioridad`, `PrioridadAntesDeHoraLimite` | Complemento |
| Builder | RF-10, RF-11 | Un constructor con datos obligatorios y opcionales mezclados, y un número de semanas fuera de rango aceptado sin aviso. | `ReservaRecurrenteBuilder`, `ReservaRecurrente` | 3 |
| Prototype | RF-17, RF-18, RF-19 | Redefinir el bloqueo a mano para cada cancha y fecha, o clones que comparten el equipo con la plantilla. | `Bloqueo.clonar()` con `copy.deepcopy` | 6 |
| Singleton | RF-15, RF-16, RNF-05 | Límites y ventanas repartidos por el código, o dos copias de la configuración con valores distintos. | `Configuracion` | 4 y 5 |
| Facade | RF-02, RF-04, RF-10, RF-14, RF-18 | Que la simulación hable con cada subsistema (calendario, fábricas, creadores, builder) o lea su estado interno. | `ReservaFacade` sobre `Calendario`, las fábricas, los creadores y el builder | 1 a 7 |
| Concurrencia: bloqueo pesimista con `RLock` | RNF-03 | Doble reserva de la misma cancha y franja cuando dos solicitudes verifican la disponibilidad antes de que la otra registre. | `ReservaFacade._lock` (`threading.RLock`) | 7 |
| Concurrencia: una sección crítica para todas las semanas | RF-12, RNF-08 | Que otra solicitud ocupe una semana entre la verificación y el registro, o que alguien vea una recurrente registrada a medias. | `ReservaFacade.reservar_recurrente` | 3 |

### Cómo se aplica cada patrón

**Factory Method.** `ReservaCreator` es una clase abstracta. Su método de fábrica `crear_reserva(...)` es abstracto y su operación `nueva_reserva(...)` lo usa y completa los datos opcionales. Hay dos creadores concretos: `CreadorReservaRegular` crea una `ReservaRegular` (política `CancelacionEstudiante`) y `CreadorReservaEquipoOficial` crea una `ReservaEquipoOficial` (política `CancelacionCapitan`). Cada rol declara su creador en `creador_de_reservas()`. Así el tipo se decide en un solo punto (RF-13) y en todo el código no hay un `isinstance` por rol.

**Strategy.** `Reserva.cancelar(ahora)` delega en la política que recibió al crearse y no pregunta quién la creó (RNF-07). La anulación del administrador es otra operación, `Reserva.anular(motivo, ahora)`. Esa operación aplica `AnulacionAdministrativa`, que nunca devuelve No-Show, y no modifica la política propia de la reserva (supuesto A-2).

**Facade.** `ReservaFacade` expone una operación por caso de uso: `reservar_cancha` (CU-01), `cancelar_reserva` (CU-02), `reservar_recurrente` (CU-03), `resolver_conflictos` (CU-07), `aplicar_bloqueo` (CU-08), `anular_reserva` (CU-09), `consultar_historial` y `buscar_reserva` (CU-05). La Facade coordina y no decide reglas. Ya no existe el flag `es_admin`: cancelar y anular son dos operaciones distintas. El permiso sale del propio usuario (`puede_administrar()`), y la penalidad la decide la política de la reserva. La simulación solo usa esta API pública.

**Builder.** `ReservaRecurrenteBuilder` recibe los datos obligatorios en el constructor (cancha, solicitante y fecha de inicio con su franja). Los opcionales se agregan con métodos encadenables: `set_semanas(n)`, `set_equipo_prestado(...)` y `set_notas(...)`. `set_semanas` lanza `ValueError` si `n` está fuera del rango de `Configuracion` (2 a 8) en lugar de ignorarlo. Si no se indica, se usa el mínimo (A-6). `build()` devuelve una `ReservaRecurrente` (el producto, no una lista de fechas). Esa reserva genera sus N ocurrencias con el equipo y las notas en cada semana (A-8).

## Justificaciones de diseño

### Prototype: ¿`copy.copy` o `copy.deepcopy`?

Se usa `copy.deepcopy`. Una plantilla de `Bloqueo` guarda `equipo_montaje` como lista, y una lista es mutable. `copy.copy` crea un `Bloqueo` nuevo, pero ese bloqueo apunta a **la misma lista** que la plantilla. En ese caso, agregar equipo a un bloqueo aplicado también lo agregaría a la plantilla y a los demás clones. Eso rompe el criterio de RF-18: "modificar el equipo de un bloqueo aplicado no altera la plantilla ni los demás bloqueos".

El escenario 6 lo comprueba: se agrega "Carpa de jueces" solo al bloqueo de CN-01.

```text
   Plantilla: ['Red oficial', 'Marcador electrónico']
   Bloqueo CN-01: ['Red oficial', 'Marcador electrónico', 'Carpa de jueces']
   Bloqueo CS-01: ['Red oficial', 'Marcador electrónico']
```

Al cambiar a `copy.copy`, las tres líneas muestran la carpa. La copia profunda cuesta más que la superficial, pero aquí solo copia un texto, una hora y una lista corta. La cancha y la fecha se asignan **después** de clonar, así que la copia profunda no duplica objetos `Cancha`.

### ¿Por qué Singleton para `Configuracion`?

RNF-05 exige que la hora límite de prioridad, las ventanas de 2 h y 24 h, el límite de 3 No-Shows y los 7 días de suspensión vivan en un único lugar. Esos números no deben aparecer en otro punto del código. Las políticas (`CancelacionEstudiante`, `CancelacionCapitan`, `PrioridadAntesDeHoraLimite`), `Usuario.registrar_no_show` y el builder piden `Configuracion()` en el momento de evaluar. Con una sola instancia, cambiar un valor cambia el comportamiento de todo el sistema sin editar nada más. Con dos instancias, una política podría usar 2 h y otra un valor distinto.

La creación usa un `Lock` con doble verificación. El escenario 7 lanza hilos, y sin ese lock dos hilos podrían crear dos instancias la primera vez que piden la configuración.

El costo de un Singleton es su estado global, que dificulta probar con otros valores. Para limitarlo, la configuración solo guarda valores y las clases la leen al evaluar, sin copiar los números. Se consideraron otras dos opciones. Las constantes de módulo no muestran el patrón que pide el enunciado. Inyectar la configuración en cada constructor agregaría un parámetro a todas las clases para un objeto que es único por definición.

### Concurrencia: ¿bloqueo pesimista u optimista?

Se eligió **bloqueo pesimista**: un `threading.RLock` en la Facade envuelve "verificar disponibilidad + registrar" (RNF-03 c). En `reservar_recurrente`, el lock envuelve la verificación y el registro de las N semanas (RNF-08). Hay cuatro razones:

1. **El conflicto es el caso esperado.** El incidente de RNF-03 es justamente dos solicitudes por la misma cancha y franja a la misma hora. Con bloqueo optimista, una de las dos fallaría siempre al confirmar y habría que programar reintentos o una reversión. El bloqueo pesimista evita el conflicto en lugar de detectarlo después.
2. **La sección crítica es mínima.** Dentro del lock solo hay consultas y escrituras a diccionarios en memoria, así que la espera dura microsegundos. Las confirmaciones se envían **después** de registrar la reserva y fuera del lock (RNF-03 d).
3. **La reserva recurrente es todo o nada.** RNF-08 prohíbe que exista un instante con entre 1 y N−1 semanas registradas. Con un solo lock para toda la verificación y el registro, nadie ve una recurrente a medias. Con un esquema optimista harían falta versiones por franja y una confirmación atómica de N entradas.
4. **Se necesita un lock reentrante.** CU-07 (resolver conflictos) y CU-08 (aplicar bloqueo) incluyen a CU-09 (`ref` en los diagramas de secuencia). Por eso llaman a la operación pública `anular_reserva` mientras ya tienen el lock. Con un `Lock` simple ese segundo `acquire` deja la simulación bloqueada en el escenario 6. Esto se comprobó al cambiar a `Lock`: la ejecución se cuelga. `RLock` permite que el mismo hilo vuelva a entrar.

La verificación de RNF-03 está en el escenario 7. La simulación repite 100 rondas de dos hilos sobre la misma cancha y franja e imprime `Rondas con exactamente 1 confirmación: 100/100 (dobles reservas: 0)`.

## Recorrido de los 3 No-Shows (escenario 5)

Pedro es estudiante, así que sus reservas son `ReservaRegular` con la política `CancelacionEstudiante` (ventana de 2 h leída de `Configuracion`). El conteo es por mes calendario (RF-15) y la suspensión empieza al registrarse el tercer No-Show (A-4).

| # | Reloj simulado (`ahora`) | Operación | Tiempo restante vs. ventana | Resultado | No-Shows de Pedro en 10/2026 | Estado de Pedro |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-10-01 08:00 | Reserva R-Pedro-1, R-Pedro-2 y R-Pedro-3 (CN-01, 20, 21 y 22 de octubre a las 12:00) | — | Tres reservas pendientes, notificadas por correo (sede Norte) | 0 | Habilitado |
| 2 | 2026-10-20 11:00 | Cancela R-Pedro-1 | 1 h < 2 h | No-Show | 1 | Habilitado |
| 3 | 2026-10-21 11:00 | Cancela R-Pedro-2 | 1 h < 2 h | No-Show | 2 | Habilitado |
| 4 | 2026-10-22 11:00 | Cancela R-Pedro-3 | 1 h < 2 h | No-Show | 3 = límite | Suspendido hasta 2026-10-29 11:00 (+7 días) |
| 5 | 2026-10-23 09:00 | Intenta reservar R-Pedro-4 | — | Rechazo: "solicitante suspendido" | 3 | Suspendido |
| 6 | 2026-10-29 11:00 | Intenta reservar R-Pedro-5 | — | Confirmada | 3 | Habilitado (venció la suspensión) |

Cada cancelación recorre el diagrama de robustez de CU-02 (archivo 7):

1. `ReservaFacade.cancelar_reserva(pedro, código, ahora)` busca la reserva en `Calendario`. Comprueba que pertenece a Pedro y que aún admite cambios (flujos alternos 2a y 2b).
2. `Reserva.cancelar(ahora)` delega en `CancelacionEstudiante.evaluar_penalidad`. Faltan 1 h y la ventana es de 2 h, así que el resultado es `NO_SHOW` (CU-04, pasos 2 a 4).
3. La Facade libera la franja y ejecuta el veredicto: `Usuario.registrar_no_show(ahora)` guarda la fecha y cuenta los No-Shows del mes (CU-04, pasos 5 y 6).
4. En el tercero, el conteo alcanza `Configuracion().limite_no_shows` (3) y el usuario queda suspendido `dias_suspension` (7) días desde ese momento (CU-04, paso 7).

Salida real de la simulación:

```text
ESCENARIO 5: Tres No-Shows en el mes y suspensión (Singleton)
[Correo Institucional - Norte] Reserva R-Pedro-1 (Regular) confirmada para Pedro.
[Correo Institucional - Norte] Reserva R-Pedro-2 (Regular) confirmada para Pedro.
[Correo Institucional - Norte] Reserva R-Pedro-3 (Regular) confirmada para Pedro.
>> Pedro cancela cada reserva 1 h antes del inicio:
Cancelación R-Pedro-1 (Regular, 1 h antes del inicio, política CancelacionEstudiante) -> No-Show.
  No-Show registrado a Pedro: 1/3 en 10/2026.
Cancelación R-Pedro-2 (Regular, 1 h antes del inicio, política CancelacionEstudiante) -> No-Show.
  No-Show registrado a Pedro: 2/3 en 10/2026.
Cancelación R-Pedro-3 (Regular, 1 h antes del inicio, política CancelacionEstudiante) -> No-Show.
  No-Show registrado a Pedro: 3/3 en 10/2026.
  Pedro alcanzó el límite: suspendido hasta 2026-10-29 11:00.
>> Pedro intenta reservar el 2026-10-23 (dentro de la suspensión):
Rechazo R-Pedro-4: solicitante suspendido (Pedro, hasta 2026-10-29 11:00).
>> Pedro intenta reservar el 2026-10-29 11:00 (vencidos los 7 días):
[Correo Institucional - Norte] Reserva R-Pedro-5 (Regular) confirmada para Pedro.
```

Una anulación administrativa (CU-09) nunca entra en este recorrido. `AnulacionAdministrativa` devuelve siempre `ESTANDAR`, así que la anulación no cambia el conteo (RF-14). En el escenario 4, Laura recibe la anulación de R4-Sur-22h y su conteo sigue en 1.

## Escenarios de la simulación

| Escenario | Qué muestra | Requerimientos |
| --- | --- | --- |
| 1. Reserva por sede | Norte notifica por correo y Sur por SMS. Un estudiante crea una reserva regular y una capitana una de equipo oficial. | RF-02, RF-13, RF-22 |
| 2. Franja 22:00-23:00 | Se rechaza en Norte y se acepta en Sur. | RF-21, RNF-06 |
| 3. Recurrentes | Una recurrente de 3 semanas con equipo y notas en cada semana. Se rechazan N = 10, un solicitante que no es capitán y una recurrente con choque en la semana 2 (0 semanas registradas). | RF-10, RF-11, RF-12, RNF-08 |
| 4. Tres cancelaciones | Estudiante a 4 h: cancelada. Capitana a 4 h: No-Show (ventana de 24 h). Administrador: anulada sin penalidad. | RF-04, RF-05, RF-14 |
| 5. Tres No-Shows | El recorrido de la sección anterior. | RF-15, RF-16, RNF-05 |
| 6. Bloqueo | Una plantilla clonada en dos canchas. La reserva afectada se anula con una sola notificación y sin penalidad. Copia profunda del equipo. | RF-17, RF-18, RF-19 |
| 7. Concurrencia | Dos hilos sobre la misma franja (1 confirmación) y 100 rondas repetidas. | RNF-03 |
| Complemento (PSet 1) | Prioridad de la capitana antes de las 18:00 y resolución del conflicto por el administrador. | RF-03, RF-07 |

## Cambios respecto a la entrega calificada

| Observación | Corrección |
| --- | --- |
| Faltaba el diagrama de robustez de Cancelar una reserva. | Se agregó `7. Diagrama_De_Robustez.pdf`: CU-02 con «include» CU-04, alternos 2a y 2b anclados, los mismos objetos que la secuencia y una tabla de trazabilidad a las clases. |
| `ReservaCreator` era un método estático con `isinstance`. | Ahora es un creador abstracto con dos creadores concretos y dos productos (`ReservaRegular`, `ReservaEquipoOficial`). Cada rol declara su creador. |
| El Builder no tenía notas, `set_semanas` ignoraba en silencio un valor fuera de 2 a 8 y `build_fechas` solo devolvía fechas. | Se agregó `set_notas`. `set_semanas` lanza `ValueError` y `build()` devuelve una `ReservaRecurrente` cuyas ocurrencias llevan el equipo y las notas. |
| La Facade decidía la anulación con un flag `es_admin`. | Se separaron `cancelar_reserva` (CU-02) y `anular_reserva` (CU-09). La regla vive en `Reserva.anular` y `AnulacionAdministrativa`, y la política de la reserva ya no se sobrescribe. |
| `simulacion.py` leía `facade._calendario`. | La simulación cancela por código de reserva con la API pública y consulta con `buscar_reserva`. Ya no importa clases internas como el builder. |
| El README no tenía las columnas de requerimiento y problema, la fila de concurrencia ni las justificaciones. | Se agregaron la tabla completa y las secciones de copia profunda, Singleton, bloqueo pesimista y el recorrido de los 3 No-Shows. |

También se corrigieron cuatro detalles que estaban relacionados:

- La suspensión se comparaba con `datetime.now()`. Por eso, según la fecha real de ejecución, Pedro podía volver a reservar en el escenario 5. Ahora todas las operaciones usan el reloj simulado.
- El conteo de No-Shows ahora es por mes calendario (RF-15).
- La hora límite de prioridad (18:00) pasó a `Configuracion` (RF-03, RNF-05).
- La reserva recurrente valida el rol con `puede_reservar_recurrente()` en lugar de `isinstance(…, Capitan)` (RNF-02).
