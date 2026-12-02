"""Simulador de la máquina objetivo TM (Tiny Machine) desacoplado de stdin/stdout.

Equivalente en Python a tm.c del proyecto de referencia de Louden. Soporta
ejecución por pasos, pausa y reanudación en instrucciones IN para integración
interactiva con el IDE, y ejecución batch con lista de entradas para CLI/pruebas.
"""

from collections import deque
import math
from pathlib import Path
import re

from emisor_tm import (
    AC,
    AC1,
    GP,
    MP,
    NUM_REGISTROS,
    OPCODES_RM,
    OPCODES_RM_EXT,
    OPCODES_RM_TODOS,
    OPCODES_RO_TODOS,
    PC,
)

ESTADO_LISTO = "listo"
ESTADO_EJECUTANDO = "ejecutando"
ESTADO_ESPERANDO_ENTRADA = "esperando_entrada"
ESTADO_DETENIDO = "detenido"
ESTADO_ERROR = "error"

_RE_RO = re.compile(
    r"^\s*(\d+)\s*:\s*([A-Za-z]+)\s+(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)(?:\s+.*|\*.*)?$"
)
_RE_RM = re.compile(
    r"^\s*(\d+)\s*:\s*([A-Za-z]+)\s+(-?\d+)\s*,\s*(-?\d+)\s*\(\s*(-?\d+)\s*\)(?:\s+.*|\*.*)?$"
)
_RE_RM_FLOAT = re.compile(
    r"^\s*(\d+)\s*:\s*([A-Za-z]+)\s+(-?\d+)\s*,\s*([+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?)\s*\(\s*(-?\d+)\s*\)(?:\s+.*|\*.*)?$"
)


class ErrorCargaTM(ValueError):
    """Error sintáctico o de rango al cargar un archivo o listado .tm."""

    def __init__(self, linea, descripcion):
        self.linea = linea
        self.descripcion = descripcion
        super().__init__(f"Línea {linea}: {descripcion}")


def _truncar_div_entera(a, b):
    """División entera truncada hacia cero (coincide con C y analizador_semantico)."""
    cociente = abs(a) // abs(b)
    return -cociente if (a < 0) != (b < 0) else cociente


def _convertir_entero(valor):
    """Convierte una entrada de usuario/cola a int estricto, rechazando bool o reales."""
    if isinstance(valor, bool):
        raise ValueError(f"Se esperaba un número entero, se recibió booleano: {valor!r}.")
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float):
        raise ValueError(f"Se esperaba un número entero, se recibió real: {valor!r}.")
    if isinstance(valor, str):
        texto = valor.strip()
        if not texto or not re.fullmatch(r"[+-]?\d+", texto):
            raise ValueError(f"Entrada entera no válida: {valor!r}.")
        return int(texto, 10)
    raise ValueError(f"Entrada entera no válida: {valor!r}.")


def _convertir_flotante(valor):
    """Convierte una entrada de usuario/cola a float finito, rechazando bool o NaN/Inf."""
    if isinstance(valor, bool):
        raise ValueError(f"Se esperaba un número real, se recibió booleano: {valor!r}.")
    if isinstance(valor, (int, float)):
        num = float(valor)
    elif isinstance(valor, str):
        texto = valor.strip()
        if not texto or not re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?", texto):
            raise ValueError(f"Entrada real no válida: {valor!r}.")
        num = float(texto)
    else:
        raise ValueError(f"Entrada real no válida: {valor!r}.")
    if not math.isfinite(num):
        raise ValueError(f"Número real fuera de rango o no finito: {valor!r}.")
    return num


