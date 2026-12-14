import io,json,unittest,zipfile,tempfile,os
from pathlib import Path
from unittest.mock import patch,Mock
from resumen.control_diario import decision,leer_archivo_zip,consultar_registros,ErrorControl
DIA='2026-12-14'
def registro(estado,tipo='resultado',ejecucion='10-1',modo='ambos',fecha=DIA):
 return dict(estado=estado,tipo=tipo,ejecucion=ejecucion,modo=modo,fecha=fecha)
def archivo(datos,nombre='envio.json'):
 b=io.BytesIO()
 with zipfile.ZipFile(b,'w') as z:z.writestr(nombre,json.dumps(datos))
 return b.getvalue()
def respuesta(datos=None,contenido=None,links=None):
 r=Mock(content=contenido,links=links or {});r.json.return_value=datos;r.raise_for_status.return_value=None;return r
class ControlDiarioTests(unittest.TestCase):
 def test_no_repite_aceptado_aunque_haya_error_posterior(self):
  self.assertEqual(decision([registro('aceptado'),registro('no_enviado',ejecucion='11-1')],DIA,'ambos')[0],'omitido')
 def test_reserva_sin_resultado_y_estado_incierto_se_bloquean(self):
  for estado in ('reservado','incierto','fallido','desconocido'):
   self.assertEqual(decision([registro(estado)],DIA,'ambos')[0],'bloqueado')
 def test_resultado_sustituye_reserva_solo_mismo_intento(self):
  reserva=registro('reservado',tipo='reserva');fallo=registro('no_enviado')
  for rs in ([reserva,fallo],[fallo,reserva]):self.assertEqual(decision(rs,DIA,'ambos')[0],'permitido')
  self.assertEqual(decision([reserva,registro('no_enviado',ejecucion='11-1')],DIA,'ambos')[0],'bloqueado')
 def test_fallo_confirmado_permite_respaldo_pero_dia_y_modo_se_respetan(self):
  self.assertEqual(decision([registro('rechazado')],DIA,'ambos')[0],'permitido')
  self.assertEqual(decision([registro('aceptado',fecha='2026-12-13')],DIA,'ambos')[0],'permitido')
  self.assertEqual(decision([registro('aceptado',modo='camiseta')],DIA,'ambos')[0],'permitido')
  self.assertEqual(decision([registro('aceptado')],DIA,'eventos')[0],'omitido')
 def test_zip_lee_diagnostico_antiguo_y_rutas_nuevas_sin_extraer(self):
  for nombre in ('envio.json','vista_previa/envio.json','control_diario/reserva.json'):
   self.assertEqual(leer_archivo_zip(archivo({'estado':'aceptado'},nombre))['estado'],'aceptado')
  self.assertIsNone(leer_archivo_zip(archivo({'estado':'omitido'},'control_diario/control.json')))
  for contenido in (b'no zip',archivo({'x':'a'*70000})):
   with self.assertRaises(ErrorControl):leer_archivo_zip(contenido)
 def test_historial_caido_frena_y_no_expone_token(self):
  import requests
  with patch('resumen.control_diario.requests.get',side_effect=requests.ConnectionError('TOKEN_PRIVADO')):
   with self.assertRaises(ErrorControl) as e:consultar_registros('owner/repo','TOKEN_PRIVADO',DIA,'99')
  self.assertNotIn('TOKEN_PRIVADO',str(e.exception))
 def test_paginacion_proveniencia_y_reserva_resultado(self):
  a=dict(name='envio-reserva-2026-12-14-ambos-10-1',id=1,created_at='2026-12-14T05:00:00Z',expired=False,workflow_run=dict(id=10))
  b={**a,'name':a['name'].replace('reserva','resultado'),'id':2}
  origen=dict(path='.github/workflows/resumen_diario.yml',head_branch='main',event='workflow_dispatch')
  paginas=[respuesta({'artifacts':[a]},links={'next':{'url':'x'}}),respuesta({'artifacts':[b]})]
  def get(url,**kwargs):
   if url.endswith('/actions/artifacts'):return paginas.pop(0)
   if url.endswith('/actions/runs/10'):return respuesta(origen)
   estado='reservado' if '/1/zip' in url else 'aceptado'
   return respuesta(contenido=archivo(dict(fecha=DIA,modo='ambos',estado=estado), 'reserva.json' if estado=='reservado' else 'envio.json'))
  with patch('resumen.control_diario.requests.get',side_effect=get):
   registros=consultar_registros('owner/repo','token',DIA,'99')
  self.assertEqual(len(registros),2)
  self.assertEqual(registros[0]['ejecucion'],registros[1]['ejecucion'])
  self.assertEqual(decision(registros,DIA,'ambos')[0],'omitido')
 def test_no_confia_en_artefactos_de_otra_rama_o_workflow(self):
  a=dict(name='diagnostico-10-1',id=1,created_at='2026-12-14T05:00:00Z',workflow_run=dict(id=10))
  for origen in (dict(path='.github/workflows/comprobaciones.yml',head_branch='main',event='push'),dict(path='.github/workflows/resumen_diario.yml',head_branch='feature',event='workflow_dispatch')):
   with patch('resumen.control_diario.requests.get',side_effect=[respuesta({'artifacts':[a]}),respuesta(origen)]) as get:
    self.assertEqual(consultar_registros('owner/repo','token',DIA,'99'),[])
    self.assertEqual(get.call_count,2)
 def test_marca_legacy_aceptada_funciona_sin_metadatos_nuevos(self):
  a=dict(name='diagnostico-10-1',id=1,created_at='2026-12-14T05:00:00Z',workflow_run=dict(id=10))
  origen=dict(path='.github/workflows/resumen_diario.yml',head_branch='main',event='schedule')
  with patch('resumen.control_diario.requests.get',side_effect=[respuesta({'artifacts':[a]}),respuesta(origen),respuesta(contenido=archivo({'estado':'aceptado'}))]):
   self.assertEqual(decision(consultar_registros('owner/repo','token',DIA,'99'),DIA,'ambos')[0],'omitido')
 def test_guardar_estado_registra_fecha_local_y_modo_y_escritura_estricta(self):
  from resumen.__main__ import guardar_estado_envio
  with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'ENVIO_FECHA':DIA,'MODO':'eventos'}):
   guardar_estado_envio(Path(d),{'estado':'aceptado'},estricto=True)
   estado=json.loads((Path(d)/'envio.json').read_text(encoding='utf-8'))
   self.assertEqual((estado['fecha'],estado['modo']),(DIA,'eventos'))
  with patch('pathlib.Path.write_text',side_effect=OSError),self.assertRaises(OSError):guardar_estado_envio(Path('x'),{'estado':'incierto'},estricto=True)
