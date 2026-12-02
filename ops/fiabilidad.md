# Funcionamiento y límites de la agenda

## Ciclo operativo

El disparador Render existente solicita `valencia-horarios.yml` cada 15 minutos. La cola `agenda-production` mantiene una sola publicación y no cancela trabajos. El disparo no garantiza que GitHub empiece o termine en ese momento.

El mismo ciclo aplica cambios prioritarios de Antonio, publica sus primeros calendarios, revisa los próximos partidos y continúa las estadísticas vencidas. Los trabajos anteriores de cartera y actualización general se mantienen como respaldo. Ya no se depende únicamente de su programación de GitHub para procesar altas o estadísticas.

Las estadísticas se seleccionan por la última tentativa individual: cuatro horas de lunes a jueves, una hora de viernes a domingo, según Madrid. Es una selección para reintentar, no una garantía de cobertura completa. La tanda respeta un presupuesto común de doce minutos, guarda el avance y continúa por las fichas y federaciones más antiguas. Los cambios nuevos del propietario ceden el turno de manera cooperativa. Los reintentos de actas incompletas mantienen su intervalo mínimo de seis horas.

## Datos válidos y fallos externos

- Una respuesta vacía, un bloqueo o una jornada distinta no justifican borrar partidos ni inventar ceros.
- Un rechazo FFCV 403/429 detiene el resto de grupos y persiste la pausa. El siguiente proceso respeta ese plazo. No se prueban proxies, credenciales ni huellas alternativas.
- Los grupos FFCV que no se han podido consultar conservan fecha y hora, pero quedan sin reconfirmar. Se excluyen del calendario exportado y de los solapes confirmados.
- En navegador, las fechas próximas con más de 24 horas desde su lectura requieren reconfirmación. El respaldo Calendaris usa su fecha de origen y un máximo de siete días, no la fecha de descarga.
- Un estado finalizado futuro sin marcador se señala como contradictorio y no se ofrece como una visita confirmada. Se conserva la evidencia anterior para resolverlo con la fuente.
- Los escudos son independientes de los horarios y se conservan por identidad y temporada. Un nombre ambiguo no sirve para intercambiar imágenes.

## Protección de las publicaciones

`scripts/validate_feed.py` se ejecuta en las tres rutas de publicación. Rechaza duplicados, fechas u horas inválidas, estadísticas negativas, referencias a jugadores inexistentes, mezcla de federaciones y perfiles inactivos. Un fallo detiene la publicación: la web mantiene la versión anterior.

`docs/data/health.json` registra la integridad y los resultados de la última tanda, diferenciando bloqueo deportivo y fallo del proceso. Un job verde acredita que guardó/publicó la agenda; no acredita que todas las federaciones respondieran. La web muestra tandas incompletas y advierte si los datos publicados llevan más de 90 minutos sin renovarse.

La descarga de un archivo inválido o el fallo del registro público no sustituyen los últimos datos válidos del navegador. La consulta del registro puede fallar sin impedir abrir la agenda; se muestra la advertencia y no se simula una asignación nueva.

## Administración y mantenimiento

La agenda y el registro deportivo son públicos. Solo la identidad propietaria fijada en el panel puede editar. Las escrituras comprueban origen, revisión de cartera e identificador de operación. La auditoría no usa altas o bajas ficticias en la cartera real ni comparte credenciales.

Se mantiene el servicio Render ya contratado; no se añade infraestructura. La credencial de disparo introducida por Antonio tenía vencimiento comunicado el 25/02/2027: debe renovarse antes. No se ha leído ni alterado esa credencial. La renovación y los cambios de temporada/equipos son mantenimiento necesario, no correcciones automáticas garantizadas.

Los bloqueos de actas FCF y cualquier ausencia de datos publicados siguen siendo límites externos. La agenda puede conservar datos, reintentar con pausas y avisar; no puede garantizar disponibilidad permanente de una federación ni crear una estadística ausente.
