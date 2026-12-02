"""Candidata V3.2 RC1: extensión documental verificable del motor V3.1.2.

- No modifica el ZIP firmado del contrato ni ejecuta escrituras.
- R7 invoca el responder V3.1.2 original; solo postprocesa las respuestas de MCP RAG.
- No presenta afirmaciones LLM sin revisión: en el modo gratuito enseña citas canónicas.
- Juicio semántico real: sigue siendo un laboratorio APARTE, no certificado.
- No incorpora reglas de NOVA; usa el listado PDF del caso en P['rag']['pdf'].
"""
from __future__ import annotations
import asyncio
import copy
import hashlib
import re
import unicodedata
from pathlib import Path
from functools import lru_cache
from typing import Any

from motor_evidencias_v322 import construir_catalogo, construir_prompt_estructurado, pagina_originales_pdf
from motor_fidelidad_v323 import preparar_revision, expandir_cita_en_pagina
from paginas_canonicas_v323 import cargar as cargar_canonico

VERSION_CANDIDATA='3.2.0-rc1.3'


@lru_cache(maxsize=6)
def _canonicas(carpeta: str, docs:tuple[str,...],modo:str, firmas:tuple[tuple[str,int,int],...]):
    raiz=Path(carpeta)
    preparado=raiz/'paginas_canonicas_v32.json'
    if preparado.is_file():
        return cargar_canonico(preparado,list(docs),raiz)
    if modo=='render':
        raise FileNotFoundError('RENDER_REQUIERE_PAGINAS_CANONICAS_PREPARADAS')
    return pagina_originales_pdf(raiz,list(docs))


def paginas_autorizadas(propuesta:dict,carpeta:Path,modo:str):
    docs=tuple(propuesta['rag']['pdf'])
    raiz=Path(carpeta).resolve()
    firmas=[]
    for doc in docs:
        p=raiz/doc
        if doc!=Path(doc).name or not p.is_file():
            raise ValueError('PDF_FUERA_DE_CORPUS_O_AUSENTE')
        st=p.stat();firmas.append((doc,st.st_size,st.st_mtime_ns))
    return _canonicas(str(raiz),docs,modo,tuple(firmas))


def _antecedente(sesion:dict)->str:
    historia=sesion.get('historial') or []
    preguntas=[str(x.get('texto','')).strip() for x in historia if isinstance(x,dict) and x.get('rol')=='usuario']
    return preguntas[-1][:500] if preguntas else ''


def _respuesta_abstencion(res:dict,texto:str,origen:str,detalle:str='') -> dict:
    res['respuesta']=texto
    res['origen_extension_v32']=origen
    res['certificacion_documental']=False
    res['diagnostico_v32']=detalle
    ses=res.get('sesion') or {}
    h=ses.get('historial') or []
    if h and isinstance(h[-1],dict) and h[-1].get('rol')=='asistente':
        h[-1]['texto']=texto
        ses['recientes']=copy.deepcopy(h[-6:])
    return res


def _es_rag(propuesta:dict,res:dict)->bool:
    nombre=res.get('herramienta')
    if not nombre:return False
    from nucleo_comun_v31.configuracion import catalogo_herramientas
    return any(x.get('nombre')==nombre and x.get('familia')=='busqueda_rag'
               for x in catalogo_herramientas(propuesta).values())



def _terminos(texto: str) -> set[str]:
    """Solo sirve para PRIORIZAR un extracto, jamás para certificar relevancia."""
    sin_tildes=''.join(c for c in unicodedata.normalize('NFD',texto.casefold()) if not unicodedata.combining(c))
    stop={'que','qué','como','cual','cuando','donde','la','el','los','las','una','uno','un','del','al',
          'en','de','por','para','durante','con','sin','si','se','es','son','y','o','mi','mis',
          'su','sus','me','te','lo','les','a','hace','ocurre','puedo','puede','hacer'}
    return {x for x in re.findall(r'\b[a-z0-9]{3,}\b',sin_tildes) if x not in stop}


