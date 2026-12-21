# Cambios

## 2.5.2 — Correcciones de perfil y botones
- La foto de perfil ahora es un círculo perfecto (recorte centrado sin deformar, con aro de color); sin foto muestra la inicial en un círculo.
- Corregido el botón de reproducir/pausa del reproductor: el icono se pintaba morado sobre un círculo morado y desaparecía. Ahora tiene alto contraste y brillo al presionar.
- Iconos de play, anterior y siguiente rellenos; botón circular también en el mini reproductor.
- Restaurados en el reproductor el botón de favorito (corazón) y VER LETRA.
- Botones de icono con fondo redondeado y efecto al presionar.

## 2.5.1 — Letras sin depender del nombre del archivo
- Nuevo lector de **etiquetas internas** (`musicbox/tags.py`, sin dependencias): título, artista y álbum de MP3 (ID3v1/v2.2/2.3/2.4), M4A y OGG, validado con archivos reales creados con ffmpeg.
- La letra de la música local se busca primero por esas etiquetas y, si no dan resultado, por el nombre del archivo.
- Entiende etiquetas de convertidores de YouTube ("Artista - Canción (Official MV)", artista = nombre del canal) y repara acentos mal guardados.
- Ignora datos sin información ("descarga 1", "cancion 1", "Track 03", "Unknown Artist") para no hacer búsquedas inútiles ni mostrar letras equivocadas.
- La biblioteca muestra el título y artista reales de las etiquetas.
- Mensaje específico cuando el archivo no trae ningún dato, indicando cómo elegir la letra a mano.


## 2.5.0 — Letras de canciones
- Nueva pantalla **Letra** (botón VER LETRA en el reproductor): sincronizada y con auto-desplazamiento para música local; texto completo para canciones del catálogo.
- Fuente LRCLIB (sin clave ni dependencias nuevas), con caché en `data/lyrics/` para usar sin conexión y sin repetir búsquedas vacías (se reintentan tras 6 h).
- Búsqueda robusta: limpia nombres de archivo y títulos ((Official Video), [HD], Remastered, feat.), tolera mayúsculas, usa duración y álbum y evita confundir títulos parecidos ("Love" / "Love Story").
- Prioridad a archivos `.lrc`/`.txt` junto a la canción; el importador los copia automáticamente y permite seleccionar varios archivos.
- La biblioteca deduce artista y título del nombre del archivo (`Artista - Canción.mp3`).
- Búsqueda manual de letra (BUSCAR OTRA LETRA) y ajuste de sincronía por canción (±0.5 s).
- Mensajes claros para "sin conexión", "sin letra" e "instrumental"; un fallo de red nunca se guarda como "sin letra".
- Nuevo módulo `musicbox/lyrics.py` (sin Kivy) con pruebas en `tests/lyrics_test.py`.

## 2.4.0 — Apariencia personalizable
- Nueva sección **Apariencia** en Perfil: el usuario cambia el color de fondo y de acentos de toda la aplicación.
- 9 temas predefinidos (Morado clásico, Azul, Rojo, Verde, Rosa, Naranja, Turquesa, Dorado, Medianoche) y color propio con franja de tono e intensidad del fondo, con vista previa.
- Paletas derivadas de un tono con garantía de contraste (texto legible con cualquier color elegido).
- El tema se guarda en `data/` (`theme`) y se aplica al iniciar; datos anteriores migran solos al tema Morado.
- Nuevo módulo `musicbox/theme.py` (sin dependencias de Kivy) con pruebas de contraste.
- Corregidos colores "congelados" en `Surface` y `Action`, y tonos morados fijos en mini reproductor, corazones de favoritos, botones secundarios y deslizador de progreso.
- `ffpyplayer` incluido en `requirements.txt`; `run_windows.bat/.ps1` prefieren Python 3.12 y siempre usan entorno virtual.
- Corregida la versión mostrada en "Acerca de".

## 2.3.0 — Fluidez y rendimiento
- Caché persistente con expiración para consultas de catálogo y perfiles de artistas.
- Pool de tareas concurrentes limitado a cuatro trabajadores.
- Descarga segura de previews mediante archivos temporales y reemplazo atómico.
- Navegación inteligente que evita reconstrucciones repetidas de las pantallas.
- Mini reproductor actualizado sin reconstruir sus widgets en cada cambio de estado.
- Cola de reproducción refrescada solo al cambiar de pista.
- Barra de progreso protegida mientras el usuario arrastra el control.
- Transiciones de navegación y cambio de pista más suaves.

# Cambios de Music Box 2.2.0

- Corregida la barra de selección de artistas: inicia vacía y avanza proporcionalmente de 0/5 a 5/5.
- Avatares circulares para artistas; consulta retratos públicos de Deezer y usa imágenes de iTunes como respaldo.
- El explorador de géneros ahora abre referentes, canciones del catálogo y subgéneros relacionados.
- Rehecho el control de reproducción: Play/Pause, Stop, siguiente, anterior, seek +/-10 s, aleatorio, repetir todo/una, silenciar.
- Siguiente y anterior ya no comparten la acción de pausa. Anterior reinicia la pista si han pasado más de 3 segundos; de lo contrario vuelve a la anterior.
- Cola de reproducción con canciones similares del mismo artista cuando no hay pistas siguientes en la lista original.
- Los cambios de pista refrescan portada y metadatos del reproductor completo.
- Favoritos con corazón relleno morado y animación breve.
- Actualización de pruebas estáticas y documentación.

# Cambios de Music Box 2.1.0

- Inicio con selector segmentado premium Para ti/Tendencias, visualmente coherente con Música/YouTube de Descubrir; se elimina el Switch visual.
- Onboarding de cinco artistas con búsqueda de catálogo, progreso persistente y tarjetas visuales con portada representativa y nombre de cada artista.
- Recomendaciones de canciones consultadas a partir de los artistas elegidos.
- Mix diarios priorizados mediante reproducciones acumuladas por artista.
- Carrusel Top global de álbumes y ranking Top 50 de canciones.
- Descubrir separado en Música y YouTube, con iconos vectoriales para ambos modos.
- Géneros, destacados, artistas seguidos y resultados de búsqueda.
- Biblioteca con carpetas agrupadas de álbumes/artistas, favoritos, historial, archivos locales y playlists.
- Perfil centrado con edición de datos, imagen desde archivos/cámara, acceso directo a la carpeta local profile_images, actividad, idioma, privacidad, términos y acerca de.
- Migración compatible con preferencias nuevas sin descartar las claves antiguas de la biblioteca.
- Reproductor persistente, cola y controles conservados.

- Pulido visual del selector segmentado y del onboarding de artistas; las fotografías se consultan en segundo plano desde el catálogo público.

## 2.3.1 — Corrección de cámara
- Android: captura con la cámara nativa mediante Plyer y solicitud de permiso CAMERA en tiempo de ejecución.
- Windows/Linux: vista previa integrada mediante OpenCV, búsqueda de dispositivos de cámara y liberación segura al cerrar la ventana.
- La fotografía capturada se guarda en `data/profile_images/profile_camera.jpg` y se aplica al perfil.
