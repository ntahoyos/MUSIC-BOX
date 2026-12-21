# Music Box 2.5.1 — Letras de canciones

Aplicación musical multiplataforma construida con Python y Kivy. Interfaz oscura con acentos morados, pantallas separadas y navegación inferior persistente.

## Apartados

### Inicio
- Encabezado Music Box en la parte superior y buscador de canciones, artistas y álbumes.
- Selector segmentado **Para ti / Tendencias**, con el mismo lenguaje visual que el selector Música / YouTube de Descubrir. El modo elegido se conserva localmente.
- Primera ejecución: configuración de Para ti mediante búsqueda de artistas, selección de cinco favoritos y barra de progreso.
- Una vez elegidos cinco artistas, se habilitan recomendaciones consultadas a partir de esos artistas.
- **Para ti:** seguir escuchando, Top global de álbumes, Mix diario ordenado por reproducciones acumuladas, estaciones, recomendaciones, artistas sugeridos, novedades y listas.
- **Tendencias:** ranking de canciones del feed público iTunes RSS, artistas elegidos/populares y novedades del catálogo.
- Los Mix diarios se reordenan usando el contador local de reproducciones por artista y las preferencias del usuario.

### Descubrir
- Búsqueda de canciones, artistas y álbumes con portadas y previews cuando el catálogo ofrece una.
- Selector **Música / YouTube**.
- Música: álbumes destacados del feed RSS, Top 50 y géneros seleccionables. Cada género abre artistas referentes, canciones del catálogo y subgéneros relacionados. Los artistas se muestran en avatares circulares (retrato de Deezer cuando está disponible, con respaldo de arte de iTunes).
- YouTube: búsqueda y apertura de resultados, tendencias y novedades de artistas en YouTube mediante navegador. No simula reproducción integrada ni datos de tendencias propios; YouTube controla esos resultados y la reproducción.

### Música
- Favoritos, escuchado recientemente y música local importada.
- Carpetas de álbumes y artistas agrupadas a partir de los elementos de la biblioteca.
- Crear listas, abrirlas, reproducir sus canciones y eliminar pistas.

### Tú / Perfil
- Editar nombre y correo, foto desde archivos o cámara (según permisos y hardware), quitar foto. Perfil centrado y carpeta local `data/profile_images` para seleccionar imágenes guardadas.
- Estadísticas locales de listas, favoritos y reproducciones.
- Cuenta local, preferencias de reproducción, limpieza de caché, idioma preferido, privacidad, términos y acerca de.
- La preferencia de idioma queda guardada; la traducción integral de todas las pantallas todavía no está implementada.

### Letras (nuevo en 2.5.x)
- En el reproductor, el botón **VER LETRA** abre la letra de la canción que suena.
- **Música cargada por el usuario:** la letra se **sincroniza** con la canción y la línea actual se resalta y sigue sola. Incluye ajuste de sincronía (±0.5 s) por canción.
- **Canciones del catálogo (previews de 30 s):** se muestra la letra completa, sin sincronizar, porque la preview es un fragmento del medio de la canción.
- La letra se busca en **LRCLIB** (gratuita, sin clave ni instalación extra) y se guarda en `data/lyrics/` para verla sin conexión.
- **La app identifica la canción sola, sin que escribas nada:** primero lee el **título y el artista guardados dentro del archivo** (etiquetas de MP3, M4A y OGG; sin instalar nada) y, si no sirven, usa el **nombre del archivo** (`Artista - Canción.mp3`, también `01 - Artista - Canción`, con `_`, quitando `(Official Video)`, `[HD]`, etc.). Ignora datos inútiles como `descarga 1`, `Track 03` o `Unknown Artist`. La biblioteca muestra esos datos.
- **Limitación honesta:** si un archivo no trae etiquetas *y* se llama `descarga 1`, la app no puede saber qué canción es (no reconoce el audio). En ese caso aparece un aviso y con **BUSCAR OTRA LETRA** se escribe el nombre una sola vez; la app lo recuerda.
- Si tienes un archivo **`.lrc`** con el mismo nombre que la canción, se usa ese primero (al importar se copia junto a la canción). También sirve un `.txt` con la letra.
- **BUSCAR OTRA LETRA** permite corregir a mano: escribe otro título o artista y elige el resultado; la elección se recuerda.
- Al importar música ahora se pueden seleccionar **varios archivos a la vez**.
- Aviso: las letras tienen derechos de autor y LRCLIB es un servicio comunitario sin licencia de las discográficas. Es adecuado para uso personal o académico; para publicar la app en tiendas se recomienda un proveedor con licencia.

