"""Idempotency-Key: la misma clave con el mismo cuerpo devuelve la misma respuesta sin repetir la operación (D-10)."""
from __future__ import annotations

import copy
import hashlib
import json
from typing import Callable

from casos_de_uso.puertos import AlmacenDeIdempotencia, Bitacora, RegistroIdempotente

CLAVE_REUTILIZADA = "Idempotency-Key reutilizada con otro cuerpo"


def huella(cuerpo: dict) -> str:
    return hashlib.sha256(json.dumps(cuerpo, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


class ProcesadorIdempotente:
    def __init__(self, almacen: AlmacenDeIdempotencia, bitacora: Bitacora):
        self._almacen = almacen
        self._bitacora = bitacora

    def ejecutar(self, alcance: str, clave: str, cuerpo: dict,
                 operacion: Callable[[], tuple[int, dict]]) -> tuple[int, dict]:
        """El alcance (método y ruta) separa claves iguales enviadas a operaciones distintas."""
        actual = huella(cuerpo)
        previo = self._almacen.obtener(alcance, clave)
        if previo is not None:
            if previo.huella != actual:
                self._bitacora.registrar(f"  [idempotencia] {alcance} clave {clave}: otro cuerpo → 422")
                return 422, {"error": CLAVE_REUTILIZADA}
            self._bitacora.registrar(f"  [idempotencia] {alcance} clave {clave}: se devuelve la respuesta guardada")
            return previo.estado, copy.deepcopy(previo.cuerpo)
        estado, respuesta = operacion()
        if estado < 500:
            self._almacen.guardar(alcance, clave, RegistroIdempotente(actual, estado, copy.deepcopy(respuesta)))
        return estado, respuesta
