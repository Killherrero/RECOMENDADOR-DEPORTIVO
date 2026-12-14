# Programación externa del resumen

Estado: **activo desde el 14/12/2026**. Trabajo cron-job.org **9079465**, todos los días a las 05:15 y 06:15 en Europe/Madrid. La prueba externa devolvió HTTP 204, inició GitHub inmediatamente y terminó correctamente sin correo porque detectó el envío de hoy. Ejecución verificada: https://github.com/Killherrero/RECOMENDADOR-DEPORTIVO/actions/runs/49336318979 . Se ha retirado el horario antiguo de GitHub. Primera ejecución automática prevista: 15/12/2026 a las 05:15. El token configurado caduca el 14/03/2027; hay que renovarlo directamente en los paneles antes de esa fecha.

## Configuración en cron-job.org

Un único trabajo, todos los días a las **05:15 y 06:15**, zona **Europe/Madrid**. El segundo arranque consulta el estado y omite el correo si Gmail ya aceptó el resumen. No depende de tener el ordenador encendido.

- URL: `https://api.github.com/repos/Killherrero/RECOMENDADOR-DEPORTIVO/actions/workflows/resumen_diario.yml/dispatches`
- Método: POST.
- Cabeceras: `Accept: application/vnd.github+json`, `Content-Type: application/json`, `X-GitHub-Api-Version: 2022-11-28` y `Authorization: Bearer …`.
- Token **nuevo y fine-grained**, limitado al repositorio `Killherrero/RECOMENDADOR-DEPORTIVO`, permiso **Actions: Read and write**. Se introduce directamente en el panel, nunca en el chat ni en este archivo. Elegir fecha de caducidad y renovarlo antes de que expire. No reutilizar el token de Git Credential Manager.
- Desactivar guardar respuestas. Activar aviso de fallos de la petición en el panel. El éxito de esta petición solo significa que GitHub aceptó el arranque; el resultado del correo se comprueba en la ejecución de GitHub.
- Cuerpo de PRUEBA, sin correo:

```json
{"ref":"main","inputs":{"modo":"ambos","solo_comprobar":true,"forzar_reenvio":false}}
```

La plantilla completa, desactivada y sin credenciales, está en `config/cron-job.json`. Para producción se cambia `solo_comprobar` a `false` y se activa el trabajo. Primero verificar en GitHub que la prueba llegó como `workflow_dispatch`, respetó el modo sin correo y comprobó el historial. Tras validar la conexión externa y activar el trabajo, retirar el bloque `schedule` antiguo de `.github/workflows/resumen_diario.yml`, manteniendo `workflow_dispatch`. Este cambio ya se aplicó el 14/12/2026.

## Protección de los envíos

El flujo completo permanece serializado por `concurrency`. Se consultan los artefactos de ejecuciones del propio workflow en `main`, nunca de otras ramas, CI o pull requests. Las marcas llevan fecha de Madrid, modo, ejecución e intento y se retienen catorce días. Se acepta también el `envio.json` de diagnósticos anteriores durante la transición.

1. Un `aceptado` previo omite el envío, aunque el proceso terminara con fallo de alguna fuente.
2. Una reserva o estado incierto bloquea el reintento automático y pide revisar la bandeja.
3. Un fallo confirmado antes de aceptación permite el segundo intento.
4. Antes de invocar el programa se publica una reserva. Antes de SMTP se guarda `incierto`; después se guarda aceptación o rechazo. Una interrupción o pérdida de confirmación puede requerir revisión manual; no se promete entrega exactamente una vez.
5. Si GitHub no permite consultar las marcas, se detiene el envío. El modo manual normal usa las mismas comprobaciones. `forzar_reenvio` solo se marca expresamente tras comprobar que se desea otro correo.

No borrar los artefactos del día: son el historial del control. El horario externo evita la demora del cron de GitHub, pero sigue dependiendo de que GitHub acepte y ejecute la petición y de que las fuentes y Gmail respondan.

Fuentes: https://cron-job.org/en/faq/ · https://docs.cron-job.org/rest-api.html · https://docs.github.com/en/rest/actions/workflows · https://docs.github.com/en/rest/actions/artifacts