def _evidencias_recuperables(pregunta: str, catalogo:dict, paginas:dict, maximos:int=3)->list[dict]:
    """Salvaguarda genérica: solo muestra frases LITERALES ancladas a PDF autorizado.

    No convierte un error de formato del LLM en aprobación, ni reconstruye reglas.
    """
    tokens=_terminos(pregunta)
    if not tokens:return []
    candidatos=[]
    for p in catalogo.values():
        if p.reconstruido:continue
        pagina=paginas.get((p.documento,p.pagina))
        if not pagina:continue
        # Oraciones del texto MCP, nunca síntesis inventadas.
        partes=[t.strip() for t in re.split(r'(?<=[.!?])\s+',p.texto) if len(t.strip())>=35]
        for i,parte in enumerate(partes):
            t=_terminos(parte)
            coincidencia=len(t&tokens)/len(tokens)
            if coincidencia<0.34:continue
            # Obtener texto canónico completo; la página es la fuente de verdad.
            x=expandir_cita_en_pagina(parte,pagina,max_chars=700)
            if not x or x.get('estado')!='ORACION_CANONICA_COMPLETA':
                continue
            canonico=x['texto']
            if len(canonico)<35:continue
            # Preferir el fragmento que coincide en más términos y en mejor similitud.
            sim=p.similitud or 0.0
            candidatos.append((coincidencia,sim,{
                'documento':p.documento,'pagina':p.pagina,'seccion':p.seccion,
                'fuente_id':p.id,'extracto_canonico':canonico,
                'coincidencia_lexica_orientativa':round(coincidencia,3),
                'integridad_pdf':'COMPROBADA','pertinencia_semantica':'NO_CERTIFICADA',
            }, p, partes, i))
    candidatos.sort(key=lambda row:(row[0],row[1]),reverse=True)
    dev=[];vistos=set()
    for score,_,e,p,partes,i in candidatos:
        firma=(e['documento'],e['pagina'],e['extracto_canonico'])
        if firma in vistos:continue
        vistos.add(firma);dev.append(e)
        if len(dev)>=maximos:break
        # Añadir una frase siguiente SOLO de la misma página y sección, si se
        # verifica literalmente. Es CONTEXTO, no respuesta certificada.
        if len(dev)==1 and score>=0.5 and i+1<len(partes):
            pagina=paginas.get((p.documento,p.pagina),'')
            siguiente=expandir_cita_en_pagina(partes[i+1],pagina,max_chars=700)
            if siguiente and siguiente.get('estado')=='ORACION_CANONICA_COMPLETA':
                e2={**e,'extracto_canonico':siguiente['texto'],
                    'coincidencia_lexica_orientativa':0.0,
                    'tipo':'CONTEXTO_INMEDIATO_VERIFICADO'}
                f2=(e2['documento'],e2['pagina'],e2['extracto_canonico'])
                if f2 not in vistos:
                    vistos.add(f2);dev.append(e2)
                    if len(dev)>=maximos:break
    return dev


def _diagnostico_por_afirmacion(revision:dict, raw: str, catalogo_diag:dict)->dict:
    base=revision.get('verificacion_integridad_v322') or {}
    detalles=[]
    for it in revision.get('afirmaciones',[]):
        detalles.append({
            'indice':it.get('indice'),
            'estado_integridad':it.get('integridad'),
            'estado_presentacion':it.get('estado_presentacion'),
            'alertas_deterministas':it.get('alertas_deterministas') or [],
            'fuente':it.get('procedencia'),
            'anclaje_borde_pdf':((base.get('afirmaciones') or [])[it['indice']-1].get('evidencia') or {}).get('validacion_borde') if isinstance(it.get('indice'),int) and len(base.get('afirmaciones') or [])>=it['indice'] and it['indice']>=1 else None,
        })
    return {
        'version':VERSION_CANDIDATA,
        'estado_integridad':revision.get('estado_integridad'),
        'estado_formato':base.get('estado'),
        'errores_integridad':base.get('errores') or [],
        'detalle_afirmaciones':detalles,
        'fragmentos_mcp':catalogo_diag.get('fragmentos_originales'),
        'pasajes_reconstruidos':catalogo_diag.get('pasajes_reconstruidos'),
        'dictamen_semantico':'NO_EVALUADO',
        'respuesta_estructurada_sha256':hashlib.sha256(str(raw).encode('utf-8')).hexdigest(),
        # Registra texto SOLO de la segunda salida LLM, que no contiene contraseñas.
        # El inspector es diagnóstico docente; nunca confundirlo con certificación.
        'respuesta_estructurada_modelo':str(raw)[:6000],
        'certificado':False,
    }


