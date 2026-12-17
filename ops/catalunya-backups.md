# Calendarios de Cataluña

La lectura oficial FCF sigue teniendo prioridad. Si no responde, se prueba Calendaris con su fecha de sincronización de origen, después Wana y, para los ámbitos revisados, LaPreferente. Una denegación de acceso no se sortea. Cada partido identifica el editor del horario y su fecha de lectura. Las actas se procesan por separado.

`data/lapreferente-fcf.json` relaciona equipo y grupo FCF con equipo, categoría y competición del editor secundario durante una temporada concreta. El lector comprueba los identificadores, la temporada seleccionada, la categoría, el nombre del grupo, las jornadas y los enlaces de partido. La ficha de cada encuentro próximo completa el día, hora y campo cuando están publicados. Las abreviaturas de los nombres no crean otra copia del partido: se conserva su ID existente cuando equipo seguido, grupo y jornada identifican un único encuentro.

LaPreferente es una fuente secundaria, cuya información se identifica como respaldo. No verifica la licencia de un jugador ni aporta estadísticas personales a esta integración. Las fichas de Hugo Martín y Alex Estivill se pueden seguir con calendario de equipo y registro individual pendiente; una corrección de club en Hundra OS invalida el ámbito anterior. Para reutilizar un ámbito conocido sin enlace hace falta suficiente información de club, categoría, nivel y filial; las coincidencias ambiguas no se publican.

Para el Polidet se ha contrastado la suscripción pública que Wana ofrece en la ficha del equipo. `data/wana-subscriptions.json` conserva el ámbito revisado de equipo, grupo y temporada. Solo se usa ante errores de transporte del HTML, nunca para rodear un rechazo de acceso. Se validan el título, la competición, los eventos, las fechas, las zonas horarias, los identificadores y los enlaces. Las fechas sin hora siguen sin hora y los partidos anulados se conservan como anulados.

`DTSTAMP` de una suscripción puede ser la fecha de generación del archivo. No se presenta como sincronización con la federación: la agenda indica la lectura de la suscripción. Un campo anterior que se conserve sin una nueva confirmación se identifica como «Último campo publicado · pendiente de reconfirmar».

Las correspondencias caducan al cambiar la temporada. Si cambian las referencias del editor o no hay datos suficientes, se conserva el último dato válido y se señala que debe reconfirmarse. Nunca se transforma ese fallo en una baja contractual ni en una participación del jugador.

El 17/12/2026 se comprobó que LaPreferente respondía en una lectura local pero rechazaba al lector de GitHub con HTTP 403. No se modificaron IP, credenciales ni huellas para eludirlo. La validación local, por sí sola, no acredita el acceso desde producción.

Se revisaron en la interfaz pública de Wana los botones «Añadir al calendario del móvil» de los doce equipos restantes, su filial, categoría, grupo y temporada. Sus suscripciones se relacionan con las identidades existentes en `canonical_teams` de `data/wana-subscriptions.json`. La lectura oficial FCF sigue primero para las fichas oficiales; después se consulta la suscripción revisada antes de recurrir al HTML de otros editores. Los dos equipos con calendario provisional usan directamente su suscripción revisada.

La suscripción confirma equipo, categoría, fechas y temporada. La correspondencia de grupo se revisó en la ficha pública del equipo y su fecha se conserva como `schedule_scope_reviewed_at`; el ICS no contiene una comprobación de grupo en tiempo real. No se afirma lo contrario. La correspondencia se invalida si cambian temporada, equipo o grupo de RFHF. Un rechazo de una suscripción detiene las demás peticiones a ese editor en la ejecución, incluido su HTML; los otros editores son independientes.
