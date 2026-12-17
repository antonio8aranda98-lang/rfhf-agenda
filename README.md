# RFHF · Agenda de scouting

[Agenda pública](https://antonio8aranda98-lang.github.io/rfhf-agenda/) · [Panel de Antonio](https://rfhf-control-antonio.opalescentpaper1.chatgpt.site/)

Elige federación y colaborador para consultar los partidos del sábado y domingo. Las fichas y comparativas muestran partidos del equipo, convocatorias, titularidades, suplencias, minutos y goles. Los encuentros reprogramados entre semana siguen consultables. Un partido del equipo no confirma la convocatoria del jugador.

Los enfrentamientos entre jugadores activos producen un aviso destacado aunque pertenezcan a distintos colaboradores. Los equipos se vinculan por sus códigos oficiales cuando están disponibles; no se mezclan equipos A y B.

## Gestión

Antonio inicia sesión en el panel, completa el formulario y pulsa **Guardar cambios**. El servidor autoriza únicamente la identidad vinculada a Antonio. Los visitantes consultan; no modifican la cartera.

Las altas se identifican en la plantilla federativa y se comprueba su calendario antes de activarlas. Las bajas y asignaciones se leen en la agenda cada 30 segundos. Las altas, correcciones y reactivaciones tienen prioridad sobre las identidades antiguas pendientes: primero se publica el calendario y después se completan las actas y estadísticas. Actions comprueba cambios cada cinco minutos, sujeto a retrasos de GitHub y disponibilidad de la fuente; no es un plazo garantizado de publicación. Los errores aparecen en el panel. Sin altas nuevas se reintentan tandas de hasta dos identidades antiguas, con al menos 30 minutos entre intentos por jugador, y hasta tres primeros calendarios contando esas identidades. No hay incidencias que gestionar en GitHub.

El registro deseado se guarda en D1. Su endpoint de lectura contiene solo datos deportivos y asignaciones que el propietario autorizó como públicos. `scripts/registry_remote.py` genera el registro federativo validado en `data/roster.json`, retira inactivos de partidos compartidos y publica estados en `docs/data/registry-status.json`. Un fallo de red conserva la última cartera válida. El código del panel vive en el checkout independiente e ignorado `admin-site/`, enlazado a su repositorio de Sites; las credenciales no se guardan en los repositorios.

Las altas y los cambios de club recibidos desde Hundra OS buscan automáticamente su equipo oficial usando nombre completo, club, filial y liga, sin pedir un enlace. Solo se publica un resultado único con identidad, temporada y calendario verificados. Los bloqueos de la federación, las fichas aún no publicadas y las coincidencias ambiguas quedan pendientes y se reintentan; no se mantiene el calendario del club anterior. Las asignaciones conservan la verificación existente.

[Guía de gestión](documentation/gestion.md).

## Datos y cobertura

Los conectores usan las páginas y consultas públicas de las federaciones, con peticiones limitadas a los equipos seguidos. Guardan fuente, fecha y cobertura. Un dato ausente se muestra como «—», nunca como cero. Las asistencias no están validadas.

BeSoccer está integrado como fuente principal alternativa o complemento opcional de una ficha federativa. El panel acepta enlaces del equipo y del jugador, y permite añadirlos a registros existentes. Se verifica el nombre completo con la ficha, la pertenencia a la plantilla y el ámbito de temporada y competición. Los partidos se filtran por equipo, competición, año e intervalo de temporada, y los horarios con zona se convierten a Europe/Madrid. Se leen páginas HTML públicas con identificador de aplicación, ritmo limitado y caché por ejecución; no se ejecuta JavaScript remoto. Las redirecciones fuera de es.besoccer.com se rechazan.

Las convocatorias de BeSoccer proceden de alineaciones verificables, incluidas suplencias sin minutos. «PS» no se utiliza para inferir convocatorias. Se consultan como máximo diez alineaciones por jugador y ejecución, conservando las anteriores del mismo resultado con su fecha, y se revisan las dos más recientes. Los campos federativos prevalecen; un complemento solo completa ausencias en un encuentro idéntico. El resumen complementario de BeSoccer queda separado para no sumar totales o temporadas. Las identidades de equipo de ambas fuentes se usan para detectar cruces entre colaboradores.

- Madrid: calendario, campos, escudos, resumen y actas individuales.
- Cataluña: calendario y actas de convocatorias, titulares, suplentes y goles. Falta un total de minutos cuando no se publican intervalos de sustitución verificables.
- Murcia: calendario y actas públicas; algunas rutas antiguas responden vacías. Se conserva la última participación comprobada con su fecha y se señala la cobertura.
- Valencia: consulta HTTP de los mismos endpoints públicos que usa FFCV, incluido su token público de página y cookies normales. Se fija competición, grupo y temporada. Los totales se calculan con las actas del equipo seguido para evitar mezclar apariciones en equipos A/B. No se publican respuestas completas, fotografías de jugadores ni datos de contacto.

Convocado incluye titulares y suplentes, aunque no jueguen. Los minutos calculados usan sustituciones, expulsiones y duración reglamentaria, sin añadido. Una amarilla no elimina los minutos. Los totales de temporada exigen cobertura completa. Cuando faltan actas o campos, las fichas y la comparativa muestran la suma confirmada con la etiqueta «Parcial» y su cobertura específica (por ejemplo, 320 minutos en 6/8 actas). Un campo sin evidencia continúa como «—», y un cero confirmado permanece como cero. La comparativa ordena por totales completos y deja los parciales al final. Un resumen oficial puede abarcar más competiciones que el calendario de un equipo: no se usa como sustituto de otro ámbito.

## Desarrollo

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/registry_remote.py
.venv/bin/python scripts/sync.py
npm start
```

Abrir `http://localhost:8765`. La agenda es HTML/JS sin compilación y no requiere claves. `docs/` contiene los archivos publicados. Las consultas automáticas usan HTTP y, para respuestas públicas vacías de las fuentes admitidas, navegación ordinaria con Chrome. No se usa el navegador para superar rechazos de acceso ni verificaciones.

```sh
npm test
.venv/bin/python -m unittest discover -s tests
```

## Publicación y operación

Las altas y los cambios tienen una publicación prioritaria: se prepara únicamente su primer calendario y se publica sin esperar a la revisión general de otras federaciones. Las bajas y asignaciones no consultan calendarios. Los reintentos de fichas antiguas ya publicadas mantienen su turno normal, para no impedir las revisiones generales. En la vista Jugadores, un alta o cambio guardado aparece como pendiente mientras se comprueba su calendario, con los datos solicitados y sin estadísticas ni partidos prestados del club anterior. Esto reduce el trabajo posterior a detectar el cambio; no elimina la espera del sondeo de Hundra OS, la cola de GitHub o las pausas de las fuentes.

GitHub Pages sirve `docs/`. `valencia-horarios.yml` solicita revisión de las cuatro vistas cada 15 minutos; el disparador Render existente también puede solicitarla. `cartera.yml` comprueba cambios cada cinco minutos y solo valida/publica si hay trabajo. `agenda.yml` recupera actas cada seis horas, por separado. Los cron se interpretan en UTC y pueden retrasarse o desactivarse tras inactividad prolongada del repositorio.

Cada ejecución reutiliza los calendarios guardados cuyo turno aún no ha llegado. El plan se conserva en `fixtures_refresh_plan` del feed, por temporada, fuente, equipo o grupo y revisión de identidad: seis horas si el próximo encuentro está a más de 48 horas, una hora entre 12 y 48 horas y treinta minutos en las últimas 12 horas. Sin encuentros futuros conocidos se revisa cada doce horas. Las nuevas altas, equipos e identidades no heredan el turno de otra ficha; cambiar únicamente de colaborador no dispara consultas deportivas.

Un fallo aumenta la espera entre intentos (30 minutos, una, dos, cuatro y hasta seis horas; como máximo una hora cerca del partido), respetando siempre una pausa mayor exigida por el editor. La fecha/hora guardada y su sello original se conservan. Un fallo temporal no invalida de inmediato una comprobación de menos de 24 horas; después se muestra como pendiente de reconfirmar. Una desaparición del calendario o un conflicto explícito sí requieren reconfirmación. Reutilizar un calendario no modifica su fecha de lectura. Sin avisos de cambio del editor, detectar una reprogramación requiere estas comprobaciones periódicas.

Los trabajos comparten exclusión de publicación para evitar escrituras simultáneas. Entre peticiones deportivas comprueban el registro de Antonio, como máximo cada 30 segundos: si hay una revisión nueva guardan el avance válido y ceden el turno para aplicarla. No se descartan fichas ni actas ya publicadas. Una baja se aplica al feed antes de consultar las fuentes, por lo que un fallo posterior no vuelve a publicar al jugador. Las nuevas altas nunca se activan solo por parecido de nombre. Los escudos pertenecen a sus clubes y los horarios pueden ser corregidos por las federaciones: comprueba el enlace oficial antes de desplazarte.

En Valencia, el primer calendario consulta las tres jornadas más cercanas. La ficha indica «Calendario en carga» en los recuentos todavía incompletos; no presenta esos encuentros como el total de temporada. La actualización deportiva posterior completa el calendario y las estadísticas. Las pausas y los límites de la fuente se respetan también en las altas prioritarias.

Las sincronizaciones deportivas reintentan hasta tres actas incompletas por jugador y ejecución, rotando por el intento más antiguo y dejando al menos seis horas entre intentos de la misma acta. También refrescan las dos actas completas más recientes cuando su lectura tiene al menos una hora. Los intentos fallidos conservan la evidencia compatible con el mismo resultado. En Valencia se completa primero el calendario y después se consulta la tanda de actas, respetando los límites de la FFCV.

En Murcia, una respuesta vacía o un fallo transitorio de plantilla/calendario permite continuar con las actas de un calendario previamente verificado del mismo jugador, equipo, competición, grupo y temporada. Las altas iniciales y los cambios de identidad no se validan con ese respaldo. Un acta conocida se lee directamente; antes de incorporar participación se contrastan temporada, jornada, fecha, ambos equipos y resultado. Una denegación de acceso o una identidad que ya no aparece en plantilla no activa esta recuperación. El calendario conservado mantiene su fecha y su aviso; cada acta registra su lectura independiente. Los jugadores sin actas tienen prioridad dentro de Murcia.

`python scripts/sync.py --federation murcia --watch-intake` permite una recuperación dirigida conservando las otras federaciones. El workflow de cartera también ofrece «Recuperar actas pendientes de Murcia». Las consultas comparten un presupuesto de 25 minutos y guardan el avance antes del límite del trabajo de Actions; las tandas siguientes continúan los huecos pendientes.
