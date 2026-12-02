import ctypes
import json
import os
from pathlib import Path
import sys

import analizador_semantico
from archivos_fuente import leer_fuente
from generador_ci import ErrorGeneracionCI, generar_codigo_intermedio
from generador_tm import ErrorGeneracionTM, generar_codigo_tm
import lexer
import parser_sintactico
from simulador_tm import ESTADO_DETENIDO, ESTADO_ERROR, ESTADO_ESPERANDO_ENTRADA, ejecutar_tm


def parsear_lista_entradas(texto):
    """Convierte una cadena separada por comas o espacios en lista de entradas crudas."""
    if texto is None:
        return []
    if isinstance(texto, (list, tuple)):
        return list(texto)
    limpio = str(texto).replace(",", " ").strip()
    return limpio.split() if limpio else []


def compilar_codigo(fase, codigo, entradas=None, max_pasos=5_000_000, nombre_archivo="programa.tm"):
    """Ejecuta las fases solicitadas del compilador y devuelve el resultado JSON."""
    respuesta = {
        "resultado": "",
        "errores": [],
        "tabla_simbolos": [],
        "fuente": codigo,
    }

    if fase == "lexico":
        tokens, errores = lexer.analizar(codigo)
        respuesta["resultado"] = tokens
        respuesta["errores"] = errores
        return respuesta

    if fase not in ("sintactico", "semantico", "intermedio", "ejecucion"):
        respuesta["errores"].append({"linea": "N/A", "columna": "N/A", "desc": f"Fase desconocida: {fase}"})
        return respuesta

    tokens, errores_lexicos = lexer.analizar(codigo)
    parser = parser_sintactico.Parser(tokens, codigo)
    arbol, errores_sintacticos = parser.parse()

    respuesta["resultado"] = arbol
    respuesta["errores_lexicos"] = errores_lexicos
    respuesta["errores_sintacticos"] = errores_sintacticos
    respuesta["errores"] = errores_lexicos + errores_sintacticos
    respuesta["ast_original"] = arbol

    if fase == "sintactico":
        return respuesta

    respuesta["errores_semanticos"] = []
    respuesta["traza_semantica"] = []
    respuesta["arbol_anotado"] = None
    respuesta["semantico_ejecutado"] = not respuesta["errores"]
    respuesta["implementado"] = True

    if respuesta["semantico_ejecutado"]:
        resultado_sem = analizador_semantico.analizar(arbol)
        respuesta.update(resultado_sem)
        respuesta["resultado"] = resultado_sem["arbol_anotado"]
        respuesta["errores"] = resultado_sem["errores_semanticos"]
        respuesta["semantico_valido"] = not respuesta["errores"]
    else:
        respuesta["resultado"] = "Corrige los errores léxicos o sintácticos antes de analizar la semántica."
        respuesta["semantico_valido"] = False

    if fase == "semantico":
        return respuesta

    # Fase 4: Generación paralela de .tm y .ci
    respuesta["tm_generado"] = False
    respuesta["ci_generado"] = False
    respuesta["codigo_tm"] = ""
    respuesta["instrucciones_tm"] = []
    respuesta["mapa_memoria"] = []
    respuesta["usa_extension_float"] = False
    respuesta["codigo_ci"] = ""
    respuesta["instrucciones_ci"] = []
    respuesta["temporales_ci"] = []
    respuesta["etiquetas_ci"] = []
    respuesta["errores_intermedio"] = []

    if respuesta["semantico_ejecutado"] and respuesta["semantico_valido"]:
        try:
            res_tm = generar_codigo_tm(
                respuesta["arbol_anotado"],
                respuesta["tabla_simbolos"],
                codefile=nombre_archivo,
            )
            res_ci = generar_codigo_intermedio(respuesta["arbol_anotado"], respuesta["tabla_simbolos"])
            respuesta.update({
                "tm_generado": True,
                "ci_generado": True,
                "codigo_tm": res_tm["codigo_tm"],
                "instrucciones_tm": res_tm["instrucciones_tm"],
                "mapa_memoria": res_tm["mapa_memoria"],
                "usa_extension_float": res_tm["usa_extension_float"],
                "codigo_ci": res_ci["codigo_ci"],
                "instrucciones_ci": res_ci["instrucciones_ci"],
                "temporales_ci": res_ci["temporales"],
                "etiquetas_ci": res_ci["etiquetas"],
                "resultado": res_tm["codigo_tm"],
                "errores": [],
            })
        except (ErrorGeneracionTM, ErrorGeneracionCI) as exc:
            err = {"linea": "N/A", "columna": "N/A", "fase": "intermedio", "desc": str(exc)}
            respuesta["errores_intermedio"] = [err]
            respuesta["errores"] = [err]
            respuesta["resultado"] = str(exc)
    else:
        respuesta["errores"] = (
            errores_lexicos + errores_sintacticos + respuesta["errores_semanticos"]
        )
        respuesta["resultado"] = "No se generó código intermedio: corrige los errores de las fases anteriores."

    if fase == "intermedio":
        return respuesta

    # Fase 5: Ejecución en el simulador TM
    respuesta["ejecucion_realizada"] = False
    respuesta["ejecucion"] = None
    respuesta["errores_ejecucion"] = []

    if not respuesta["tm_generado"]:
        respuesta["resultado"] = "No se puede ejecutar: corrige los errores de compilación."
        return respuesta

    snap = ejecutar_tm(respuesta["codigo_tm"], entradas=entradas, max_pasos=max_pasos)
    respuesta["ejecucion"] = snap
    respuesta["ejecucion_realizada"] = True

    if snap["estado"] == ESTADO_ERROR:
        err_rt = snap["error"] or {"codigo": "ERROR_TM", "desc": "Error en tiempo de ejecución."}
        err = {
            "linea": "N/A",
            "columna": "N/A",
            "fase": "ejecucion",
            "codigo": err_rt["codigo"],
            "desc": f"[{err_rt['codigo']}] {err_rt['desc']}",
        }
        respuesta["errores_ejecucion"] = [err]
        respuesta["errores"] = [err]
        respuesta["resultado"] = err["desc"]
    elif snap["estado"] == ESTADO_ESPERANDO_ENTRADA:
        tipo_esp = snap.get("esperando_tipo") or "int"
        respuesta["resultado"] = (
            f"Ejecución pausada: el programa solicita una entrada ({tipo_esp}) para la instrucción IN."
        )
    elif snap["estado"] == ESTADO_DETENIDO:
        salidas = snap.get("salidas", [])
        respuesta["resultado"] = "\n".join(str(s) for s in salidas) if salidas else "(Programa finalizado sin salidas)"

    return respuesta


