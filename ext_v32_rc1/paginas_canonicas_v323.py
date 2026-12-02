"""Construcción offline en Colab y lectura sin pypdf en Render.

El JSON NO reemplaza los PDF originales. Debe regenerarse tras un cambio
verificado de los documentos. Nunca aceptar un JSON aportado por el LLM.
"""
from __future__ import annotations
from hashlib import sha256
from pathlib import Path
import json

VERSION='0.2.3-poc'


def exportar(directorio:Path, nombres: list[str], destino:Path):
    from motor_evidencias_v322 import pagina_originales_pdf
    directorio=Path(directorio);destino=Path(destino)
    permitidos=sorted(set(nombres))
    if len(permitidos)!=len(nombres):raise ValueError('DOCUMENTOS_REPETIDOS')
    paginas=pagina_originales_pdf(directorio,permitidos)
    sources=[]
    for doc in permitidos:
        if Path(doc).name != doc:raise ValueError('NOMBRE_DOCUMENTO_INVALIDO')
        data=(directorio/doc).read_bytes()
        sources.append({'documento':doc,'sha256_pdf':sha256(data).hexdigest()})
    rows=[{'documento':doc,'pagina':pag,'texto':texto,
           'sha256_texto':sha256(texto.encode('utf-8')).hexdigest()}
          for (doc,pag),texto in sorted(paginas.items())]
    paquete={'version':VERSION,'no_certifica':True,'documentos':sources,'paginas':rows}
    destino.write_text(json.dumps(paquete,ensure_ascii=False,indent=2),encoding='utf-8')
    return destino


def cargar(ruta:Path, documentos_permitidos: list[str], directorio_pdf:Path|None=None):
    data=json.loads(Path(ruta).read_text(encoding='utf-8'))
    if set(data.keys())!={'version','no_certifica','documentos','paginas'} or data['version']!=VERSION:
        raise ValueError('FORMATO_CANONICO_INVALIDO')
    docs={x['documento']:x['sha256_pdf'] for x in data['documentos']}
    if set(docs) != set(documentos_permitidos):
        raise ValueError('DOCUMENTOS_NO_COINCIDEN')
    if any(Path(d).name!=d or not isinstance(docs[d],str) or len(docs[d])!=64 for d in docs):
        raise ValueError('DOCUMENTOS_CANONICOS_INVALIDOS')
    if directorio_pdf is not None:
        for d,huella in docs.items():
            p=Path(directorio_pdf)/d
            if not p.is_file() or sha256(p.read_bytes()).hexdigest()!=huella:
                raise ValueError('PDF_CAMBIO_RECONSTRUIR_INDICE')
    pages={}
    for item in data['paginas']:
        d,p,t,h=(item[k] for k in ['documento','pagina','texto','sha256_texto'])
        if d not in docs or type(p) is not int or p<1 or not isinstance(t,str) or len(t)>200000:
            raise ValueError('PAGINA_CANONICA_NO_AUTORIZADA')
        if h!=sha256(t.encode('utf-8')).hexdigest():
            raise ValueError('PAGINA_CANONICA_MODIFICADA')
        key=(d,p)
        if key in pages:raise ValueError('PAGINAS_DUPLICADAS')
        pages[key]=t
    return pages

if __name__=='__main__':
    print('Módulo canónico: exportar offline en Colab; cargar JSON en Render sin pypdf.')
