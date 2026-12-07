# Conexión con Hundra OS: preparación

La conexión está preparada en código y desactivada hasta su publicación y configuración. La cartera publicada sigue utilizando el panel de Antonio.

El ámbito acordado comprende todos los jugadores activos de Madrid, Cataluña, Murcia y Comunitat Valenciana. Los territorios Valencia y Alicante de Hundra OS desembocan en una única vista valenciana. El territorio de seguimiento no sustituye la federación que publica los partidos de un equipo.

Hundra OS aportará nombre, colaborador, club, equipo y liga. RFHF continuará comprobando las identidades y consultando los calendarios, actas y estadísticas. Un cambio de colaborador conserva la verificación deportiva; un cambio de club retira las fuentes del equipo anterior y deja pendiente la comprobación del nuevo. Una baja explícita oculta al jugador sin borrar su registro. Un fallo de conexión o una lista incompleta no provoca bajas.

En la primera conexión, Antonio debe vincular los registros existentes para conservar sus identificadores y evitar duplicados. Se muestran propuestas por nombre completo único y territorio; las coincidencias parciales no se enlazan automáticamente. La vinculación conserva inicialmente los equipos y categorías ya corregidos en RFHF para no sobrescribirlos con información antigua. Los cambios posteriores registrados en Hundra OS se aplicarán al jugador vinculado.

Las altas con un equipo todavía sin ficha oficial vinculada aparecerán en cartera con el estado «Falta ficha del equipo». Antonio podrá asociar su enlace y categoría en «Corregir nombre o equipo»; el calendario solo se publicará tras la verificación habitual. La conexión no garantiza localizar automáticamente un enlace a partir del nombre de cualquier club.

El panel exclusivo de Antonio añade el estado y la última lectura de la conexión, un botón para solicitar una sincronización y la revisión inicial de vínculos. La llamada de servicio solo solicita una lectura del origen autorizado: no admite listas de jugadores ni aprueba vínculos. Los identificadores privados de OS quedan en una columna privada del servidor, fuera del registro público y del repositorio.

El disparador existente de Render solicitará la sincronización de cartera cada 15 minutos, antes de pedir la revisión deportiva a GitHub. Aunque haya una actualización de partidos en marcha, la revisión de cartera se realiza primero. GitHub recoge la revisión resultante por su proceso habitual, sin necesitar la credencial de OS. El botón del panel permite solicitar una lectura adicional. La ejecución sigue sujeta a la disponibilidad de ambos servicios y las colas de publicación.

Para activar se necesita publicar el exportador de solo lectura de Hundra OS, publicar el panel actualizado de RFHF con su migración aditiva y configurar la credencial específica por canales seguros. Sus nombres son `HUNDRA_RFHF_SYNC_ENABLED`, `HUNDRA_RFHF_SYNC_KEY` y, en RFHF, `HUNDRA_RFHF_EXPORT_URL`. El disparador existente de Render recibe `HUNDRA_RFHF_SYNC_KEY`; no es necesario guardarla en GitHub. No se utiliza ninguna credencial de base de datos ni se copian contactos, contratos, importes, salud o documentos. No se crea un servicio de pago adicional.