def exportar_evidencias(respuesta, carpeta):
    destino = Path(carpeta)
    destino.mkdir(parents=True, exist_ok=True)
    campos = {
        "ast_original.json": "ast_original",
        "ast_anotado.json": "arbol_anotado",
        "tabla_simbolos.json": "tabla_simbolos",
        "errores_semanticos.json": "errores_semanticos",
        "traza_semantica.json": "traza_semantica",
    }
    for archivo, campo in campos.items():
        (destino / archivo).write_text(json.dumps(respuesta[campo], ensure_ascii=False, indent=2), encoding="utf-8")
    (destino / "fuente.txt").write_text(respuesta.get("fuente", ""), encoding="utf-8")
    (destino / "resultado_semantico.json").write_text(json.dumps(respuesta, ensure_ascii=False, indent=2), encoding="utf-8")
    errores = respuesta["errores_semanticos"]
    reporte = "\n".join(f"Línea {e['linea']}, columna {e['columna']} [{e['codigo']}]: {e['desc']}" for e in errores)
    if not respuesta["semantico_ejecutado"]:
        reporte = "Análisis semántico no ejecutado: existen errores en fases anteriores."
    (destino / "errores_semanticos.txt").write_text(reporte or "Sin errores semánticos.", encoding="utf-8")


