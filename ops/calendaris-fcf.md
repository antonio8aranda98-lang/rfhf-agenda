# Respaldo público de calendarios FCF

Mientras la FCF rechace la navegación automática, los horarios de los equipos verificados pueden leerse en Calendaris.cat. No se usan proxies, credenciales federativas, cambios de huella ni resolución de desafíos. Se hace un solo intento de la fuente oficial por ejecución; el rechazo activa el respaldo para los demás equipos.

La correspondencia revisada de temporada, equipo, competición y grupo está en `data/calendaris-fcf.json`. Un cambio de equipo, grupo o temporada necesita comprobar de nuevo esa correspondencia. No se resuelven identidades ni se inventan estadísticas usando un calendario.

El proveedor ofrece al público `POST /fcf/request.php` para pedir la actualización de un equipo y `GET /fcf/cal/<id>` para descargar su calendario. Se usan esos mismos puntos, con un cliente identificado, solicitudes espaciadas y caché por equipo y ejecución. Una petición de actualización **no acredita** que el proveedor haya completado la sincronización.

Los partidos conservan `schedule_provider`, `schedule_upstream_checked_at` y `schedule_upstream_pending`. La página muestra el proveedor y la fecha de su última sincronización separada de nuestra descarga. DTSTAMP es la generación del ICS y **no** se usa como fecha de verificación en la FCF. Se rechaza el respaldo si su sincronización tiene más de siete días o no se verifican temporada/equipo/grupo, zona horaria o integridad del evento.

El respaldo guarda fechas, horas y campos, conserva resultados/participaciones ya confirmados e identifica el mismo partido por equipo/rival/jornada/grupo. No permite dar por resuelto el acceso a actas o estadísticas de la FCF. Si también falla el respaldo, se conserva el último dato y se marca sin confirmar. No ocultar ese estado para satisfacer una promesa de cero errores externos.

Fuente: [Calendaris FCF](https://calendaris.cat/fcf/). No añade servicios contratados ni utiliza credenciales de otros proyectos.

## Alta de Ignacio Lautaro Barzola

Su identidad se comprobó directamente en la plantilla y en el acta oficial pública del 28/11/2026: jugador53887090, equipo34032, grupo58161931. La evidencia exacta está en `data/reviewed-fcf-identities.json`; no contiene asignaciones ni inicia altas. El registro propietario sigue siendo quien autoriza el alta y el colaborador.

Solo ante403 y coincidencia exacta de nombre/equipo/temporada se acepta esa evidencia revisada, durante30d, y aun así se exige leer un calendario válido. Se conserva el enlace y la fecha de revisión. Esto permite el primer calendario de la alta solicitada sin inventar ceros estadísticos ni afirmar que se han descargado actas nuevas. Las demás identidades siguen su verificación habitual.

Las representaciones oficial e ICS de un mismo partido FCF se agrupan por grupo, jornada, local y visitante. Para elegir la versión se usa la sincronización del origen, no la descarga reciente de una copia. Un calendario sin resultados no elimina un acta finalizada; se conservan participaciones y ambos jugadores de la cartera.
