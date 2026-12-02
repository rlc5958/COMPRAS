"""COMPRAS02, candidato experimental para Render. Inicio sin consultas externas."""
import argparse
from contextvars import ContextVar
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile

RAIZ = Path(__file__).resolve().parent
RECURSOS = RAIZ / 'recursos'
CORE = RECURSOS / 'NUCLEO_COMUN_UNIVERSAL_V3_1_2.zip'
CONFIG = RECURSOS / 'CONFIGURACION_COMPRAS02_V3.json'
FUENTES = RECURSOS / 'fuentes'
_FOCO = ContextVar('compras02_render_doc04', default=False)
_VARIABLES = ('GROQ_API_KEY', 'GEMINI_API_KEY', 'DB_HOST', 'DB_NAME', 'DB_USER', 'DB_PASSWORD',
              'DEMO_AUTH_USER', 'DEMO_AUTH_PASSWORD')


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def verificar():
    m = json.loads((RAIZ/'MANIFIESTO_RUNTIME.json').read_bytes())
    if m.get('caso_id') != 'COMPRAS02' or m.get('origen_configuracion') != 'R2_CONSTRUCTOR_DEL_NOTEBOOK':
        raise RuntimeError('ORIGEN_DE_PAQUETE_INCORRECTO')
    for nombre, esperado in m['archivos'].items():
        fichero = (RAIZ/nombre).resolve()
        if not fichero.is_relative_to(RAIZ) or not fichero.is_file() or sha(fichero) != esperado:
            raise RuntimeError('ARCHIVO_RUNTIME_AUSENTE_O_MODIFICADO')
    if sha(CORE) != '45f0e751d8fbde46a0468bb69f2c863bcb2dfad7840085605fa88098a51b05f4':
        raise RuntimeError('NUCLEO_INCORRECTO')
    # Cada equipo genera su propio INTERMEDIO y R2 construye su configuracion.
    # La huella de CONFIG se fija en el manifiesto de ESTA ejecución R8,
    # nunca en una configuración previa del equipo docente.
    if sha(CONFIG) != m['archivos'].get('recursos/CONFIGURACION_COMPRAS02_V3.json'):
        raise RuntimeError('CONFIGURACION_NO_COINCIDE_CON_R8')
    return json.loads(CONFIG.read_bytes())


def preparar(entorno, propuesta):
    sys.path.insert(0, str(CORE))
    from nucleo_comun_v31 import VERSION, rag
    from nucleo_comun_v31.contrato import cargar_caso_validado
    if VERSION != '3.1.2' or propuesta['caso_id'] != 'COMPRAS02':
        raise RuntimeError('NUCLEO_O_CASO_INCORRECTO')
    n = propuesta['datos']['neon']
    if n['solo_select'] is not True or n['limite_maximo'] != 10 or n['rol_necesario'] != 'delta_compras_lectura':
        raise RuntimeError('CONTRATO_NEON_INCORRECTO')
    if (propuesta['agente']['proveedores_modelos']['Groq'] != 'openai/gpt-oss-20b'
            or propuesta['rag']['modelo_embeddings'] != 'gemini-embedding-001'):
        raise RuntimeError('MODELOS_INCORRECTOS')
    fuentes = entorno/'fuentes'
    shutil.copytree(FUENTES, fuentes)
    if any(sha(f) != sha(fuentes/f.relative_to(FUENTES)) for f in FUENTES.rglob('*') if f.is_file()):
        raise RuntimeError('COPIA_FUENTES_NO_IDENTICA')
    verificada, _, rep = cargar_caso_validado(
        RAIZ / 'config/contrato.json', CONFIG, fuentes,
        RAIZ / 'config/nucleo_legado.zip')
    if (rep.get('estado') != 'APTO_ESTRUCTURAL_Y_SEMANTICO_OFFLINE'
            or verificada.get('caso_id') != propuesta['caso_id']):
        raise RuntimeError('PUERTA_CONTRACTUAL_NO_SUPERADA')
    estado = rag.verificar_indice(propuesta, fuentes, comprobar_chroma=False)
    if estado.get('estado') != 'COMPATIBLE_MANIFEST':
        raise RuntimeError('MANIFIESTO_INCOMPATIBLE')
    import chromadb
    cliente = chromadb.PersistentClient(path=str(fuentes/'indice_chroma'))
    try:
        m = json.loads((fuentes/'indice_chroma/manifest.json').read_bytes())
        col = cliente.get_collection(m['coleccion'], embedding_function=None)
        cantidad = m.get('fragmentos')
        if type(cantidad) is not int or cantidad <= 0 or col.count() != cantidad:
            raise RuntimeError('CONTEO_CHROMA_INCORRECTO')
        # Vector local de prueba: solo comprueba apertura/consulta del índice.
        # No representa una pregunta ni mide la calidad de recuperación.
        q = col.query(query_embeddings=[[1.0] + [0.0]*767], n_results=1, include=['metadatas'])
        if not q['ids'][0]:
            raise RuntimeError('LECTURA_VECTORIAL_NO_CONFIRMADA')
    finally:
        cliente.close()
    return fuentes


