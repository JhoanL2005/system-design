"""Repositorio de reservas en SQLite: un registro por calendario con su versión (UPDATE … WHERE version = ?)."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import date

from casos_de_uso.puertos import ConflictoDeVersion, RepositorioDeReservas
from dominio.comun import IdReserva
from dominio.reservas import CalendarioDelRecurso

ESQUEMA = """
CREATE TABLE IF NOT EXISTS calendarios (recurso TEXT, fecha TEXT, version INTEGER, datos TEXT,
                                        PRIMARY KEY (recurso, fecha));
CREATE TABLE IF NOT EXISTS indice_reservas (id TEXT PRIMARY KEY, recurso TEXT, fecha TEXT, solicitante TEXT);
CREATE TABLE IF NOT EXISTS secuencia (nombre TEXT PRIMARY KEY, valor INTEGER);
"""


class RepositorioSQLite(RepositorioDeReservas):
    def __init__(self, ruta: str = ":memory:"):
        super().__init__()
        self._candado = threading.Lock()
        self._con = sqlite3.connect(ruta, check_same_thread=False, isolation_level=None)
        with self._candado:
            self._con.executescript(ESQUEMA)

    def cerrar(self) -> None:
        with self._candado:
            self._con.close()

    def _restaurar(self, datos: str) -> CalendarioDelRecurso:
        return self._preparar(CalendarioDelRecurso.restaurar(json.loads(datos)))

    def obtener(self, recurso, fecha):
        with self._candado:
            self.lecturas += 1
            fila = self._con.execute("SELECT datos FROM calendarios WHERE recurso = ? AND fecha = ?",
                                     (str(recurso), fecha.isoformat())).fetchone()
        return self._restaurar(fila[0]) if fila else None

    def calendario_de_reserva(self, id):
        with self._candado:
            self.lecturas += 1
            fila = self._con.execute("SELECT c.datos FROM indice_reservas i JOIN calendarios c "
                                     "ON c.recurso = i.recurso AND c.fecha = i.fecha WHERE i.id = ?",
                                     (str(id),)).fetchone()
        return self._restaurar(fila[0]) if fila else None

    def _escribir(self, cal: CalendarioDelRecurso) -> int:
        """Dentro de una transacción abierta: lanza ConflictoDeVersion si otro guardó antes."""
        datos = cal.instantanea()
        nueva = cal.version + 1
        datos["version"] = nueva
        clave = (str(cal.recurso), cal.fecha.isoformat())
        if cal.version == 0:
            try:
                self._con.execute("INSERT INTO calendarios VALUES (?, ?, ?, ?)", (*clave, nueva, json.dumps(datos)))
            except sqlite3.IntegrityError:
                raise ConflictoDeVersion(f"{cal.recurso} {cal.fecha}: ya existe") from None
        else:
            cur = self._con.execute("UPDATE calendarios SET version = ?, datos = ? "
                                    "WHERE recurso = ? AND fecha = ? AND version = ?",
                                    (nueva, json.dumps(datos), *clave, cal.version))
            if cur.rowcount != 1:
                raise ConflictoDeVersion(f"{cal.recurso} {cal.fecha}: versión {cal.version} desactualizada")
        self._con.executemany("INSERT OR REPLACE INTO indice_reservas VALUES (?, ?, ?, ?)",
                              [(r["id"], *clave, r["solicitante"]) for r in datos["reservas"]])
        return nueva

    def _en_transaccion(self, cals: list[CalendarioDelRecurso]) -> list[int]:
        with self._candado:
            self._con.execute("BEGIN IMMEDIATE")
            try:
                versiones = [self._escribir(c) for c in cals]
            except BaseException:
                self._con.execute("ROLLBACK")
                raise
            self._con.execute("COMMIT")
            return versiones

    def guardar(self, cal):
        return self._en_transaccion([cal])[0]

    def guardar_todos(self, cals):
        self._en_transaccion(list(cals))

    def nuevo_id(self):
        with self._candado:
            self._con.execute("BEGIN IMMEDIATE")
            self._con.execute("INSERT OR IGNORE INTO secuencia VALUES ('reservas', 0)")
            self._con.execute("UPDATE secuencia SET valor = valor + 1 WHERE nombre = 'reservas'")
            valor = self._con.execute("SELECT valor FROM secuencia WHERE nombre = 'reservas'").fetchone()[0]
            self._con.execute("COMMIT")
        return IdReserva(f"R-{valor:04d}")

    def reservas_de(self, solicitante):
        with self._candado:
            filas = self._con.execute("SELECT DISTINCT c.datos FROM indice_reservas i JOIN calendarios c "
                                      "ON c.recurso = i.recurso AND c.fecha = i.fecha WHERE i.solicitante = ?",
                                      (str(solicitante),)).fetchall()
        vistas = [v for (datos,) in filas for v in CalendarioDelRecurso.restaurar(json.loads(datos))
                  .reservas_de(solicitante)]
        return sorted(vistas, key=lambda v: (v.franja.fecha, v.franja.inicio, str(v.id)))

    def calendarios_entre(self, desde: date, hasta: date):
        with self._candado:
            filas = self._con.execute("SELECT datos FROM calendarios WHERE fecha BETWEEN ? AND ? "
                                      "ORDER BY fecha, recurso", (desde.isoformat(), hasta.isoformat())).fetchall()
        return [self._restaurar(d) for (d,) in filas]