def parsear_programa_tm(codigo_tm, iaddr_size=4096, opcodes_ro=None, opcodes_rm=None):
    """Parsea texto .tm en un mapa de memoria de instrucciones {loc: instr}."""
    conjunto_ro = OPCODES_RO_TODOS if opcodes_ro is None else frozenset(opcodes_ro)
    conjunto_rm = OPCODES_RM_TODOS if opcodes_rm is None else frozenset(opcodes_rm)
    imem = {}

    for num_linea, cruda in enumerate(str(codigo_tm).splitlines(), start=1):
        sin_comentario = cruda.strip()
        if not sin_comentario or sin_comentario.startswith("*"):
            continue

        m_ro = _RE_RO.match(sin_comentario)
        if m_ro:
            loc = int(m_ro.group(1))
            op = m_ro.group(2).upper()
            r, s, t = int(m_ro.group(3)), int(m_ro.group(4)), int(m_ro.group(5))
            if op not in conjunto_ro:
                raise ErrorCargaTM(num_linea, f"Opcode RO desconocido '{op}'.")
            if not (0 <= loc < iaddr_size):
                raise ErrorCargaTM(num_linea, f"Dirección de instrucción fuera de rango: {loc}.")
            for nombre, reg in (("r", r), ("s", s), ("t", t)):
                if not (0 <= reg < NUM_REGISTROS):
                    raise ErrorCargaTM(num_linea, f"Registro {nombre} fuera de rango: {reg}.")
            imem[loc] = {"direccion": loc, "tipo": "RO", "opcode": op, "r": r, "s": s, "t": t}
            continue

        m_rm = _RE_RM.match(sin_comentario)
        m_rm_f = None if m_rm else _RE_RM_FLOAT.match(sin_comentario)
        if m_rm or m_rm_f:
            match = m_rm or m_rm_f
            loc = int(match.group(1))
            op = match.group(2).upper()
            r, s = int(match.group(3)), int(match.group(5))
            if op not in conjunto_rm:
                raise ErrorCargaTM(num_linea, f"Opcode RM desconocido '{op}'.")
            if not (0 <= loc < iaddr_size):
                raise ErrorCargaTM(num_linea, f"Dirección de instrucción fuera de rango: {loc}.")
            for nombre, reg in (("r", r), ("s", s)):
                if not (0 <= reg < NUM_REGISTROS):
                    raise ErrorCargaTM(num_linea, f"Registro {nombre} fuera de rango: {reg}.")
            if m_rm_f and op not in OPCODES_RM_EXT:
                raise ErrorCargaTM(num_linea, f"Desplazamiento debe ser entero para '{op}'.")
            if op in OPCODES_RM_EXT:
                d = _convertir_flotante(match.group(4))
            else:
                d = int(match.group(4))
            imem[loc] = {"direccion": loc, "tipo": "RM", "opcode": op, "r": r, "d": d, "s": s}
            continue

        raise ErrorCargaTM(num_linea, f"Formato de instrucción TM inválido: '{sin_comentario}'.")

    return imem


