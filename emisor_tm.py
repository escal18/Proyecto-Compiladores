"""Emisor de instrucciones para la máquina objetivo TM (Tiny Machine).

Equivalente en Python a code.h y code.c del proyecto de referencia de Louden.
Define las convenciones de registros, primitivas de emisión, reserva/ajuste de
saltos y renderizado textual del archivo .tm.
"""

import math
from pathlib import Path

# Convenciones de registros de la máquina TM (Louden / PDF guía de entrega)
AC = 0
AC1 = 1
GP = 5
MP = 6
PC = 7
NUM_REGISTROS = 8

# Aliases en minúscula por compatibilidad con convenciones de code.h
ac = AC
ac1 = AC1
gp = GP
mp = MP
pc = PC

# Conjunto estándar de instrucciones de la Tiny Machine (Louden)
OPCODES_RO = frozenset({"HALT", "IN", "OUT", "ADD", "SUB", "MUL", "DIV"})
OPCODES_RM = frozenset({
    "LD", "ST", "LDA", "LDC",
    "JLT", "JLE", "JGT", "JGE", "JEQ", "JNE",
})

# Extensión de instrucciones para punto flotante y potencia real (Fase 3)
OPCODES_RO_EXT = frozenset({"INF", "OUTF", "ADDF", "SUBF", "MULF", "DIVF", "POWF", "ITOF"})
OPCODES_RM_EXT = frozenset({"LDCF"})
OPCODES_RO_TODOS = OPCODES_RO | OPCODES_RO_EXT
OPCODES_RM_TODOS = OPCODES_RM | OPCODES_RM_EXT


def _es_entero(valor):
    return isinstance(valor, int) and not isinstance(valor, bool)


def _es_numero_finito(valor):
    return (
        isinstance(valor, (int, float))
        and not isinstance(valor, bool)
        and math.isfinite(float(valor))
    )


def _validar_registro(reg, nombre="registro"):
    if not _es_entero(reg) or not (0 <= reg < NUM_REGISTROS):
        raise ValueError(f"{nombre} inválido para TM: {reg!r} (debe ser 0..{NUM_REGISTROS - 1}).")