def exportar_codigo_generado(respuesta, carpeta, nombre_base="programa"):
    """Guarda los archivos .tm, .ci y mapa de memoria en la carpeta indicada."""
    destino = Path(carpeta)
    destino.mkdir(parents=True, exist_ok=True)
    ruta_tm = destino / f"{nombre_base}.tm"
    ruta_ci = destino / f"{nombre_base}.ci"
    ruta_mapa = destino / "mapa_memoria.json"
    ruta_tm.write_text(respuesta.get("codigo_tm", ""), encoding="utf-8")
    ruta_ci.write_text(respuesta.get("codigo_ci", ""), encoding="utf-8")
    ruta_mapa.write_text(
        json.dumps(respuesta.get("mapa_memoria", []), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "ruta": str(destino),
        "archivos": [ruta_tm.name, ruta_ci.name, ruta_mapa.name],
    }


def _leer_entradas_stdin(forzar_bloqueo=False):
    """Lee entradas disponibles en stdin sin bloquear tuberías abiertas sin EOF."""
    if sys.stdin is None or sys.stdin.isatty():
        return []
    if forzar_bloqueo:
        return parsear_lista_entradas(sys.stdin.read())
    try:
        fd = sys.stdin.fileno()
        if os.name == "nt":
            import msvcrt
            handle = msvcrt.get_osfhandle(fd)
            kernel32 = ctypes.windll.kernel32
            tipo = kernel32.GetFileType(handle)
            if tipo == 1:  # FILE_TYPE_DISK (archivo redirigido)
                return parsear_lista_entradas(sys.stdin.read())
            if tipo == 3:  # FILE_TYPE_PIPE
                fragmentos = []
                avail = ctypes.c_ulong(0)
                while kernel32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(avail), None):
                    if avail.value <= 0:
                        break
                    chunk = os.read(fd, avail.value)
                    if not chunk:
                        break
                    fragmentos.append(chunk)
                return parsear_lista_entradas(b"".join(fragmentos).decode("utf-8", errors="replace"))
            return []
        import select
        listo, _, _ = select.select([sys.stdin], [], [], 0.0)
        if listo:
            return parsear_lista_entradas(sys.stdin.read())
    except (OSError, ValueError, AttributeError):
        return []
    return []


def _leer_opciones_cli(args):
    opciones = {
        "exportar": None,
        "exportar_tm": None,
        "exportar_ci": None,
        "entradas": None,
        "stdin": False,
    }
    idx = 0
    while idx < len(args):
        flag = args[idx]
        if flag == "--exportar" and idx + 1 < len(args):
            opciones["exportar"] = args[idx + 1]
            idx += 2
        elif flag == "--exportar-tm" and idx + 1 < len(args):
            opciones["exportar_tm"] = args[idx + 1]
            idx += 2
        elif flag == "--exportar-ci" and idx + 1 < len(args):
            opciones["exportar_ci"] = args[idx + 1]
            idx += 2
        elif flag == "--entradas" and idx + 1 < len(args):
            opciones["entradas"] = parsear_lista_entradas(args[idx + 1])
            idx += 2
        elif flag == "--stdin":
            opciones["stdin"] = True
            idx += 1
        else:
            idx += 1
    return opciones


def main():
    if len(sys.argv) < 3:
        return

    fase = sys.argv[1]
    ruta_archivo = sys.argv[2]
    opciones = _leer_opciones_cli(sys.argv[3:])
    respuesta = {"resultado": "", "errores": [], "tabla_simbolos": []}

    try:
        codigo = leer_fuente(ruta_archivo)
        entradas = opciones["entradas"]
        if fase == "ejecucion" and entradas is None:
            pre = compilar_codigo("intermedio", codigo)
            if pre.get("tm_generado") and any(
                i["opcode"] in ("IN", "INF") for i in pre.get("instrucciones_tm", [])
            ):
                entradas = _leer_entradas_stdin(forzar_bloqueo=opciones["stdin"])
            else:
                entradas = []

        nombre_tm = Path(ruta_archivo).with_suffix(".tm").name
        respuesta = compilar_codigo(fase, codigo, entradas=entradas, nombre_archivo=nombre_tm)

        if fase == "semantico" and opciones["exportar"]:
            exportar_evidencias(respuesta, opciones["exportar"])
        elif fase in ("intermedio", "ejecucion") and respuesta.get("tm_generado"):
            if opciones["exportar"]:
                nombre_base = Path(ruta_archivo).stem or "programa"
                exportar_codigo_generado(respuesta, opciones["exportar"], nombre_base=nombre_base)
            if opciones["exportar_tm"]:
                Path(opciones["exportar_tm"]).parent.mkdir(parents=True, exist_ok=True)
                Path(opciones["exportar_tm"]).write_text(respuesta["codigo_tm"], encoding="utf-8")
            if opciones["exportar_ci"]:
                Path(opciones["exportar_ci"]).parent.mkdir(parents=True, exist_ok=True)
                Path(opciones["exportar_ci"]).write_text(respuesta["codigo_ci"], encoding="utf-8")

    except Exception as e:
        error = {"linea": "N/A", "columna": "N/A", "fase": "sistema", "desc": str(e)}
        respuesta["errores"].append(error)
        respuesta["errores_sistema"] = [error]
        if fase == "semantico":
            respuesta["semantico_ejecutado"] = False
            respuesta["semantico_valido"] = False
            respuesta["resultado"] = "No se pudo completar el análisis semántico."

    print(json.dumps(respuesta))


if __name__ == "__main__":
    main()
