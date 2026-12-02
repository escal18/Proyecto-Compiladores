import json
import os
from pathlib import Path
import subprocess
import sys
from tkinter import Tk, filedialog
import uuid

import eel

from archivos_fuente import leer_fuente
from compilador import (
    compilar_codigo,
    exportar_codigo_generado,
    exportar_evidencias,
    parsear_lista_entradas,
)
from simulador_tm import ESTADO_ESPERANDO_ENTRADA, SimuladorTM

BASE_DIR = Path(__file__).resolve().parent
eel.init(str(BASE_DIR / "web"))

# Sesiones activas del simulador TM para lectura interactiva sin bloqueo
SESIONES_TM = {}


@eel.expose
def finalizar_programa():
    print("Se recibió orden de cierre desde el IDE.")
    os._exit(0)


@eel.expose
def abrir_archivo_py():
    ruta = seleccionar_ruta("abrir")
    if ruta:
        try:
            contenido = leer_fuente(ruta)
            return {"ruta": ruta, "contenido": contenido}
        except Exception as e:
            print(f"Error al abrir archivo: {e}")
    return None


@eel.expose
def guardar_archivo_py(contenido, ruta=None):
    if not ruta:
        ruta = seleccionar_ruta("guardar")

    if ruta:
        try:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(contenido)
            return ruta
        except Exception as e:
            print(f"Error al guardar archivo: {e}")
    return None


@eel.expose
def ejecutar_fase_compilador(fase, codigo):
    try:
        if fase == "intermedio":
            return compilar_codigo("intermedio", codigo)

        import tempfile
        with tempfile.TemporaryDirectory(prefix="compilador-") as carpeta:
            ruta_temp = Path(carpeta) / "fuente.txt"
            ruta_temp.write_text(codigo, encoding="utf-8")
            comando = [sys.executable, str(BASE_DIR / "compilador.py"), fase, str(ruta_temp)]
            proceso = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8", timeout=30)
        if proceso.returncode:
            raise RuntimeError(proceso.stderr or "El proceso del compilador falló")
        return json.loads(proceso.stdout)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        return {"resultado": "", "errores": [{"linea": "N/A", "columna": "N/A", "fase": "sistema", "desc": str(error)}]}


@eel.expose
def iniciar_ejecucion_tm(codigo, entradas_iniciales=None):
    """Compila el código fuente actual e inicia una sesión en SimuladorTM."""
    compilacion = compilar_codigo("intermedio", codigo)
    if not compilacion.get("tm_generado"):
        return {**compilacion, "sesion_id": None, "ejecucion": None}

    entradas = parsear_lista_entradas(entradas_iniciales)
    sim = SimuladorTM()
    sim.cargar_texto(compilacion["codigo_tm"], entradas=entradas)
    snapshot = sim.ejecutar()

    sesion_id = None
    if snapshot["estado"] == ESTADO_ESPERANDO_ENTRADA:
        sesion_id = uuid.uuid4().hex
        SESIONES_TM[sesion_id] = sim

    return {**compilacion, "sesion_id": sesion_id, "ejecucion": snapshot}


@eel.expose
def enviar_entrada_tm(sesion_id, valor):
    """Entrega un valor de entrada al simulador pausado y reanuda su ejecución."""
    sim = SESIONES_TM.get(sesion_id)
    if sim is None:
        return {
            "sesion_id": None,
            "ejecucion": None,
            "error_entrada": "No hay una sesión de ejecución activa esperando entrada.",
        }

    try:
        sim.proporcionar_entrada(valor)
    except ValueError as exc:
        return {
            "sesion_id": sesion_id,
            "ejecucion": sim.snapshot(),
            "error_entrada": str(exc),
        }

    snapshot = sim.ejecutar()
    if snapshot["estado"] != ESTADO_ESPERANDO_ENTRADA:
        SESIONES_TM.pop(sesion_id, None)
        return {"sesion_id": None, "ejecucion": snapshot, "error_entrada": None}

    return {"sesion_id": sesion_id, "ejecucion": snapshot, "error_entrada": None}


@eel.expose
def detener_ejecucion_tm(sesion_id):
    """Cancela una sesión de ejecución activa en SimuladorTM."""
    sim = SESIONES_TM.pop(sesion_id, None)
    if sim is None:
        return {"sesion_id": None, "ejecucion": None}
    return {"sesion_id": None, "ejecucion": sim.detener()}


@eel.expose
def exportar_semantico_py(codigo):
    respuesta = ejecutar_fase_compilador("semantico", codigo)
    if not respuesta.get("semantico_ejecutado"):
        return {"error": "Corrige los errores previos antes de exportar las evidencias.", "respuesta": respuesta}
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        carpeta = filedialog.askdirectory(title="Selecciona la carpeta para las evidencias de fase 3")
    finally:
        root.destroy()
    if not carpeta:
        return None
    try:
        exportar_evidencias(respuesta, carpeta)
        return {"ruta": carpeta, "errores_semanticos": len(respuesta["errores_semanticos"])}
    except (OSError, ValueError) as error:
        return {"error": str(error)}


@eel.expose
def exportar_codigo_py(codigo):
    """Exporta los archivos .tm, .ci y mapa de memoria del programa actual."""
    respuesta = compilar_codigo("intermedio", codigo)
    if not respuesta.get("tm_generado"):
        return {
            "error": "Corrige los errores previos antes de exportar el código .tm y .ci.",
            "respuesta": respuesta,
        }
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        carpeta = filedialog.askdirectory(title="Selecciona la carpeta para exportar .tm y .ci")
    finally:
        root.destroy()
    if not carpeta:
        return None
    try:
        return exportar_codigo_generado(respuesta, carpeta)
    except (OSError, ValueError) as error:
        return {"error": str(error)}


def seleccionar_ruta(tipo="guardar"):
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    if tipo == "abrir":
        ruta = filedialog.askopenfilename(filetypes=[("Archivos de texto", "*.txt"), ("Todos los archivos", "*.*")])
    else:
        ruta = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Archivos de texto", "*.txt")])
    root.destroy()
    return ruta


if __name__ == "__main__":
    eel.start("index.html", size=(1200, 850), close_callback=lambda route, websockets: os._exit(0))