### Apariencia (2.4.0)
- En **Tú / Perfil → Tema y colores** el usuario elige el color de toda la aplicación: fondo, tarjetas, acentos, navegación y mini reproductor.
- 9 temas listos: Morado (clásico), Azul, Rojo, Verde, Rosa, Naranja, Turquesa, Dorado y Medianoche (negro puro).
- **Elegir mi propio color:** franja de color táctil más un control de *intensidad del fondo* (de casi negro a color vivo), con vista previa antes de aplicar.
- Los colores de texto y botones se calculan automáticamente para mantener contraste legible (mínimo 4.5:1) con cualquier color elegido; por eso todos los temas son oscuros.
- La elección se guarda en `data/` y se conserva al reiniciar. Los datos de versiones anteriores se actualizan solos y vuelven al tema Morado.

### Reproductor
- Reproductor a pantalla completa con portada, título, artista, álbum y barra de progreso sincronizada con la duración real que informa el proveedor de audio.
- Controles independientes: Play, Pause, Stop (regresa a 0:00), Siguiente, Anterior (reinicia si ya pasaron más de 3 segundos; si no, vuelve a la pista anterior), avance y retroceso de 10 segundos, Aleatorio, Repetir lista, Repetir una canción y Silenciar.
- La cola muestra las siguientes pistas. Si la lista original no tiene canciones siguientes, Music Box busca más canciones del mismo artista que tengan preview disponible.
- Los cambios de pista actualizan la portada y los metadatos sin dejar la pantalla mostrando la canción anterior.
- Los favoritos muestran el corazón relleno en morado y una breve animación al agregarlos o quitarlos.
- Reproductor compacto persistente sobre la navegación inferior.

## Catálogo y reproducción

- Búsqueda: API pública iTunes Search.
- Top de canciones y álbumes: feeds RSS públicos de iTunes para Ecuador (`ec`).
- La disponibilidad del feed puede variar por región y conectividad.
- iTunes ofrece previews de duración limitada (normalmente alrededor de 30 segundos); no son pistas comerciales completas.
- Los archivos locales dependen de los formatos soportados por el proveedor de audio disponible en Kivy.
- Los elementos del ranking RSS no siempre incluyen URL de preview; en ese caso se ofrece búsqueda de la canción en el catálogo, no un botón de reproducción falsa.

## Requisitos

- Python 3.10 a 3.12 recomendado (Kivy 2.3.2 aún no está probado con Python 3.14).
- Kivy 2.3.2 y ffpyplayer (reproducción de audio en Windows); ambos se instalan con `requirements.txt`.
- Conexión a Internet para el catálogo, portadas y previews.

## Windows / Visual Studio Code

1. Extrae el ZIP.
2. Abre la carpeta `MusicBox` en Visual Studio Code.
3. Ejecuta `run_windows.bat` (usa Python 3.12 si está instalado y crea un entorno `.venv`).
4. Alternativamente, desde PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

## Android

El proyecto incluye `buildozer.spec` con permisos de Internet, archivos multimedia y cámara. Desde Linux/WSL con Buildozer instalado:

```bash
buildozer android debug
```

La cámara usa el capturador nativo de Android mediante Plyer (permiso CAMERA en tiempo de ejecución). En Windows/Linux de escritorio utiliza una vista previa OpenCV y permite capturar directamente desde la ventana de Music Box. En Windows, `requirements.txt` instala OpenCV automáticamente; en Android, Buildozer incluye Plyer. La cámara física debe estar conectada y no estar bloqueada por otra aplicación.

## Datos y actualización

La aplicación guarda biblioteca, perfil, preferencias, historial y caché en `data/`. Al actualizar desde versiones anteriores, la carga de datos agrega los campos nuevos sin borrar favoritos, listas ni perfil ya guardados. Conserva tu carpeta `data/` al actualizar.

## Mejoras de rendimiento 2.3.0

- Pool de cuatro trabajadores para tareas de red/IO, evitando crear hilos ilimitados.
- Caché persistente de respuestas de iTunes/Deezer con expiración y respaldo sin conexión.
- Descarga atómica de previews para evitar archivos parciales si se interrumpe la conexión.
- Navegación con actualización inteligente: evita reconstruir pantallas en cada cambio de pestaña.
- Mini reproductor persistente: actualiza iconos y estados sin destruir y recrear portada/textos.
- Cola actualizada solo cuando cambia la pista; el progreso no pisa el deslizador mientras el usuario busca una posición.
- Transiciones más suaves y discretas.

## Pruebas

```bash
python -m py_compile main.py
python tests/smoke_test.py
python tests/lyrics_test.py
python tests/tags_test.py
```

Estas pruebas validan sintaxis, estructura, integraciones principales y, desde 2.4.0, que las paletas de color (temas y personalizados) mantengan contraste legible. La ejecución visual, audio y cámara requieren una máquina con Kivy instalado y deben probarse en el dispositivo de destino.
