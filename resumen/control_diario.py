"""Comprobación de envíos entre ejecuciones serializadas de GitHub Actions.

La reserva se publica ANTES de invocar SMTP. Si desaparece la ejecución después,
se requiere revisión manual: no se presupone que el mensaje no se entregó.
"""
import argparse
import io
import json
import os
import re
import zipfile
from datetime import datetime
from pathlib import Path

import requests
from .config import MADRID_TZ


class ErrorControl(Exception):
    pass


def decision(registros, fecha, modo):
    relevantes = [r for r in registros if r.get('fecha') == fecha and
                  r.get('modo') in (modo, 'ambos')]
    if any(r.get('estado') == 'aceptado' for r in relevantes):
        return 'omitido', 'El resumen de hoy ya fue aceptado por Gmail.'
    por_ejecucion = {}
    for r in relevantes:
        clave = r['ejecucion']
        # Un resultado definitivo sustituye la reserva de la MISMA ejecución.
        if clave not in por_ejecucion or r.get('tipo') == 'resultado':
            por_ejecucion[clave] = r
    if any(r.get('estado') not in ('no_enviado', 'rechazado') for r in por_ejecucion.values()):
        return 'bloqueado', 'Hay un envío anterior sin confirmación; revisa la bandeja antes de reenviar.'
    return 'permitido', 'No consta un envío previo aceptado o incierto.'


def leer_archivo_zip(contenido):
    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            nombres = [n for n in z.namelist() if Path(n).name in ('envio.json', 'reserva.json')]
            if not nombres and any(Path(n).name == 'control.json' for n in z.namelist()):
                return None  # Comprobación o ejecución omitida; no hubo intento SMTP.
            if len(nombres) != 1 or z.getinfo(nombres[0]).file_size > 65536:
                raise ValueError()
            datos = json.loads(z.read(nombres[0]))
            if not isinstance(datos, dict):
                raise ValueError()
            return datos
    except (ValueError, KeyError, zipfile.BadZipFile, RuntimeError, OSError):
        raise ErrorControl('No se pudo validar un registro anterior; se detiene el envío.') from None


def consultar_registros(repo, token, fecha, run_id):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo) or not token:
        raise ErrorControl('Falta la conexión de GitHub para comprobar los envíos.')
    base = f'https://api.github.com/repos/{repo}'
    headers = {'Authorization':f'Bearer {token}', 'Accept':'application/vnd.github+json'}
    registros = []
    ejecuciones = {}
    try:
        for pagina in range(1, 21):
            r = requests.get(base + '/actions/artifacts', headers=headers,
                             params={'per_page':100, 'page':pagina}, timeout=(5, 20))
            r.raise_for_status()
            payload = r.json()
            if not isinstance(payload.get('artifacts'), list):
                raise ErrorControl('Lista de registros de GitHub incompleta.')
            for a in payload['artifacts']:
                nombre = a['name']
                nuevo = nombre.startswith(('envio-reserva-', 'envio-resultado-'))
                anterior = nombre.startswith('diagnostico-')
                if not (nuevo or anterior):
                    continue
                creada = datetime.fromisoformat(a['created_at'].replace('Z','+00:00')).astimezone(MADRID_TZ).date().isoformat()
                # El nombre nuevo incluye el día de inicio, incluso si termina tras medianoche.
                if (nuevo and not nombre.startswith((f'envio-reserva-{fecha}-',f'envio-resultado-{fecha}-'))) or (anterior and creada != fecha):
                    continue
                if str(a.get('workflow_run',{}).get('id')) == str(run_id):
                    # Intentos anteriores del mismo run SÍ se comprueban.
                    intento = str(os.environ.get('GITHUB_RUN_ATTEMPT','1'))
                    if nuevo and nombre.endswith(f'-{run_id}-{intento}'):
                        continue
                    if anterior and nombre == f'diagnostico-{run_id}-{intento}':
                        continue
                ejecucion_id = int(a['workflow_run']['id'])
                if ejecucion_id not in ejecuciones:
                    run = requests.get(base + f'/actions/runs/{ejecucion_id}', headers=headers, timeout=(5,20))
                    run.raise_for_status()
                    ejecuciones[ejecucion_id] = run.json()
                origen = ejecuciones[ejecucion_id]
                if (origen.get('path') != '.github/workflows/resumen_diario.yml'
                        or origen.get('head_branch') != 'main'
                        or origen.get('event') not in ('schedule','workflow_dispatch')):
                    continue  # Nunca aceptar marcas de otras ramas, CI o pull requests.
                if a.get('expired') or a.get('size_in_bytes',0) > 8_000_000:
                    raise ErrorControl('Registro anterior no disponible; no se puede descartar un duplicado.')
                # La URL se construye a partir del ID; no aceptar URLs arbitrarias de la respuesta.
                descarga = requests.get(base + f"/actions/artifacts/{int(a['id'])}/zip", headers=headers, timeout=(5,20))
                descarga.raise_for_status()
                d = leer_archivo_zip(descarga.content)
                if d is None:
                    continue
                if nuevo and not {'fecha','modo','estado'} <= d.keys():
                    raise ErrorControl('Registro diario incompleto.')
                registros.append({**d, 'fecha':d.get('fecha',creada), 'modo':d.get('modo','ambos'),
                                  'ejecucion':re.sub(r'^envio-(?:reserva|resultado)-\d{4}-\d{2}-\d{2}-(?:ambos|eventos|camiseta)-','',nombre) if nuevo else nombre,
                                  'tipo':'reserva' if nombre.startswith('envio-reserva-') else 'resultado'})
            if 'next' not in r.links:
                return registros
        raise ErrorControl('Demasiados registros: no se puede comprobar el historial completo.')
    except (requests.RequestException, ValueError, KeyError, TypeError):
        raise ErrorControl('No se pudo consultar el historial de envíos; se detiene para evitar duplicados.') from None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--modo', choices=['ambos','eventos','camiseta'], default='ambos')
    parser.add_argument('--salida', type=Path, default=Path('control_diario'))
    parser.add_argument('--forzar', action='store_true')
    args = parser.parse_args()
    args.salida.mkdir(parents=True, exist_ok=True)
    fecha = datetime.now(MADRID_TZ).date().isoformat()
    try:
        estado, motivo = decision(consultar_registros(os.environ.get('GITHUB_REPOSITORY',''),
                                      os.environ.get('GH_TOKEN',''), fecha, os.environ.get('GITHUB_RUN_ID','')), fecha, args.modo)
        if args.forzar:
            estado, motivo = 'permitido', 'Reenvío solicitado expresamente desde la ejecución manual.'
        resumen = dict(fecha=fecha, modo=args.modo, estado=estado, motivo=motivo)
        (args.salida/'control.json').write_text(json.dumps(resumen,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        (args.salida/'reserva.json').write_text(json.dumps(dict(fecha=fecha,modo=args.modo,estado='reservado'))+'\n',encoding='utf-8')
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf-8') as f:
                f.write(f'permitido={str(estado=="permitido").lower()}\nfecha={fecha}\n')
        print(motivo)
        return 1 if estado == 'bloqueado' else 0
    except ErrorControl as error:
        print(str(error))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