def _salida_rescate(r:dict,pregunta:str,catalogo:dict,paginas:dict,razon:str,diagnostico:dict)->dict:
    extractos=_evidencias_recuperables(pregunta,catalogo,paginas)
    if not extractos:
        visible='No puedo presentar una respuesta suficientemente respaldada con los documentos recuperados.'
        _respuesta_abstencion(r,visible,'REVISION_DOCUMENTAL_PENDIENTE',razon)
    else:
        visible=('No se pudo validar por completo la respuesta generada. '
                 'Encontré estos extractos auténticos del documento; '
                 'su pertinencia para la pregunta todavía debe revisarse:\n\n')
        visible+='\n\n'.join('«'+it['extracto_canonico']+'» — '
                    +it['documento']+' '+it['seccion']+' p.'+str(it['pagina'])
                    for it in extractos)
        _respuesta_abstencion(r,visible,'EXTRACTOS_PDF_VERIFICADOS_RESPUESTA_PENDIENTE',razon)
        r['fuentes_presentadas']=[it['documento']+' '+it['seccion']+' p.'+str(it['pagina']) for it in extractos]
    diagnostico['estado_salida']='NO_CERTIFICADA_CON_EXTRACTOS' if extractos else 'ABSTENCION_SIN_EXTRACTOS'
    diagnostico['extractos_rescate']=extractos
    r['verificacion_v32']=diagnostico
    return r