class SimuladorTM:
    """Máquina virtual Tiny Machine pausable y libre de bloqueos de E/S."""

    def __init__(self, daddr_size=1024, iaddr_size=4096, max_pasos=5_000_000):
        self.daddr_size = int(daddr_size)
        self.iaddr_size = int(iaddr_size)
        self.max_pasos = int(max_pasos)
        self.imem = {}
        self._handlers = self._construir_handlers()
        self.reiniciar()

    def _construir_handlers(self):
        return {
            "HALT": self._op_halt,
            "IN": self._op_in,
            "OUT": self._op_out,
            "ADD": lambda instr, pc: self._op_binario(instr, lambda a, b: a + b),
            "SUB": lambda instr, pc: self._op_binario(instr, lambda a, b: a - b),
            "MUL": lambda instr, pc: self._op_binario(instr, lambda a, b: a * b),
            "DIV": self._op_div,
            "LD": self._op_ld,
            "ST": self._op_st,
            "LDA": self._op_lda,
            "LDC": self._op_ldc,
            "JLT": lambda instr, pc: self._op_salto(instr, lambda v: v < 0),
            "JLE": lambda instr, pc: self._op_salto(instr, lambda v: v <= 0),
            "JGT": lambda instr, pc: self._op_salto(instr, lambda v: v > 0),
            "JGE": lambda instr, pc: self._op_salto(instr, lambda v: v >= 0),
            "JEQ": lambda instr, pc: self._op_salto(instr, lambda v: v == 0),
            "JNE": lambda instr, pc: self._op_salto(instr, lambda v: v != 0),
            # Extensión Fase 3: punto flotante y potencia real
            "INF": self._op_inf,
            "OUTF": self._op_outf,
            "LDCF": self._op_ldcf,
            "ITOF": self._op_itof,
            "ADDF": lambda instr, pc: self._op_binario_float(instr, pc, lambda a, b: a + b),
            "SUBF": lambda instr, pc: self._op_binario_float(instr, pc, lambda a, b: a - b),
            "MULF": lambda instr, pc: self._op_binario_float(instr, pc, lambda a, b: a * b),
            "DIVF": self._op_divf,
            "POWF": self._op_powf,
        }

    def cargar_texto(self, codigo_tm, entradas=None):
        """Carga un programa TM desde una cadena de texto y reinicia la máquina."""
        self.imem = parsear_programa_tm(codigo_tm, iaddr_size=self.iaddr_size)
        self.reiniciar(entradas=entradas)

    def cargar_archivo(self, ruta, entradas=None):
        """Carga un archivo .tm desde disco en UTF-8 y reinicia la máquina."""
        contenido = Path(ruta).read_text(encoding="utf-8")
        self.cargar_texto(contenido, entradas=entradas)

    def reiniciar(self, entradas=None):
        """Restablece registros, memoria de datos (dMem[0] = daddr_size - 1) y estado."""
        self.reg = [0] * NUM_REGISTROS
        self.dmem = [0] * self.daddr_size
        if self.daddr_size > 0:
            self.dmem[0] = self.daddr_size - 1
        self.pasos = 0
        self.salidas = []
        self.historial_entradas = []
        self.cola_entradas = deque(entradas) if entradas is not None else deque()
        self.estado = ESTADO_LISTO
        self.error = None
        self.esperando_registro = None
        self.esperando_tipo = None

    def encolar_entradas(self, entradas):
        """Agrega valores a la cola de entradas pendientes para futuras instrucciones IN."""
        self.cola_entradas.extend(entradas)

    def _fallar(self, codigo, pc_actual, desc):
        self.estado = ESTADO_ERROR
        self.error = {"codigo": codigo, "pc": pc_actual, "desc": desc}

    def _op_halt(self, instr, pc_actual):
        self.estado = ESTADO_DETENIDO

    def _op_in(self, instr, pc_actual):
        r = instr["r"]
        if self.cola_entradas:
            bruto = self.cola_entradas.popleft()
            try:
                valor = _convertir_entero(bruto)
            except ValueError as exc:
                self._fallar("ENTRADA_INVALIDA", pc_actual, str(exc))
                return
            self.reg[r] = valor
            self.historial_entradas.append(valor)
            self.estado = ESTADO_EJECUTANDO
        else:
            self.estado = ESTADO_ESPERANDO_ENTRADA
            self.esperando_registro = r
            self.esperando_tipo = "int"

    def _op_out(self, instr, pc_actual):
        self.salidas.append(self.reg[instr["r"]])

    def _op_binario(self, instr, fn):
        self.reg[instr["r"]] = fn(self.reg[instr["s"]], self.reg[instr["t"]])

    def _op_div(self, instr, pc_actual):
        divisor = self.reg[instr["t"]]
        if divisor == 0:
            self._fallar("DIVISION_CERO", pc_actual, "División entera por cero en instrucción DIV.")
            return
        self.reg[instr["r"]] = _truncar_div_entera(self.reg[instr["s"]], divisor)

    def _op_ld(self, instr, pc_actual):
        addr = instr["d"] + self.reg[instr["s"]]
        if not (0 <= addr < self.daddr_size):
            self._fallar("DMEM_ERR", pc_actual, f"Lectura fuera de dMem en dirección {addr}.")
            return
        self.reg[instr["r"]] = self.dmem[addr]

    def _op_st(self, instr, pc_actual):
        addr = instr["d"] + self.reg[instr["s"]]
        if not (0 <= addr < self.daddr_size):
            self._fallar("DMEM_ERR", pc_actual, f"Escritura fuera de dMem en dirección {addr}.")
            return
        self.dmem[addr] = self.reg[instr["r"]]

    def _op_lda(self, instr, pc_actual):
        self.reg[instr["r"]] = instr["d"] + self.reg[instr["s"]]

    def _op_ldc(self, instr, pc_actual):
        self.reg[instr["r"]] = instr["d"]

    def _op_salto(self, instr, condicion):
        addr = instr["d"] + self.reg[instr["s"]]
        if condicion(self.reg[instr["r"]]):
            self.reg[PC] = addr

    def _op_inf(self, instr, pc_actual):
        r = instr["r"]
        if self.cola_entradas:
            bruto = self.cola_entradas.popleft()
            try:
                valor = _convertir_flotante(bruto)
            except ValueError as exc:
                self._fallar("ENTRADA_INVALIDA", pc_actual, str(exc))
                return
            self.reg[r] = valor
            self.historial_entradas.append(valor)
            self.estado = ESTADO_EJECUTANDO
        else:
            self.estado = ESTADO_ESPERANDO_ENTRADA
            self.esperando_registro = r
            self.esperando_tipo = "float"

    def _op_outf(self, instr, pc_actual):
        self.salidas.append(float(self.reg[instr["r"]]))

    def _op_ldcf(self, instr, pc_actual):
        self.reg[instr["r"]] = float(instr["d"])

    def _op_itof(self, instr, pc_actual):
        self.reg[instr["r"]] = float(self.reg[instr["s"]])

    def _op_binario_float(self, instr, pc_actual, fn):
        try:
            res = float(fn(float(self.reg[instr["s"]]), float(self.reg[instr["t"]])))
            if not math.isfinite(res):
                raise OverflowError("Resultado flotante no finito.")
        except (OverflowError, ValueError) as exc:
            self._fallar("DESBORDAMIENTO_FLOAT", pc_actual, str(exc))
            return
        self.reg[instr["r"]] = res

    def _op_divf(self, instr, pc_actual):
        divisor = float(self.reg[instr["t"]])
        if divisor == 0.0:
            self._fallar("DIVISION_CERO", pc_actual, "División flotante por cero en instrucción DIVF.")
            return
        self._op_binario_float(instr, pc_actual, lambda a, b: a / b)

    def _op_powf(self, instr, pc_actual):
        base = float(self.reg[instr["s"]])
        exponente = float(self.reg[instr["t"]])
        if base == 0.0 and exponente < 0.0:
            self._fallar("DOMINIO_POTENCIA", pc_actual, "No se puede elevar 0.0 a un exponente negativo.")
            return
        if base < 0.0 and not exponente.is_integer():
            self._fallar(
                "DOMINIO_POTENCIA",
                pc_actual,
                "Base negativa con exponente fraccionario no produce un resultado real.",
            )
            return
        try:
            res = base ** exponente
            if isinstance(res, complex) or not math.isfinite(float(res)):
                raise ValueError("Resultado de potencia fuera de rango o no real.")
        except (ArithmeticError, ValueError) as exc:
            self._fallar("DOMINIO_POTENCIA", pc_actual, f"Error en potencia: {exc}")
            return
        self.reg[instr["r"]] = float(res)

    def paso(self):
        """Ejecuta una sola instrucción si la máquina está lista o en ejecución."""
        if self.estado in (ESTADO_DETENIDO, ESTADO_ERROR, ESTADO_ESPERANDO_ENTRADA):
            return self.snapshot()

        if self.pasos >= self.max_pasos:
            self._fallar(
                "LIMITE_PASOS",
                self.reg[PC],
                f"Se alcanzó el límite máximo de {self.max_pasos} pasos (posible ciclo infinito).",
            )
            return self.snapshot()

        pc_actual = self.reg[PC]
        if pc_actual < 0 or pc_actual >= self.iaddr_size or pc_actual not in self.imem:
            self._fallar(
                "IMEM_ERR",
                pc_actual,
                f"Dirección de instrucción inválida o sin código en PC={pc_actual}.",
            )
            return self.snapshot()

        instr = self.imem[pc_actual]
        self.reg[PC] = pc_actual + 1
        self.pasos += 1
        self.estado = ESTADO_EJECUTANDO

        handler = self._handlers.get(instr["opcode"])
        if handler is None:
            self._fallar("OPCODE_INVALIDO", pc_actual, f"Instrucción no implementada: {instr['opcode']}.")
            return self.snapshot()

        handler(instr, pc_actual)
        return self.snapshot()

    def proporcionar_entrada(self, valor):
        """Suministra el dato solicitado por una instrucción IN/INF en pausa."""
        if self.estado != ESTADO_ESPERANDO_ENTRADA:
            raise RuntimeError(
                f"El simulador no está esperando entrada (estado actual: '{self.estado}')."
            )
        dato = _convertir_flotante(valor) if self.esperando_tipo == "float" else _convertir_entero(valor)
        self.reg[self.esperando_registro] = dato
        self.historial_entradas.append(dato)
        self.esperando_registro = None
        self.esperando_tipo = None
        self.estado = ESTADO_EJECUTANDO
        return self.snapshot()

    def ejecutar(self, entradas=None):
        """Ejecuta hasta detenerse, encontrar error o pausar esperando una entrada."""
        if entradas is not None:
            self.encolar_entradas(entradas)
        while self.estado in (ESTADO_LISTO, ESTADO_EJECUTANDO):
            self.paso()
        return self.snapshot()

    def detener(self):
        """Detiene manualmente la ejecución actual."""
        self.esperando_registro = None
        self.esperando_tipo = None
        self.estado = ESTADO_DETENIDO
        return self.snapshot()

    def obtener_memoria_datos(self, inicio=0, cantidad=None):
        """Devuelve una copia del rango solicitado de dMem."""
        fin = self.daddr_size if cantidad is None else min(self.daddr_size, inicio + cantidad)
        return list(self.dmem[max(0, inicio):fin])

    def snapshot(self):
        """Devuelve el estado completo de la máquina en un dict serializable a JSON."""
        return {
            "estado": self.estado,
            "pc": self.reg[PC],
            "registros": {
                "ac": self.reg[AC],
                "ac1": self.reg[AC1],
                "gp": self.reg[GP],
                "mp": self.reg[MP],
                "pc": self.reg[PC],
                "todos": list(self.reg),
            },
            "salidas": list(self.salidas),
            "entradas_consumidas": list(self.historial_entradas),
            "pasos": self.pasos,
            "esperando_entrada": self.estado == ESTADO_ESPERANDO_ENTRADA,
            "esperando_tipo": self.esperando_tipo,
            "error": dict(self.error) if self.error else None,
        }


def ejecutar_tm(codigo_tm, entradas=None, max_pasos=5_000_000, daddr_size=1024, iaddr_size=4096):
    """Función auxiliar para cargar y ejecutar un listado .tm en modo batch."""
    sim = SimuladorTM(daddr_size=daddr_size, iaddr_size=iaddr_size, max_pasos=max_pasos)
    sim.cargar_texto(codigo_tm, entradas=entradas)
    return sim.ejecutar()