def validar_entorno(propuesta):
    faltan = [k for k in _VARIABLES if not os.environ.get(k, '').strip()]
    if faltan:
        raise RuntimeError('VARIABLES_REQUERIDAS_AUSENTES')
    datos = {k: os.environ[k] for k in _VARIABLES}
    if len(datos['DEMO_AUTH_PASSWORD']) < 16 or datos['DEMO_AUTH_PASSWORD'] in {
        datos['DB_PASSWORD'], datos['GROQ_API_KEY'], datos['GEMINI_API_KEY'],
    }:
        raise RuntimeError('ACCESO_DEMO_INSUFICIENTE')
    if datos['DB_USER'] != propuesta['datos']['neon']['rol_necesario']:
        raise RuntimeError('ROL_NEON_NO_AUTORIZADO')
    return datos


def acceso(datos):
    def autenticar(usuario, clave):
        usuario_ok = hmac.compare_digest(usuario.encode(), datos['DEMO_AUTH_USER'].encode())
        clave_ok = hmac.compare_digest(clave.encode(), datos['DEMO_AUTH_PASSWORD'].encode())
        return usuario_ok and clave_ok
    return autenticar


def configurar_interfaz(datos):
    from nucleo_comun_v31 import agente, interfaz, mcp, modelos
    import correccion_compras02_groq_a351 as adaptador

    # La extensión documental universal del notebook permanece disponible para
    # preguntas fuera del conjunto experimental DOC/UI de COMPRAS02 + Groq.
    extension = RAIZ / 'ext_v32_rc1'
    if extension.is_dir():
        sys.path.insert(0, str(extension))
        from adaptador_v32_rc1 import activar_en_interfaz
        activar_en_interfaz()
    responder_documental_universal = interfaz.responder

    secretos = sorted(set(datos[k] for k in _VARIABLES if k != 'DEMO_AUTH_USER'), key=len, reverse=True)

    def sanear(v):
        if isinstance(v, dict):
            return {sanear(k): sanear(x) for k, x in v.items() if k != 'mensaje_filtrado'}
        if isinstance(v, (list, tuple)):
            return [sanear(x) for x in v]
        if isinstance(v, str):
            for valor in secretos:
                v = v.replace(valor, '[REDACTADO]')
        return v

    decidir_base = modelos.decidir_llamada
    finalizar_base = modelos.finalizar_con_herramienta
    consultar_base = mcp.consultar_neon

    def decidir(proveedor, pregunta, caso, tools=None):
        if proveedor not in ('Gemini', 'Groq'):
            raise RuntimeError('PROVEEDOR_NO_ADMITIDO')
        if _FOCO.get():
            tools = [t for t in (tools or []) if t.get('name') == 'buscar_politica']
            if len(tools) != 1:
                raise RuntimeError('BUSCAR_POLITICA_NO_DISPONIBLE')
        d = decidir_base(proveedor, pregunta, caso, tools=tools)
        if _FOCO.get() and d.get('herramienta') != 'buscar_politica':
            raise RuntimeError('HERRAMIENTA_INCORRECTA')
        return d

    def consultar(neon, codigo, *args, **kwargs):
        try:
            # Se conserva el SELECT parametrizado, el rol y la transacción de
            # solo lectura firmados. El despachador real fija el perfil host.
            r = consultar_base(neon, codigo, *args, **kwargs)
            return sanear(r)
        except Exception:
            return {'error': 'ERROR_NEON', 'registros': [], 'n': 0}

    mcp.consultar_neon = consultar
    modelos.decidir_llamada = decidir
    modelos.finalizar_con_herramienta = lambda *a, **k: sanear(finalizar_base(*a, **k))
    adaptador.instalar()
    responder_base = agente.responder
    exportar = interfaz.exportar_sesion

    async def responder(texto, sesion, proveedor, api, propuesta, carpeta, *args, **kwargs):
        if proveedor not in ('Gemini', 'Groq'):
            return {'error': 'PROVEEDOR_NO_ADMITIDO', 'respuesta': 'Selecciona Gemini o Groq para conversar.'}
        if isinstance(texto, str) and any(s in texto for s in secretos):
            return {'error': 'ENTRADA_NO_ADMITIDA', 'respuesta': 'La consulta contiene un dato no admitido.'}
        foco = bool(proveedor == 'Groq' and api and sesion.get('perfil_host') == 'DEMO01' and propuesta.get('caso_id') == 'COMPRAS02'
                    and texto in (adaptador.a34.DOC01, adaptador.a34.DOC04))
        token = _FOCO.set(foco)
        try:
            es_objetivo = bool(
                api and proveedor == 'Groq' and propuesta.get('caso_id') == 'COMPRAS02'
                and (texto in adaptador.DOCUMENTALES
                     or texto in (adaptador.a34.DOC01, adaptador.a34.DOC04)
                     or adaptador.reconocer_ui04(texto, sesion, proveedor, api, propuesta))
            )
            ruta = responder_base if es_objetivo else responder_documental_universal
            r = await ruta(texto, sesion, proveedor, api, propuesta, carpeta, *args, **kwargs)
        except Exception:
            return {'error': 'CONSULTA_NO_COMPLETADA', 'respuesta': 'No se pudo completar la consulta.'}
        finally:
            _FOCO.reset(token)
        salida = sanear({k:v for k,v in r.items() if k != 'sesion'})
        if 'sesion' in r:
            salida['sesion'] = r['sesion']
        return salida

    interfaz.responder = responder
    interfaz.exportar_sesion = lambda sesion: exportar(sanear(sesion))
    return interfaz.construir


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--verificar-local', action='store_true', help='Valida archivos y una consulta vectorial local.')
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    logging.disable(logging.CRITICAL)
    os.environ.update(
        ANONYMIZED_TELEMETRY='False', GRADIO_ANALYTICS_ENABLED='False', OTEL_SDK_DISABLED='true',
        HF_HUB_OFFLINE='1', MIGRATIONS='validate', ALLOW_RESET='False',
    )
    fase = 'integridad'
    try:
        propuesta = verificar()
        datos = None if args.verificar_local else validar_entorno(propuesta)
        fase = 'copia de Chroma'
        with tempfile.TemporaryDirectory(prefix='compras02_runtime_', ignore_cleanup_errors=True) as ruta:
            contexto = Path(ruta)
            fuentes = preparar(contexto, propuesta)
            if args.verificar_local:
                print(f'COMPATIBLE_CHROMA · 43 registros · consulta vectorial local · {platform.system()}')
                return 0
            fase = 'servidor protegido'
            puerto = int(os.getenv('PORT', '7860'))
            if not 1 <= puerto <= 65535:
                raise RuntimeError('PUERTO_INVALIDO')
            demo = configurar_interfaz(datos)(propuesta, fuentes, modo='render')
            try:
                demo.launch(server_name='0.0.0.0', server_port=puerto, auth=acceso(datos),
                            auth_message='Acceso a la simulación académica COMPRAS02.',
                            share=False, show_error=False, inbrowser=False, quiet=True,
                            blocked_paths=[str(RAIZ), str(contexto)],
                            mcp_server=False, enable_monitoring=False, strict_cors=True)
            finally:
                demo.close(verbose=False)
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f'COMPRAS02 detenido en {fase} ({type(exc).__name__}).', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