def construir_responder(agente_original, generar=None):
    """Inyección comprobable; no sustituye ni simula el MCP original."""
    if generar is None:
        from nucleo_comun_v31.modelos import generar

    async def responder_v32(texto:str,sesion:dict,proveedor:str,api_activa:bool,
                            propuesta:dict,carpeta:Path,k_candidatos=None,k_final=None,
                            reranking=False,modo='colab',fecha_consulta=None,**kwargs):
        anterior=_antecedente(sesion)
        # La llamada y el estado V3.1.2 son la ruta operativa real.
        r=await agente_original(texto,sesion,proveedor,api_activa,propuesta,carpeta,
                                k_candidatos=k_candidatos,k_final=k_final,reranking=reranking,
                                modo=modo,fecha_consulta=fecha_consulta,**kwargs)
        if r.get('error') or not _es_rag(propuesta,r):return r
        herramienta=sesion.get('ultima_herramienta') or {}
        result=r.get('resultado_herramienta')
        if not isinstance(result,dict) or not isinstance(result.get('fragmentos'),list):
            return _respuesta_abstencion(r,'No puedo verificar la recuperación documental mediante MCP.',
                                        'SIN_RESULTADO_MCP')
        if herramienta.get('mcp_real_invocado') is not True or herramienta.get('nombre')!=r.get('herramienta'):
            return _respuesta_abstencion(r,'La consulta documental no tiene una invocación MCP verificable.',
                                        'MCP_NO_CONFIRMADO')
        if result.get('sin_evidencia') or result.get('error') or not result['fragmentos']:
            return _respuesta_abstencion(r,'No puedo confirmar esa información con los documentos recuperados.',
                                        'SIN_EVIDENCIA')
        try:
            catalogo,diagnostico=construir_catalogo(result['fragmentos'],list(propuesta['rag']['pdf']))
            if not catalogo:raise ValueError('CATALOGO_SIN_FUENTES_VALIDAS')
            paginas=paginas_autorizadas(propuesta,carpeta,modo)
            prompt=construir_prompt_estructurado(texto,catalogo,antecedente=anterior)
            raw=await asyncio.to_thread(generar,proveedor,prompt)
            revision=preparar_revision(texto,raw,catalogo,paginas_canonicas=paginas)
            auditoria=_diagnostico_por_afirmacion(revision,raw,diagnostico)
            if revision['estado_integridad']=='FORMATO_INVALIDO':
                return _salida_rescate(r,texto,catalogo,paginas,'FORMATO_ESTRUCTURADO_INVALIDO',auditoria)
            # Cada cita es independiente. Una cita inventada se excluye del texto,
            # pero no invalida las demás que ya fueron ancladas al PDF canónico.
            # No se certifica la semántica ni se publica prosa libre del modelo.
            elegibles=[]
            omitidas=0
            if revision['decision']=='RESPONDER':
                afirmaciones=revision.get('afirmaciones',[])
                elegibles=[a for a in afirmaciones
                           if a.get('estado_presentacion')=='CANONICA_COMPLETA'
                           and not a.get('alertas_deterministas')
                           and a.get('integridad') in ('CITA_DIRECTA_VERIFICADA',
                                                       'CITA_RECONSTRUIDA_VERIFICADA',
                                                       'CITA_BORDE_PDF_VERIFICADA')]
                omitidas=len(afirmaciones)-len(elegibles)
                # Sin ninguna cita íntegra, conservar la abstención segura.
                if not elegibles:
                    return _salida_rescate(r,texto,catalogo,paginas,
                                          'NINGUNA_AFIRMACION_CON_INTEGRIDAD',auditoria)
            if revision['decision'] not in ('RESPONDER','ABSTENERSE','ACLARAR'):
                return _salida_rescate(r,texto,catalogo,paginas,'DECISION_DOCUMENTAL_DESCONOCIDA',auditoria)
            texto_visible=revision['respuesta_visible']
            _respuesta_abstencion(
                r,texto_visible,
                'PILOTO_V32_CITAS_CANONICAS_PARCIALES_SIN_CERTIFICAR' if omitidas
                else 'PILOTO_V32_EVIDENCIA_CANONICA_SIN_CERTIFICAR',
                'AFIRMACIONES_NO_PRESENTABLES_OMITIDAS' if omitidas else '')
            auditoria.update({
                'estado_salida':('CITAS_VERIFICADAS_CON_OMISIONES_NO_CERTIFICADAS' if omitidas
                                 else 'EVIDENCIA_ESTRUCTURADA_PRESENTADA_NO_CERTIFICADA'),
                'citas_completas':len(elegibles),
                'afirmaciones_omitidas':omitidas,
                'afirmaciones_total':len(revision.get('afirmaciones',[]))})
            r['verificacion_v32']=auditoria
            r['fuentes_presentadas']=[
                a['procedencia']['documento']+' '+a['procedencia']['seccion']+' p.'+str(a['procedencia']['pagina'])
                for a in elegibles if a.get('procedencia')
            ]
            return r
        except Exception as exc:
            # Nunca publicar prosa no verificada del LLM original al fallar el adaptador.
            return _respuesta_abstencion(r,'La revisión documental está pendiente; no presentaré una afirmación sin verificar.',
                                        'FALLO_SEGURO_DOCUMENTAL',type(exc).__name__)
    return responder_v32


def activar_en_interfaz():
    """Afecta SOLO al objeto interfaz importado en la copia candidata V3.2.

    Preserva las dos pestañas, ACL, sesiones, recuperación y certificados V3.1.
    """
    import nucleo_comun_v31.interfaz as interfaz
    if getattr(interfaz,'_v32_activado',False):return False
    interfaz.responder=construir_responder(interfaz.responder)
    interfaz._v32_activado=True
    return True
