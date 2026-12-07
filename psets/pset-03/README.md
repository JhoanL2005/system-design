# ReservaU v3: ReservaU a escala (PSet 3)

ReservaU gestiona las reservas de canchas, salas de estudio, proyectores y equipos de la universidad en Campus Norte y Campus Sur. Este PSet extiende el PSet 2 con los pedidos de tres stakeholders nuevos: Biblioteca y Servicios Estudiantiles (jerarquía de espacios, cancha divisible, salas por bloques, límite diario y lista de espera), Dirección Financiera (garantía de USD 5.00 sin cobros duplicados) y Dirección de Tecnología (tráfico del día de inscripciones, crecimiento de datos, notificaciones sin pérdida y dos versiones de la app).

Este README responde el entregable 5 del enunciado: estimación de carga, balanceo, clave de partición, réplicas, caché y CDN, Observer o cola, contrato REST y tabla de decisiones. También explica qué le pasó a la `ReservaFacade` del PSet 2, cómo ejecutar todo y cómo se conecta cada escenario de la simulación con sus requerimientos.

## Contenido

- [Estructura de la entrega](#estructura-de-la-entrega)
- [Cómo ejecutar](#cómo-ejecutar)
- [De la conversación a la validación](#de-la-conversación-a-la-validación)
- [Arquitectura](#arquitectura)
- [1. Estimación de carga](#1-estimación-de-carga)
- [2. Balanceo](#2-balanceo)
- [3. Clave de partición](#3-clave-de-partición)
- [4. Réplicas](#4-réplicas)
- [5. Caché y CDN](#5-caché-y-cdn)
- [6. Observer o cola](#6-observer-o-cola)
- [7. Contrato REST](#7-contrato-rest)
- [8. Qué le pasó a la Facade del PSet 2](#8-qué-le-pasó-a-la-facade-del-pset-2)
- [9. Tabla de decisiones](#9-tabla-de-decisiones)
- [Validación](#validación)
- [Limitaciones conocidas](#limitaciones-conocidas)

## Estructura de la entrega

```text
psets/pset-03/
├── README.md
├── 1. Requerimientos.pdf
├── 2. Modelo de dominio y mapa de contextos.pdf
├── 3. Diagrama de casos de uso y diagramas de flujo.pdf
├── 4. Diagrama de arquitectura.pdf
├── 5. Diagrama hexagonal.pdf
├── 6. Diagrama de secuencia.pdf
├── 7. Maquina de estados.pdf
├── img/                         imágenes de la arquitectura y del hexagonal para este README
├── fuentes/                     LaTeX y scripts que generan los 7 PDF
└── implementacion/
    ├── dominio/                 reglas de negocio; no importa nada de afuera
    ├── casos_de_uso/            un caso de uso por clase y los puertos (puertos.py)
    ├── adaptadores/             API, balanceador, repositorios, caché, colas, pasarela, notificadores, reloj
    ├── tests/                   203 pruebas con unittest
    ├── simulacion.py            los 11 escenarios por HTTP simulado
    ├── Dockerfile
    └── .dockerignore
```

| Capa | Archivos | Puede importar |
| --- | --- | --- |
| `dominio/` | `comun`, `configuracion`, `espacios`, `reservas`, `politicas`, `solicitantes`, `recurrente`, `lista_de_espera`, `pagos`, `notificaciones` | solo el dominio y la biblioteca estándar básica |
| `casos_de_uso/` | `puertos`, `reservas`, `espacios`, `lista_de_espera`, `administracion`, `pagos`, `notificaciones`, `idempotencia` | el dominio y los puertos |
| `adaptadores/` | `api`, `http`, `balanceador`, `red`, `repositorio_memoria`, `repositorio_sqlite`, `cache`, `cola`, `almacen`, `pasarela`, `servicio_pagos`, `notificadores`, `reloj`, `bitacora`, `trabajadores`, `temporizador`, `datos_iniciales`, `contenedor` | todo |

La prueba `tests/test_capas.py` revisa los `import` de cada archivo y falla si una capa importa algo que no le corresponde. Ningún archivo, salvo `bitacora.py` y `simulacion.py`, llama a `print`: toda salida pasa por el puerto `Bitacora`.

## Cómo ejecutar

Solo hace falta Python 3.11 o más nuevo; la implementación usa únicamente la biblioteca estándar (incluido `sqlite3`).

```bash
cd psets/pset-03/implementacion
python3 simulacion.py                              # los 11 escenarios y la sección del PSet 2
python3 -m unittest discover -s tests -t .         # 203 pruebas
```

Con Docker:

```bash
cd psets/pset-03/implementacion
docker build -t reservau-v3 .
docker run --rm reservau-v3
```

El enunciado escribe `docker build -t reservau-v3` sin el punto final; el punto es el contexto de construcción y sin él Docker no construye la imagen. El contenedor termina con código 0 e imprime la simulación completa.

**Cómo leer la salida.** Las líneas que empiezan con `#` narran el escenario; `→` es una solicitud HTTP (con su usuario y su `Idempotency-Key`) y `←` su respuesta; las líneas con sangría vienen de adentro: los pasos numerados de cada caso de uso, la caché, las colas, el balanceador, la lista de espera y los trabajadores. Un `→ POST /v2/pagos` con más sangría, dentro de una reserva, es la llamada de Reservas a Pagos para cobrar la garantía. Los números entre paréntesis, como `(5) CU-02`, son los pasos del flujo principal del PDF 3 y, en la cancelación, los mensajes del diagrama de secuencia del PDF 6.

**Regenerar los PDF.** Cada carpeta de `fuentes/` se reconstruye sola. Hace falta Graphviz, pdfLaTeX y Python 3 con ReportLab, numpy y Pillow.

```bash
cd psets/pset-03
(cd fuentes && pdflatex 1_Requerimientos.tex)                                         # PDF 1
(cd fuentes/parte2 && python3 diagramas.py out && pdflatex 2_Modelo_de_Dominio.tex)   # PDF 2
sh fuentes/parte3/construir.sh                                                        # PDF 3
sh fuentes/parte4/construir.sh                                                        # PDF 4 a 7
```

## De la conversación a la validación

El enunciado pide que la entrega muestre la cadena *conversación → requerimientos → modelo y casos de uso → diagramas → decisión → código → simulación → validación*. Esta tabla la recorre por escenario. Los requerimientos están en el PDF 1, los casos de uso en el PDF 3 y las pruebas en `implementacion/tests/`.

| Esc. | Pedido del stakeholder | Requerimientos | Casos de uso | Decisión (diagrama) | Clases principales | Pruebas |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Biblioteca: una búsqueda a cualquier nivel; las alas no deben reescribirla | RF-08, RF-23, RNF-11 | CU-10 | Composite (PDF 2, fig. 2) | `NodoEspacial.buscar_libres`, `BuscarEspaciosDisponibles` | `test_espacios`, `test_casos_admin_espera (PruebasBusqueda)` |
| 2 | Cancha completa solo con las dos mitades libres | RF-24 | CU-01 | Composite + agregado (PDF 2, figs. 2 y 3a) | `CanchaDivisible`, `MediaCancha.ubicacion`, `CalendarioDelRecurso.reservar` | `test_calendario`, `test_casos_reservas` |
| 3 | Máximo 2 reservas por recurso y día; el caso de los dos teléfonos | RF-27, RNF-03, RNF-10 | CU-01, CU-11 | Agregado del calendario con versión (PDF 3) | `CalendarioDelRecurso.cupo_disponible`, `RepositorioDeReservas.guardar` | `test_casos_reservas (test_concurrencia_una_sola_confirmacion, 100 repeticiones)` |
| 4 | Oferta de 15 minutos al primero de la fila | RF-28 a RF-31, RNF-24 | CU-02, CU-12 a CU-15 | Observer + máquina de estados (PDF 7) | `ListaDeEspera`, `ListaDeEsperaConPlazo`, `AceptarOferta` | `test_lista_de_espera`, `test_casos_admin_espera (test_aceptar_minuto_16_sin_temporizador)` |
| 5 | 400 consultas/s en el pico sin datos viejos | RF-08, RNF-17, RNF-18 | CU-10 | Cache-aside con TTL e invalidación (PDF 4) | `DisponibilidadEnCache`, `CacheEnMemoriaConTTL` | `test_casos_admin_espera (test_cache_50_consultas)` |
| 6 | Caída del proveedor de SMS de Sur | RF-22, RNF-16 | CU-21 | Cola de avisos con cola de mensajes muertos (PDF 4) | `EntregarAviso`, `ColaEnMemoria`, `TrabajadorDeAvisos` | `test_casos_pagos (test_aviso_sur_caido_y_cola_muerta)` |
| 7 | El triple cobro | RF-32, RNF-12 | CU-17 | Idempotency-Key (PDF 3) | `ProcesadorIdempotente`, `CobrarGarantia`, `ClienteHttp` | `test_casos_pagos (test_cobro_con_respuestas_perdidas_un_solo_cargo, test_idempotencia)`, `test_api (test_respuesta_perdida_en_la_red_se_reenvia)` |
| 8 | Reembolso o retención sin que Reservas toque la contabilidad | RF-33, RF-34, RNF-13 | CU-02, CU-04, CU-18 | Cola de desenlaces + agregado Garantía (PDF 6) | `CancelarReserva`, `ReembolsarORetenerGarantia`, `Garantia.resolver` | `test_casos_pagos (test_reembolso_una_vez, test_no_show_retiene)` |
| 9 | La app vieja sigue funcionando todo el semestre | RNF-22 | CU-01, CU-11 | API versionada (PDF 5) | `ApiReservaU`, `reserva_v1`, `reserva_v2` | `test_api (test_v1_y_v2_leen_la_misma_reserva)` |
| 10 | El servidor caído a las 7:12 | RNF-04, RNF-14, RNF-15 | CU-17 | Balanceador con health checks y servidores sin estado (PDF 4) | `BalanceadorSimulado`, `AlmacenCompartido` | `test_api (test_caida_durante_cobro_no_duplica, test_round_robin_y_salud)` |
| 11 | Migrar a una base de datos sin tocar las reglas | RNF-23 | CU-11 | Arquitectura hexagonal (PDF 5) | `RepositorioEnMemoria`, `RepositorioSQLite` | `test_repositorios (mismo contrato)`, `test_api (test_sqlite_igual_que_memoria)`, `test_simulacion (escenario 11)` |

La sección final de la simulación (`=== PSet 2:`) ejecuta por HTTP lo que ReservaU ya hacía: reserva recurrente con equipo (CU-03), bloqueo que anula y avisa (CU-08 y CU-09), conflicto resuelto a favor del capitán (CU-07), historial (CU-05), anulación administrativa, horario por sede (Sur acepta 22:00 y Norte lo rechaza), un ala nueva sin cambiar el código (CU-06), suspensión tras 3 No-Show, reservas completadas por el temporizador (CU-16), garantías y cargos (CU-19) y el reporte semanal (CU-20), que no cuenta como ocupada la franja que liberó un No-Show, porque otro estudiante pudo tomarla.

En el escenario 4 y en esta sección, el trabajador de avisos corre en segundo plano: cada aviso aparece justo después del paso que lo encola. En el escenario 6 se maneja a mano, para mostrar los reintentos y la cola de mensajes muertos. En el escenario 7, la red pierde dos respuestas y el cliente reenvía la misma solicitud con la misma `Idempotency-Key`: el cobro se hace una vez y los dos reenvíos reciben la respuesta guardada.

## Arquitectura

Producción (PDF 4). Cada componente lleva la marca `[SIN ESTADO]` si se puede reemplazar sin perder nada y `[Pn]` con la decisión que lo saca de ser punto único de falla.

![Arquitectura de ReservaU en producción](img/arquitectura.png)

Puertos y adaptadores (PDF 5). Todas las flechas apuntan al centro: el dominio y los casos de uso no conocen ningún adaptador.

![Diagrama hexagonal de ReservaU](img/hexagonal.png)

La secuencia de «Cancelar una reserva» está en el [PDF 6](./6.%20Diagrama%20de%20secuencia.pdf) y la máquina de estados de la oferta en el [PDF 7](./7.%20Maquina%20de%20estados.pdf).

En la simulación, la producción se reemplaza así: 3 instancias de `ApiReservaU` detrás de `BalanceadorSimulado`; el almacén compartido es `AlmacenCompartido`; la base de datos es `RepositorioEnMemoria` o `RepositorioSQLite` (`:memory:`, sin archivos); la caché es `CacheEnMemoriaConTTL`; el broker es `ColaEnMemoria`; la pasarela, los proveedores de aviso, la red y el reloj son simulados. Reservas le pide el cobro de la garantía a Pagos con `PagosPorHttp`, que envía `POST /v2/pagos` al mismo balanceador con el id de la reserva como `Idempotency-Key` (C-7, M-3): así el cobro pasa por la misma idempotencia que cualquier otro cliente y lo puede atender cualquier instancia. La partición, las réplicas y el par de balanceadores no se implementan (el enunciado pide justificarlos aquí).

## 1. Estimación de carga

Datos del enunciado: 12,000 estudiantes abren la app entre las 7:00 y las 8:00; cada uno hace unas 20 consultas y 1.5 reservas; el minuto pico concentra el 10 % del tráfico de esa hora; un servidor atiende 500 solicitudes por segundo.

| Paso | Cálculo | Resultado |
| --- | --- | --- |
| Solicitudes por estudiante en la hora | 20 consultas + 1.5 reservas | 21.5 |
| Solicitudes en la hora | 12,000 × 21.5 | 258,000 |
| Solicitudes en el minuto pico | 258,000 × 10 % | 25,800 |
| **Solicitudes por segundo en el pico** | 25,800 / 60 s | **430 solicitudes/s** |
| de ellas, consultas | 12,000 × 20 × 10 % / 60 | 400/s |
| de ellas, reservas | 12,000 × 1.5 × 10 % / 60 | 30/s |

**Cuántos servidores.** Ningún servidor debe pasar del 80 % de su capacidad aun con otro caído (supuesto A-21, RNF-14). El 80 % de 500 es 400 solicitudes/s utilizables por servidor.

| Paso | Cálculo | Resultado |
| --- | --- | --- |
| Servidores para atender el pico | ⌈430 / 400⌉ | 2 |
| Margen para que uno se caiga (N + 1) | 2 + 1 | **3 servidores** |
| Carga con los 3 sanos | 430 / 3 = 143.3/s por servidor | 28.7 % |
| Carga con uno caído | 430 / 2 = 215/s por servidor | 43 % |
| Comprobación de que 2 no alcanzan | con uno caído, el otro recibe 430/s | 86 %: supera el 80 % |

Sin el margen del 80 % bastaría ⌈430 / 500⌉ + 1 = 2, pero con uno caído el sobreviviente quedaría al 86 % de su límite justo en el minuto de más tráfico, sin espacio para ráfagas. Con 3, incluso dos caídas al mismo tiempo dejan al último en 430/s, por debajo de su máximo de 500. Es exactamente el incidente de las 7:12: con un solo servidor, su caída dejó a ReservaU 40 minutos fuera de servicio; con 3 detrás del balanceador, la caída de uno ni siquiera se nota.

Las 30 reservas/s son escrituras que se reparten entre las particiones (sección 3). Las 400 consultas/s van primero a la caché: en el escenario 5, 50 consultas iguales hacen solo 2 lecturas al repositorio.

## 2. Balanceo

**Algoritmo: round robin entre las instancias sanas** (decisión D-13).

- Las 3 instancias son idénticas y sin estado (RNF-15): cualquiera puede atender cualquier solicitud, así que no hay razón para elegir una en particular.
- Las solicitudes son cortas y parecidas entre sí (una consulta o una reserva de milisegundos). Con trabajos homogéneos, repartirlos en turno deja la misma carga en cada instancia: 143 solicitudes/s cada una.
- **Descarté menos conexiones**, porque exige que el balanceador lleve la cuenta de las conexiones abiertas y solo gana cuando las solicitudes tienen duraciones muy distintas, que no es el caso.
- **Descarté hash de IP o sesiones pegajosas**, porque no hay sesión que conservar en la instancia y porque los estudiantes conectados al Wi-Fi del campus salen a internet con pocas IP públicas: el hash mandaría a casi todos a la misma instancia el día de inscripciones.

**Health checks.** El balanceador pide `GET /salud` a cada instancia cada 5 s. Tras 2 fallas seguidas la retira (a lo sumo 10 s después de caerse) y la reincorpora en cuanto vuelve a responder. Si una instancia se cae en medio de una solicitud, el balanceador la reenvía a otra solo si repetirla es seguro: un `GET` o un `POST` con `Idempotency-Key`. Un `POST` sin clave recibe 503 para que el cliente decida, porque repetirlo a ciegas podría hacer dos veces la operación. En el código: `BalanceadorSimulado.enviar`, `revisar_salud` y `sanas`; escenario 10.

**Si se cae el balanceador.** Con un solo balanceador, el punto único de falla solo se mueve de lugar: si cae, ninguna instancia recibe tráfico aunque las 3 estén sanas. La propuesta (D-14, marca P2) es un **par activo-pasivo con una IP virtual**: los dos balanceadores comparten la dirección a la que apunta el DNS, el activo envía un latido (VRRP) y, si el pasivo deja de recibirlo, toma la IP virtual en segundos. Como los balanceadores tampoco guardan estado, el pasivo no necesita copiar nada. Descarté poner dos balanceadores en el DNS con round robin, porque los clientes y los resolvedores guardan la respuesta del DNS durante su tiempo de vida y seguirían enviando tráfico a la IP caída por minutos. Un balanceador administrado de un proveedor de nube es equivalente y también serviría.

## 3. Clave de partición

**Propuesta: hash del identificador del recurso, `hash(id_recurso)`** (D-12). Todas las reservas, bloqueos y listas de espera de un recurso viven en la misma partición. El identificador del calendario es `(id_recurso, fecha)` y la cancha divisible usa el de la cancha completa, así que sus dos mitades también quedan juntas.

**Criterio 1: qué tan parejo reparte los datos.** Las cuatro sedes suman decenas o cientos de recursos (canchas, salas, proyectores, equipos) frente a unas pocas particiones, y el hash los reparte al azar entre ellas. Cada recurso crece a un ritmo acotado (no puede tener más reservas que franjas tiene su día), así que ninguna partición crece mucho más rápido que las demás en los 5 años de historial. El recurso más pedido, la cancha principal el día de inscripciones, sí concentra escrituras en su partición, pero esa contención ya existe dentro de su calendario, que tiene que verificarse en un solo lugar para cumplir el límite diario, y no hay clave que la elimine.

**Criterio 2: qué consultas quedan en un solo shard.**

| Consulta (de más a menos frecuente) | Con `hash(id_recurso)` | Por qué |
| --- | --- | --- |
| Disponibilidad de un recurso en una fecha | **un solo shard** | la clave de la consulta es el recurso |
| Verificación previa a reservar (RNF-18) | **un solo shard** | el calendario entero, con su versión, está en una partición: la verificación y el registro son una operación local |
| «Mis reservas» de un estudiante | scatter-gather | sus reservas están repartidas entre los recursos que usó |
| Reporte semanal de ocupación por sede | scatter-gather | los recursos de una sede están en todas las particiones |

Las dos consultas que quedan en scatter-gather son las que más lo toleran. «Mis reservas» es una consulta pequeña de un solo estudiante; si llegara a pesar, se agrega un índice global `id_estudiante → (id_recurso, fecha)` particionado por estudiante, que la convierte en una búsqueda dirigida (el adaptador SQLite ya tiene un índice equivalente: la tabla `indice_reservas`, que se consulta por estudiante). El reporte es semanal, agregado y lo pide Coordinación de Deportes: corre sobre las réplicas asíncronas (sección 4) y puede precalcularse.

**Alternativas descartadas.**

| Clave | Problema |
| --- | --- |
| Sede | Solo 4 valores, así que como mucho 4 particiones; Norte, la sede más grande, sería la partición caliente el día de inscripciones; las sedes nuevas empezarían vacías. |
| Fecha o rango de fechas | Todas las reservas del día de inscripciones caen en la misma partición (partición caliente) y las de años anteriores quedan frías. |
| Estudiante | «Mis reservas» queda dirigida, pero la verificación previa a reservar y la disponibilidad pasan a scatter-gather, y el calendario de un recurso queda partido entre particiones: el límite de 2 reservas por día ya no se puede garantizar en una sola operación. |
| `hash(id_recurso, fecha)` | Reparte aún más parejo y mantiene juntos los datos de un día, pero una reserva recurrente de N semanas tocaría N particiones; con `hash(id_recurso)` las N semanas de la misma cancha están en una sola. |

Dentro de cada partición, la tabla se puede subdividir por año para que los índices de la fecha actual sean pequeños y los 5 años de historial se archiven sin afectar a las consultas del día.

**Cuando se suman las dos sedes nuevas.** Sus recursos reciben identificadores nuevos y el hash los reparte entre las particiones existentes, igual que a los de Norte y Sur: no hay que cambiar consultas, dominio ni casos de uso (RNF-20), porque la sede no forma parte de la clave, solo filtra el reporte. Si el volumen exige más servidores, el hash se aplica sobre un número fijo de particiones lógicas (por ejemplo, 64) repartidas entre los nodos físicos, o con hashing consistente: agregar un nodo mueve solo la parte de las particiones que le toca, en lugar de redistribuir todos los datos.

## 4. Réplicas

Cada partición tiene una primaria y dos réplicas (D-15): una **síncrona**, que confirma cada escritura antes de responder y reemplaza a la primaria si cae sin perder reservas confirmadas (marca P4), y una **asíncrona**, que recibe los cambios con unos segundos de retraso y sirve las lecturas que lo toleran.

| Lectura | Lee de | Por qué |
| --- | --- | --- |
| Verificación previa a reservar | **primaria** | Es la que decide si una reserva se confirma. Una réplica atrasada podría no tener la reserva que otro estudiante acaba de hacer y confirmar una doble reserva o una tercera del mismo día (RNF-18). Además, se lee y se escribe dentro de la misma operación con la versión del calendario. |
| Disponibilidad de un recurso en una fecha | **caché; si no está, primaria** | Si al faltar en la caché se leyera de la réplica asíncrona, se guardaría por 30 s un dato anterior a la última reserva, y la búsqueda siguiente no reflejaría la reserva recién hecha (C-8, RNF-17). |
| «Mis reservas» | **réplica asíncrona**, salvo justo después de que el estudiante escribe | Es frecuente y tolera unos segundos de retraso; leerla de las réplicas descarga las primarias en el pico. |
| Reporte semanal de ocupación por sede | **réplica asíncrona** | Es un agregado de 7 días; unos segundos de retraso no cambian el porcentaje y una consulta pesada no compite con las reservas. |

**Cómo ve un estudiante su propia reserva justo después de hacerla (RNF-19).** Al confirmar, la API guarda en el almacén compartido el momento (o la posición en el registro de la base de datos) de la última escritura de ese estudiante. Durante los segundos siguientes, más que el retraso normal de la réplica, su «mis reservas» se lee de las primarias. Después vuelve a las réplicas. Como cualquier instancia puede atenderlo, ese dato vive en el almacén compartido y no en la instancia que confirmó. Además, la respuesta de `POST /v2/reservas` trae la reserva completa, así que la app la muestra sin esperar ninguna lectura. En la simulación hay una sola copia de los datos, así que esto se cumple siempre.

## 5. Caché y CDN

**Qué se cachea.** La ocupación de cada calendario, es decir, la lista de franjas ocupadas por reservas y bloqueos de un recurso en una fecha, con la clave `id_recurso|fecha` (`clave_cache` en `casos_de_uso/puertos.py`). No se cachea el resultado entero de una búsqueda: la búsqueda de un campus, de un piso o de una sala arma su respuesta con las entradas de cada calendario, así que una reserva invalida una sola entrada y todas las búsquedas la reutilizan.

**Estrategia: cache-aside.** La búsqueda pregunta a la caché; si el dato no está o venció, lo lee de la primaria y lo guarda (`DisponibilidadEnCache.esta_libre`). Descarté write-through, en el que cada reserva escribe también la caché, porque ataría la reserva a la caché (si la caché falla, reservar fallaría) y llenaría la caché con calendarios que nadie consulta.

**Tiempo de vida: 30 segundos** (D-4, RNF-17), configurado en `Configuracion.ttl_cache`.

**Por qué invalidar además del tiempo de vida.** Solo con el tiempo de vida, durante hasta 30 s después de una reserva la búsqueda seguiría mostrando la franja como libre. En el minuto pico, con 400 consultas/s, muchos estudiantes intentarían reservar algo que ya no está y recibirían «no disponible»; y tras una cancelación, la franja liberada no aparecería. Por eso los eventos «ocupada» y «liberada» del calendario borran la entrada en cuanto se guarda el cambio (escenario 5). Solo con la invalidación, en cambio, una invalidación perdida (la instancia se cayó justo después de guardar, o la caché no respondió en ese momento) dejaría el dato viejo para siempre. El tiempo de vida acota ese error a 30 s. Las dos juntas dan frescura inmediata en el caso normal y un límite en el peor caso.

**Lo que la caché nunca hace** es decidir una reserva: la verificación lee el calendario de la primaria (RNF-18). Si la caché se cae, las búsquedas leen la primaria, más lentas pero correctas (marca P7).

**Qué sirve la CDN.** La foto y el mapa del edificio de cada espacio (`ImagenesDelEspacio`, con URLs en `imagenes.reservau.edu.ec`). Son iguales para todos los usuarios, pesan mucho más que una respuesta JSON y casi nunca cambian. La CDN las sirve desde servidores cercanos a los estudiantes, con un almacenamiento de objetos como origen, y ninguna solicitud de imagen llega a la API (RNF-21, marca P8).

**Por qué no en nuestra caché.** La caché de disponibilidad está junto a los servidores de aplicación: las imágenes igual pasarían por la API y consumirían las 430 solicitudes/s de capacidad y el ancho de banda de las instancias. Además, esa caché está pensada para datos pequeños que cambian a cada rato y se invalidan por evento; una imagen es grande, no depende de ninguna reserva y puede vivir días en el borde. Cuando una foto cambia, se publica con una URL nueva en lugar de invalidarla.

## 6. Observer o cola

Regla general (C-9): una solicitud HTTP se atiende completa en una instancia. Lo que tiene que pasar en la misma operación y puede perderse sin dañar datos se distribuye con **Observer** dentro del proceso. Lo que tiene que sobrevivir a una caída, o lo hace otro proceso u otro contexto, viaja por **cola**.

| Evento | Quién lo recibe | Mecanismo | Si quien recibe falla o está en otro servidor |
| --- | --- | --- | --- |
| «Ocupada» (`FranjaOcupada`) | caché de disponibilidad: invalida el calendario | Observer | Si la invalidación falla, el dato viejo dura a lo sumo 30 s por el tiempo de vida, y la reserva ya quedó correcta porque nunca se decide con la caché. Encolarla haría que la búsqueda mostrara la franja libre mientras el mensaje espera. |
| «Ocupada» | lista de espera con plazo: cierra la oferta abierta de esa franja (aceptada si reservó su titular, perdida si reservó otro o un bloqueo, expirada si ya pasaron 15 min) | Observer | Si no llega, la oferta queda abierta, pero aceptarla vuelve a verificar el plazo y el calendario: la reserva se rechaza con «no disponible» y la oferta se cierra. El temporizador la expira a los 15 minutos. |
| «Liberada» (`FranjaLiberada`) | caché de disponibilidad | Observer | Igual que «ocupada». |
| «Liberada» | lista de espera con plazo: ofrece la franja al primero de la fila | Observer | La oferta tiene que salir en el momento, y el observador solo se ejecuta después de guardar el cambio, así que no se ofrece una franja cuya cancelación falló. Riesgo aceptado: si la instancia se cae entre guardar y avisar, esa oferta no se genera (ver [Limitaciones](#limitaciones-conocidas)). |
| Aviso al estudiante (`AvisoSolicitado`): confirmación, oferta, vencimiento, «ya no está disponible», anulación, cancelación, suspensión | trabajador de avisos y proveedor de correo (Norte) o SMS (Sur) | **Cola de avisos** | El proveedor es externo, lento y puede caerse (el incidente de Sur). La reserva responde en cuanto el aviso está en la cola; el trabajador, que puede estar en otro servidor, lo confirma solo después de enviarlo, lo reintenta y al tercer fallo lo pasa a la cola de mensajes muertos con su contenido (RNF-16). |
| Desenlace de una reserva (`DesenlaceDeReserva`): cancelación a tiempo, No-Show, anulación, completada; también la anulación que compensa un cobro cuando la reserva no se pudo guardar (CU-01, 7a3) | trabajador de Pagos | **Cola de desenlaces** | Pagos es otro contexto con su propia base de datos y Reservas no puede escribir en ella (RNF-13). Si Pagos está caído, la cancelación igual responde y el desenlace espera. Si el mensaje llega dos veces, la garantía se resuelve una sola vez (`Garantia.resolver`). |
| Cobro de la garantía | Pagos | Ni Observer ni cola: llamada síncrona `POST /v2/pagos` con el id de la reserva como `Idempotency-Key` (puerto `ServicioDePagos`, adaptador `PagosPorHttp`) | La reserva no se puede confirmar sin el cobro (D-1, D-5). Si la instancia que atiende el cobro se cae, el balanceador lo reenvía a otra con la misma clave y Pagos devuelve la respuesta guardada; si la pasarela no responde, Pagos reintenta con la clave de la garantía y no se cobra dos veces. |
| No-Show de una cancelación tardía | agregado `Solicitante` | Llamada directa en el mismo caso de uso (M-2) | Es parte de la misma operación de cancelar (paso 6 de CU-02); no hay otro proceso que lo reciba. |
| Oferta vencida y reserva finalizada | temporizador (CU-15 y CU-16) | Proceso periódico cada minuto | Corre en dos réplicas y solo actúa la que tiene el candado del almacén compartido (P10). Además, aceptar una oferta revisa el plazo en el momento, así que un temporizador atrasado no deja aceptar una oferta vencida. |

## 7. Contrato REST

**Cabeceras.** `Autorizacion: <id del usuario>` es la autenticación simulada (RF-01): falta o usuario desconocido → 401 en todas las rutas salvo `/salud`. `Idempotency-Key: <clave>` es obligatoria donde se indica y opcional en cualquier otro `POST`. La misma clave con el mismo cuerpo devuelve la respuesta guardada sin volver a procesar; la misma clave con otro cuerpo devuelve 422 `{"error": "Idempotency-Key reutilizada con otro cuerpo"}`. Las claves se guardan por usuario y ruta en el almacén compartido, y no se guardan las respuestas 5xx.

**Respuestas comunes.** Errores: `{"error": "<motivo>"}`. 400 datos inválidos, 401 sin autenticación, 402 problema de pago, 403 sin permiso, 404 no existe, 409 rechazado por una regla, 422 clave reutilizada, 503 la instancia o un servicio externo no respondió.

**Formatos de reserva.**

- v2: `{"id", "recurso", "fecha", "inicio": "18:30", "duracion_min": 90, "fin": "20:00", "estado", "tipo", "requiere_garantia"}`.
- v1: `{"id", "recurso", "fecha", "hora": 18, "inicio": "18:30", "duracion_min": 90, "estado"}`. `hora` es siempre un entero: la hora en que empieza, truncada. `inicio` y `duracion_min` son campos agregados que la app vieja ignora (A-20).

**Idempotente**: «sí» significa que repetir la solicitud no produce un segundo efecto. «Sí (clave)» quiere decir que lo garantiza la `Idempotency-Key`. «Sí (efecto)» quiere decir que la regla de negocio impide el segundo efecto, aunque la segunda respuesta sea un error.

### /v1/ (app antigua)

| Método | Ruta | Cuerpo | Respuestas | Idempotente |
| --- | --- | --- | --- | --- |
| GET | `/v1/disponibilidad?nodo=&fecha=&hora=` | — | 200 `{"nodo", "fecha", "hora", "libres": [...]}` (franja de 60 min); 400 franja inválida o dato faltante; 404 nodo inexistente | Sí |
| POST | `/v1/reservas` | `{"recurso", "fecha", "hora": 18}` (60 min) | 201 reserva v1; 202 reserva v1 en conflicto (capitán con prioridad); 400 «bloque no permitido», «fuera del horario de la sede», «la franja ya empezó»; 402 «sin medio de pago», «cobro rechazado»; 404 recurso inexistente; 409 «no disponible», «límite diario alcanzado», «solicitante suspendido»; 422 si se envía una clave reutilizada | Sí (clave) si la app envía `Idempotency-Key`; la app vieja no la envía, así que no |
| GET | `/v1/reservas/{id}` | — | 200 reserva v1 (también una hecha por /v2/); 404 «reserva inexistente o ajena» | Sí |
| GET | `/v1/mis-reservas` | — | 200 `{"pendientes", "completadas", "no_show", "anuladas", "canceladas", "en_conflicto"}`, cada una una lista de reservas v1 | Sí |
| POST | `/v1/reservas/{id}/cancelacion` | — | 200 `{"resultado": "cancelacion_a_tiempo"}` o `{"resultado": "no_show"}`; 404 «reserva inexistente o ajena»; 409 «reserva ya cancelada, completada o iniciada» | Sí (efecto) |

### /v2/ (app nueva)

| Método | Ruta | Cuerpo | Respuestas | Idempotente |
| --- | --- | --- | --- | --- |
| GET | `/v2/disponibilidad?nodo=&fecha=&inicio=&duracion_min=` | — | 200 `{"nodo", "fecha", "inicio", "duracion_min", "libres": [...]}`; 400; 404 nodo inexistente | Sí |
| POST | `/v2/reservas` (clave obligatoria) | `{"recurso", "fecha", "inicio": "18:30", "duracion_min": 90}` | 201 reserva v2; 202 reserva v2 en conflicto; 400 «falta la cabecera Idempotency-Key» y los de v1; 402; 404; 409; 422 | Sí (clave) |
| GET | `/v2/reservas/{id}` | — | 200 reserva v2 (también una hecha por /v1/); 404 | Sí |
| GET | `/v2/mis-reservas` | — | 200 igual que v1, con reservas v2 | Sí |
| POST | `/v2/reservas/{id}/cancelacion` | — | 200 `{"resultado"}`; 404; 409 | Sí (efecto) |
| POST | `/v2/reservas-recurrentes` | `{"recurso", "fecha_inicio", "inicio", "duracion_min", "semanas": 2-8, "equipo"?, "notas"?}` | 201 `{"reservas": [...]}` (todas o ninguna); 400 semanas fuera de 2 a 8, recurso no permitido, «la franja ya empezó»; 403 solo un capitán; 404; 409 «semana k: no disponible», «solicitante suspendido» | Sí (efecto): la repetición choca con sus propias reservas |
| POST | `/v2/lista-de-espera` | `{"recurso", "fecha", "inicio", "duracion_min"}` | 201 `{"posicion": n}`; 400 bloque u horario inválido, «la franja ya empezó»; 404; 409 «puede reservarla directamente», «ya está en la fila» | Sí (efecto) |
| POST | `/v2/lista-de-espera/aceptacion` (clave obligatoria) | igual que unirse | 201 reserva v2; 400 falta la clave; 402; 409 «no tienes una oferta», «oferta vencida», «límite diario alcanzado», «solicitante suspendido», «no disponible»; 422 | Sí (clave) |
| POST | `/v2/pagos` (clave obligatoria) | `{"reserva", "titular", "monto": "5.00"}` | 201 `{"garantia", "reserva", "estado": "cobrada", "monto"}`; 400 falta la clave o monto inválido; 402 «sin medio de pago», «cobro rechazado»; 403 tarjeta de otro titular; 422; 503 la pasarela no respondió tras 3 intentos | Sí (clave) |
| GET | `/v2/garantias/{id_reserva}` | — | 200 `{"garantia", "estado", "movimientos": [{"tipo", "monto"}]}`; 404 «garantía inexistente» (también si es de otro) | Sí |
| GET | `/v2/cargos?titular=` | — | 200 `{"titular", "cargos": [{"reserva", "monto"}]}`; 403 cargos de otro titular | Sí |
| POST | `/v2/admin/espacios` | `{"padre", "codigo", "nombre", "nivel": "ALA"}` o `{"padre", "codigo", "nombre", "tipo": "SALA"}` | 201 `{"codigo"}`; 400 código repetido, hijo no permitido, nivel o tipo inválido; 403; 404 padre inexistente | Sí (efecto) |
| POST | `/v2/admin/espacios/{codigo}/estado` | `{"estado": "MANTENIMIENTO"}` o `"DISPONIBLE"` | 200 `{"codigo", "estado"}`; 400; 403; 404 | Sí |
| POST | `/v2/admin/espacios/{codigo}/baja` | — | 200 `{"codigo"}`; 400 no se retira un campus ni una mitad; 403; 404; 409 «primero hay que anular esas reservas» | Sí (efecto) |
| POST | `/v2/admin/bloqueos` | `{"motivo", "inicio", "duracion_min", "equipo": [...], "recursos": [...], "fechas": [...]}` | 201 `{"anuladas": [ids]}`; 400; 403; 404 | Sí (clave); sin clave, repetirlo vuelve a registrar el bloqueo |
| POST | `/v2/admin/reservas/{id}/anulacion` | `{"motivo"}` | 200 `{"resultado": "anulacion"}`; 400; 403; 404; 409 | Sí (efecto) |
| GET | `/v2/admin/conflictos?desde=&hasta=` | — | 200 `{"conflictos": [...]}`; 400; 403 | Sí |
| POST | `/v2/admin/conflictos/{id}/resolucion` | — | 200 `{"anuladas": [ids]}`; 403; 404 «conflicto inexistente»; 409 | Sí (efecto) |
| GET | `/v2/admin/reporte-semanal?sede=&desde=` | — | 200 `{"sede", "desde", "hasta", "por_tipo": {tipo: {"horas_ocupadas", "horas_disponibles", "porcentaje"}}}`; 400 sede inválida; 403 (solo administración y coordinación) | Sí |

Sin versión: `GET /salud` → 200 `{"estado": "ok", "instancia"}`, sin autenticación; lo usan los health checks del balanceador.

**Qué cambio obligó a crear /v2/.** El formato de la franja. La app vieja manda y espera `"hora": 18`, un entero, porque las canchas solo se reservan por horas completas. Las salas de estudio empiezan a la media hora y duran 30, 60 o 90 minutos, y eso no cabe en un entero: hace falta `"inicio": "18:30"` y `"duracion_min": 90`. Reemplazar o cambiar el tipo de `hora` en `/reservas` es un cambio incompatible: la mitad de los estudiantes, que no actualizará la app este semestre, enviaría solicitudes que el servidor ya no entiende y recibiría respuestas que su app no sabe leer. Por eso `/v1/` conserva su contrato (entra `hora` y se interpreta como 60 minutos; sale `hora` truncada más campos agregados, que un cliente viejo ignora) y el formato nuevo vive en `/v2/`, con la `Idempotency-Key` obligatoria en las operaciones que cobran: exigirla en `/v1/` también rompería a la app vieja, que no la envía. Las dos versiones leen y escriben las mismas reservas (RNF-22, escenario 9).

## 8. Qué le pasó a la Facade del PSet 2

En el PSet 2, `ReservaFacade` era el único punto de entrada: guardaba en su propio objeto el calendario (`_calendario`), el historial y la lista de conflictos, protegía todo con un `RLock`, elegía la fábrica de cada sede y tenía un método por operación (`reservar_cancha`, `cancelar_reserva`, `reservar_recurrente`, `aplicar_bloqueo`, `consultar_historial`, `resolver_conflictos`). **En el PSet 3 la Facade desaparece**: cada una de sus responsabilidades pasó al lugar que le corresponde en la arquitectura hexagonal.

| Lo que hacía `ReservaFacade` | Dónde está ahora |
| --- | --- |
| Ser la puerta de entrada de los clientes | La API REST (`ApiReservaU`), el adaptador de entrada, que solo traduce HTTP y llama a un caso de uso. Sigue habiendo una interfaz simple hacia afuera, pero sin estado y sin reglas. |
| Un método por operación | Una clase por caso de uso: `ReservarCancha`, `ReservarRecurso`, `CancelarReserva`, `AnularReserva` (antes era `cancelar_reserva(es_admin=True)`), `ReservarDeFormaRecurrente`, `BloquearRecursos`, `ConsultarHistorial`, `GestionarConflictos` y los nuevos. Los pasos comunes de reservar están en `RegistroDeReserva`. |
| Guardar el calendario, el historial y los conflictos en memoria | Repositorios detrás de puertos: un `CalendarioDelRecurso` por recurso y día con su versión. El historial es el estado de cada reserva y los conflictos son reservas en estado `EN_CONFLICTO`. |
| El `RLock` que hacía atómica la verificación | La versión del calendario (bloqueo optimista): un candado en memoria no sirve con 3 instancias, porque cada una tendría el suyo. El segundo en guardar recibe `ConflictoDeVersion` y repite la verificación (C-5). |
| Elegir la fábrica de la sede (Abstract Factory) | El horario es el value object `HorarioDeSede` del calendario, y el canal (correo en Norte, SMS en Sur) lo resuelve el contexto Notificaciones con `Destinatario.para` y los adaptadores `NotificadorPorCorreo` y `NotificadorPorSMS` del puerto `Notificador` (M-5). |
| Notificar dentro de la misma operación | La cola de avisos con su trabajador. |

**Por qué no se conservó.** Era un objeto que lo sabía y lo hacía todo: mezclaba reglas de negocio con infraestructura (memoria, candados, notificaciones), así que no se podía cambiar la memoria por SQLite ni el proveedor de SMS sin tocarla (RNF-23). Además, tenía estado propio: con 3 instancias detrás de un balanceador, cada una tendría una Facade con su propia copia de las reservas, y dos estudiantes podrían reservar la misma franja en instancias distintas (RNF-03, RNF-15).

**Patrones del PSet 2 que siguen.** Strategy (`PoliticaCancelacion`, `ReglaPrioridad`), Factory Method (`CreadorDeReservas`), Builder (`ReservaRecurrenteBuilder`), Prototype (`PlantillaDeBloqueo.clonar`) y Singleton (`Configuracion`, que ahora también guarda el monto de la garantía, el plazo de la oferta, el límite diario y el tiempo de vida de la caché). El Abstract Factory se disuelve, como se explica en la tabla.

## 9. Tabla de decisiones

| Decisión | Requerimiento que la justifica | Alternativa que descartaste | Qué se rompe sin ella | Clases y métodos |
| --- | --- | --- | --- | --- |
| **Arquitectura hexagonal** (puertos y adaptadores) | RNF-23; Tecnología migrará a una base de datos y cambiará de proveedor de SMS | Capas en las que el dominio usa `sqlite3` o el proveedor directamente, o seguir con la Facade del PSet 2 | Cambiar memoria por SQLite o el proveedor de Sur obliga a tocar las reglas; el escenario 11 no daría la misma salida sin editar el dominio | Puertos en `casos_de_uso/puertos.py`: `RepositorioDeReservas`, `Reloj`, `Notificador`, `PasarelaDePagos`, `ServicioDePagos`, `ColaDeMensajes`, `CacheDeDisponibilidad`, `AlmacenDeIdempotencia`, `Bitacora`. Adaptadores `RepositorioEnMemoria`, `RepositorioSQLite`, `NotificadorPorCorreo`, `NotificadorPorSMS`, `PasarelaSimulada`, `PagosPorHttp`, `RelojSimulado`, `ApiReservaU`; `tests/test_capas.py` |
| **Agregado `CalendarioDelRecurso`** (recurso + día, con versión) | RF-24, RF-27, RNF-03, RNF-10 (incidente de las 3 reservas) | Verificar en el caso de uso con «consultar y luego escribir», un candado en memoria como el PSet 2, o un agregado por recurso sin día (enorme y con más contención) | Dos solicitudes simultáneas desde dos teléfonos, en dos instancias, ven 1 reserva cada una y ambas confirman: el estudiante queda con 3; una cancha completa se reserva con una mitad ocupada | `reservar`, `cupo_disponible`, `esta_libre`, `cancelar`, `anular`, `aplicar_bloqueo`, `registrar_conflicto`, `resolver_conflicto`, `version`; `RepositorioDeReservas.guardar` lanza `ConflictoDeVersion`; `RegistroDeReserva.registrar` (7a) |
| **Agregado `Solicitante`** | RF-15, RF-16 (3 No-Show en el mes suspenden 7 días) | Contar los No-Show recorriendo las reservas de todos los calendarios en cada reserva, o guardarlos dentro del calendario | El conteo mensual y la suspensión quedarían repartidos entre calendarios: cada reserva haría scatter-gather para saber si el estudiante está suspendido | `Solicitante.registrar_no_show`, `esta_suspendido`, `no_shows_del_mes`; `Estudiante`, `Capitan`; paso (6) de `CancelarReserva` |
| **Agregado `ListaDeEspera`** (con su `Oferta`) | RF-28 a RF-31, A-14, A-15 | Guardar la fila dentro del calendario (agranda el agregado más disputado) o marcar la oferta como un campo de la reserva | Dos ofertas abiertas para la misma franja, una oferta vencida que vuelve a abrirse, o quien aceptó recibe «ya no está disponible» | `ListaDeEspera.anotar`, `ofrecer`, `aceptar`, `expirar_si_vencio`, `perder`; `EstadoOferta` (ACEPTADA, EXPIRADA y PERDIDA son finales) |
| **Agregado `Garantia`** (contexto Pagos) | RF-32, RF-33, RF-36, RNF-13 | Un campo «garantía pagada» dentro de la reserva | Reservas escribiendo en la contabilidad de Finanzas; un desenlace repetido produce un segundo reembolso | `Garantia.cobrada`, `resolver`, `debe_reembolsar`, `movimientos`; `CobrarGarantia`, `ReembolsarORetenerGarantia`. La garantía guarda el `IdReserva`, no la reserva |
| **Agregado `ArbolDeEspacios`** | RF-06, RF-23 | Una tabla plana de recursos con columnas de edificio y piso | Códigos repetidos, un nodo con dos padres, un proyector colgado de una cancha o una media cancha borrada | `ArbolDeEspacios.agregar`, `retirar`, `nodo`, `recurso`; `NodoEspacial.agregar`, `quitar` |
| **Agregado `Aviso`** (contexto Notificaciones) | RF-22, RNF-16 | Contar los intentos en el trabajador o en el proveedor | Un aviso que se reintenta para siempre o que se descarta sin quedar para revisión | `Aviso.registrar_fallo`, `marcar_entregado`, `mover_a_cola_muerta`; `Destinatario.para` |
| **Composite** | RF-08, RF-23, RF-24, RNF-11 | Una búsqueda con un `if` o un `isinstance` por tipo de nodo, o una consulta distinta por nivel | Agregar el nivel «ala» obliga a reescribir la búsqueda; la cancha completa se reserva a medias | `NodoEspacial.buscar_libres`, `Agrupacion`, `RecursoReservable`, `CanchaDivisible`, `MediaCancha.ubicacion`, `BuscarEspaciosDisponibles` |
| **Observer** | RNF-24, RF-29, RF-31, RNF-17 | Que el calendario llame directamente a la caché y a la lista de espera, o mandar estos eventos por cola | El dominio quedaría atado a la caché; si se avisara antes de guardar, se invalidaría o se ofrecería una franja por una operación que luego falla por versión; por cola, la búsqueda mostraría la franja libre mientras el mensaje espera | `ObservadorDeCalendario.al_ocuparse`, `al_liberarse`; `CalendarioDelRecurso.suscribir`, `avisar_pendientes`; `RepositorioDeReservas.suscribir`; observadores `ListaDeEsperaConPlazo` y `CacheEnMemoriaConTTL` |
| **Caché** (cache-aside, 30 s, invalidación por evento) | RF-08, RNF-14, RNF-17, RNF-18 | Sin caché, write-through, o solo tiempo de vida | Las 400 consultas/s del pico llegan al repositorio (escenario 5: 50 lecturas en vez de 2); o la búsqueda muestra hasta 30 s una franja ya reservada | `DisponibilidadEnCache.esta_libre`, `CacheEnMemoriaConTTL.obtener`, `guardar`, `invalidar`, `clave_cache` |
| **Cola** (avisos y desenlaces) | RF-22, RF-34, RNF-13, RNF-16 (incidente del proveedor de Sur) | Llamar al proveedor y a Pagos dentro de la operación de reservar o cancelar | Con el proveedor caído, la reserva responde error, el estudiante reintenta y recibe «hora ocupada» por su propia reserva; con Pagos caído no se puede cancelar | `ColaEnMemoria.publicar`, `recibir`, `confirmar`, `devolver`, `mover_a_muertos`; `TrabajadorDeAvisos`, `EntregarAviso`; `TrabajadorDePagos`, `ReembolsarORetenerGarantia` |
| **Idempotencia** (`Idempotency-Key` en un almacén compartido) | RF-32, RNF-12 (triple cobro), RNF-15 | Detectar duplicados por titular, monto y minuto; confiar en que el cliente no reintente; guardar las claves en la memoria de cada instancia | El triple cobro; con claves en memoria, el reintento que llega a otra instancia cobra de nuevo (escenario 10) | `ProcesadorIdempotente.ejecutar`, `huella`, `AlmacenCompartido`, `RegistroIdempotente`; el id de la reserva como `Idempotency-Key` en `PagosPorHttp` y la clave `G-{reserva}` ante la pasarela en `CobrarGarantia`; `PasarelaSimulada.cobrar(..., clave)` |
| **Versionado** (`/v1/` y `/v2/`) | RNF-22, A-20 | Cambiar `/reservas` en el mismo lugar, o aceptar los dos formatos en una sola ruta adivinando cuál llegó | La app vieja, que usa la mitad de los estudiantes, deja de funcionar | `_franja`, `reserva_v1` y `reserva_v2` en `adaptadores/api.py`; rutas `/v(1\|2)/...` de `ApiReservaU` |
| **Balanceo** (round robin, health checks, servidores sin estado) | RNF-04, RNF-14 (incidente de las 7:12), RNF-15 | Un servidor más grande (sigue siendo un punto único de falla), sesiones pegajosas o hash de IP, menos conexiones | Una sola caída deja a ReservaU fuera de servicio; con hash de IP, el Wi-Fi del campus manda a todos a la misma instancia | `BalanceadorSimulado.enviar`, `revisar_salud`, `sanas`; `ApiReservaU.atender` y `/salud`; `armar_reservau` (3 instancias) |
| **Clave de partición** `hash(id_recurso)` (no implementada) | RNF-20, RF-35, RF-09, RNF-18 | Por sede, por fecha, por estudiante o `hash(id_recurso, fecha)` (sección 3) | Por estudiante, la verificación previa a reservar sería scatter-gather y el calendario quedaría partido; por fecha, todo el día de inscripciones cae en una partición | La identidad del agregado `(IdRecurso, fecha)`: `RepositorioDeReservas.obtener(recurso, fecha)`; en SQLite, la llave `(recurso, fecha)` y la tabla `indice_reservas` |
| **Réplicas** (primaria + síncrona + asíncrona, no implementadas) | RNF-04, RNF-18, RNF-19 | Solo una primaria, o leer todo de réplicas | Si cae la primaria se pierden reservas confirmadas o se detiene el servicio; si se confirma con una réplica, vuelven las dobles reservas; «mis reservas» no mostraría la reserva recién hecha | Lecturas de la primaria: `cargar_calendario` y `DisponibilidadEnCache._ocupacion`. Lecturas que irían a réplicas: `ConsultarHistorial`, `GenerarReporteSemanal` |

## Validación

- **203 pruebas** con `unittest`, una o más por regla y por escenario. El enunciado no las exige, pero sostienen la implementación. Entre ellas: `test_capas` (dependencias entre capas, y que Reservas no importe nada de Pagos), `test_casos_reservas (test_concurrencia_una_sola_confirmacion)` (dos estudiantes a la misma franja desde hilos distintos, 100 veces: siempre una sola confirmación y ningún cobro sin compensar), `test_repositorios` (el mismo contrato para el repositorio en memoria y el de SQLite), `test_api` (contrato REST, cobro por `POST /v2/pagos`, dos teléfonos a la vez por HTTP, balanceador, red y temporizador) y `test_simulacion` (los 11 escenarios en orden, salida determinista y `Dockerfile`).
- **La simulación es determinista**: dos ejecuciones dan exactamente la misma salida, porque el reloj, la red, la pasarela y los proveedores son simulados.
- **El escenario 11** compara línea a línea la salida del escenario 3 con el repositorio en memoria y con SQLite: imprime `Salidas idénticas: sí (22 líneas)`.
- **Docker.** El contenedor ejecuta `python simulacion.py` sobre `python:3.12-slim` sin dependencias externas. Como prueba equivalente, la carpeta `implementacion/` copiada a un directorio limpio se ejecutó con `python3.12 -I simulacion.py` y terminó con código 0 y la misma salida.
- **Coherencia con los PDF**: `test_nombres_documentados` comprueba que las clases y los métodos que aparecen en los diagramas hexagonal, de secuencia y de estados existen en el código.

## Limitaciones conocidas

- La partición, las réplicas y el par de balanceadores activo-pasivo están justificados aquí, pero no se implementan (así lo pide el enunciado).
- Las listas de espera no tienen control de versión como los calendarios: si dos instancias anotan a dos estudiantes en la misma fila en el mismo instante, una anotación podría perderse. En producción la fila se guarda con un bloqueo de fila en la base de datos.
- Si una instancia se cae justo después de guardar una cancelación y antes de avisar a sus observadores, la caché se corrige sola por el tiempo de vida, pero la oferta a la lista de espera no se genera. En producción se resolvería con una tabla *outbox* escrita en la misma transacción que el calendario.
- La app vieja no envía `Idempotency-Key`. Si su instancia se cae después de confirmar una reserva, recibe 503 y, si reintenta, ve «no disponible» por su propia reserva; la reserva sí aparece en «mis reservas».
- La búsqueda muestra como libres franjas que ya empezaron, aunque reservarlas se rechaza con «la franja ya empezó».
- Anotarse en la fila de un recurso en mantenimiento responde «puede reservarla directamente», pero la reserva responde «no disponible».
- El capitán no puede cancelar su propia solicitud en conflicto; solo la administración la resuelve o la anula.
- El temporizador revisa todos los calendarios cada minuto para completar reservas: suficiente para la simulación, caro en producción, donde se consultaría solo el rango de fechas reciente.