class EmisorTM:
    """Genera y administra instrucciones numeradas de la máquina objetivo TM."""

    def __init__(self, trace_code=True, opcodes_ro=None, opcodes_rm=None):
        self.trace_code = bool(trace_code)
        self.opcodes_ro = frozenset(opcodes_ro) if opcodes_ro is not None else OPCODES_RO_TODOS
        self.opcodes_rm = frozenset(opcodes_rm) if opcodes_rm is not None else OPCODES_RM_TODOS
        self.emitLoc = 0
        self.highEmitLoc = 0
        self._instrucciones = {}
        self._comentarios_bloque = {}

    @property
    def TraceCode(self):
        return self.trace_code

    @TraceCode.setter
    def TraceCode(self, valor):
        self.trace_code = bool(valor)

    def emitComment(self, c):
        """Registra un comentario independiente en la posición actual si trace_code está activo."""
        if not self.trace_code:
            return
        self._comentarios_bloque.setdefault(self.emitLoc, []).append(str(c))

    def emitRO(self, op, r, s, t, c=""):
        """Emite una instrucción register-only (op r,s,t) y avanza emitLoc."""
        opcode = str(op).upper()
        if opcode not in self.opcodes_ro:
            raise ValueError(f"Opcode RO no soportado: {op!r}.")
        _validar_registro(r, "registro r")
        _validar_registro(s, "registro s")
        _validar_registro(t, "registro t")

        loc = self.emitLoc
        self._instrucciones[loc] = {
            "direccion": loc,
            "tipo": "RO",
            "opcode": opcode,
            "r": r,
            "s": s,
            "t": t,
            "comentario": str(c) if c else "",
        }
        self.emitLoc += 1
        if self.emitLoc > self.highEmitLoc:
            self.highEmitLoc = self.emitLoc
        return loc

    def emitRM(self, op, r, d, s, c=""):
        """Emite una instrucción register-to-memory (op r,d(s)) y avanza emitLoc."""
        opcode = str(op).upper()
        if opcode not in self.opcodes_rm:
            raise ValueError(f"Opcode RM no soportado: {op!r}.")
        _validar_registro(r, "registro r")
        _validar_registro(s, "registro s")
        if opcode in OPCODES_RM_EXT:
            if not _es_numero_finito(d):
                raise ValueError(f"Literal flotante inválido para '{opcode}': {d!r}.")
            valor_d = float(d)
        else:
            if not _es_entero(d):
                raise ValueError(f"Desplazamiento/constante inválido para '{opcode}': {d!r}.")
            valor_d = d

        loc = self.emitLoc
        self._instrucciones[loc] = {
            "direccion": loc,
            "tipo": "RM",
            "opcode": opcode,
            "r": r,
            "d": valor_d,
            "s": s,
            "comentario": str(c) if c else "",
        }
        self.emitLoc += 1
        if self.emitLoc > self.highEmitLoc:
            self.highEmitLoc = self.emitLoc
        return loc

    def emitSkip(self, howMany):
        """Reserva howMany posiciones de código para completar saltos posteriormente."""
        if not _es_entero(howMany) or howMany < 0:
            raise ValueError(f"howMany inválido en emitSkip: {howMany!r}.")
        loc = self.emitLoc
        self.emitLoc += howMany
        if self.emitLoc > self.highEmitLoc:
            self.highEmitLoc = self.emitLoc
        return loc

    def emitBackup(self, loc):
        """Regresa el punto de escritura a una posición previamente reservada."""
        if not _es_entero(loc) or not (0 <= loc <= self.highEmitLoc):
            raise ValueError(
                f"Posición inválida en emitBackup: {loc!r} (rango válido 0..{self.highEmitLoc})."
            )
        self.emitLoc = loc

    def emitRestore(self):
        """Restaura el punto de escritura al final más alto alcanzado (highEmitLoc)."""
        self.emitLoc = self.highEmitLoc

    def emitRM_Abs(self, op, r, a, c=""):
        """Emite una instrucción RM convirtiendo una dirección absoluta en desplazamiento relativo a PC."""
        if not _es_entero(a):
            raise ValueError(f"Dirección destino inválida en emitRM_Abs: {a!r}.")
        desplazamiento = a - (self.emitLoc + 1)
        return self.emitRM(op, r, desplazamiento, PC, c)

    @staticmethod
    def _formatear_operandos(instr):
        if instr["tipo"] == "RO":
            return f"{instr['r']},{instr['s']},{instr['t']}"
        return f"{instr['r']},{instr['d']}({instr['s']})"

    def _formatear_linea(self, instr, mostrar_comentarios):
        operandos = self._formatear_operandos(instr)
        # Formato fiel a CODE.C de Louden: "%3d:  %5s  ... " seguido de "\t<comentario>" sin '*'
        linea = f"{instr['direccion']:3d}:  {instr['opcode']:>5s}  {operandos} "
        if mostrar_comentarios and instr["comentario"]:
            linea += f"\t{instr['comentario']}"
        return linea

    def renderizar(self, incluir_comentarios=None):
        """Devuelve el programa TM completo en formato textual estándar .tm."""
        mostrar = self.trace_code if incluir_comentarios is None else bool(incluir_comentarios)
        lineas = []
        direcciones = sorted(self._instrucciones)

        for loc in direcciones:
            if mostrar and loc in self._comentarios_bloque:
                for com in self._comentarios_bloque[loc]:
                    lineas.append(f"* {com}")
            lineas.append(self._formatear_linea(self._instrucciones[loc], mostrar))

        if mostrar:
            extras = sorted(k for k in self._comentarios_bloque if k not in self._instrucciones)
            for loc in extras:
                for com in self._comentarios_bloque[loc]:
                    lineas.append(f"* {com}")

        return ("\n".join(lineas) + "\n") if lineas else ""

    def instrucciones_estructuradas(self):
        """Devuelve la lista ordenada de instrucciones para visualización tabular en el IDE."""
        return [
            {
                "direccion": instr["direccion"],
                "opcode": instr["opcode"],
                "tipo": instr["tipo"],
                "operandos": self._formatear_operandos(instr),
                "comentario": instr["comentario"],
            }
            for loc in sorted(self._instrucciones)
            for instr in (self._instrucciones[loc],)
        ]

    def escribir_archivo(self, ruta, incluir_comentarios=None):
        """Escribe el programa TM renderizado en un archivo .tm en codificación UTF-8."""
        destino = Path(ruta)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(self.renderizar(incluir_comentarios=incluir_comentarios), encoding="utf-8")
        return destino
