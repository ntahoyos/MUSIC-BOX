"""Pruebas estáticas del proyecto; la prueba de audio requiere Kivy y un dispositivo."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'main.py').read_text(encoding='utf-8')
tree = ast.parse(source)
classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
required_classes = ['MusicPlayer', 'HomeScreen', 'DiscoverScreen', 'LibraryScreen',
                    'ProfileScreen', 'PlayerScreen', 'PremiumIcon', 'CircularAsyncImage']
for name in required_classes:
    assert name in classes, f'Falta clase: {name}'

required_features = [
    'def api_search', 'def api_top_albums', 'def api_top_songs', 'def api_search_artists',
    'def toggle_favorite', 'def create_playlist', 'def camera_photo', 'def choose_photo',
    'def open_player', 'def render_artist_setup', 'def render_trends',
    'def render_youtube_discovery', 'def open_album_folder', 'def open_artist_folder',
    'def terms_dialog', 'def language_dialog', 'def _load_artist_recommendations',
    'def _home_mode_option', 'def _artist_photo_card', 'def api_artist_artwork',
    'def open_genre', 'def _genre_track_row', 'def toggle_shuffle', 'def advance_track',
    'def previous_track', 'def seek_relative', 'def cycle_repeat', 'def toggle_mute',
    'def restart_current', 'def refresh_queue', 'def update_control_states', 'def _capture_android_photo', 'def _open_desktop_camera',
]
for feature in required_features:
    assert feature in source, f'Falta funcionalidad: {feature}'

for phrase in ['Top global', 'Mix diario', 'Para ti', 'Tendencias', 'Top 50',
               'Novedades musicales', 'TÉRMINOS DE SERVICIO', 'SoundLoader.load',
               'Tus artistas seleccionados', 'ABRIR CARPETA DE IMÁGENES', 'profile_images',
               'itunes.apple.com/search', 'rss/topalbums', 'rss/topsongs',
               "'Hip-Hop/Rap'", "'repeat_one'", "'shuffle'", "'stop'", "'mute'"]:
    assert phrase in source, f'Falta contenido o integración: {phrase}'

# La barra debe empezar exactamente en cero y avanzar proporcionalmente a 5 selecciones.
assert 'fill=Widget(size_hint=(None,1),width=0)' in source
assert 'bar.width*min(len(selected),5)/5' in source
assert 'max(.01,len(selected)/5)' not in source

# El reproductor separa los callbacks de play/pause, stop, next y previous.
player_class = classes['MusicPlayer']
player_methods = {n.name for n in player_class.body if isinstance(n, ast.FunctionDef)}
for method in ['play','pause','resume','stop','seek','seek_relative','toggle_mute','cycle_repeat','toggle_shuffle','restart_current']:
    assert method in player_methods, f'Falta método del motor: {method}'

app_class = classes['MusicBoxApp']
app_methods = {n.name for n in app_class.body if isinstance(n, ast.FunctionDef)}
for method in ['play_from_list','next_track','previous_track','advance_track','toggle_shuffle','load_related_tracks']:
    assert method in app_methods, f'Falta método de cola: {method}'

app_build = next(n for n in app_class.body if isinstance(n, ast.FunctionDef) and n.name == 'build')
for screen in ['HomeScreen','DiscoverScreen','LibraryScreen','ProfileScreen','PlayerScreen']:
    assert screen in ast.unparse(app_build)

print('OK: sintaxis, pantallas, selección progresiva, géneros, iconos y controles independientes verificados estáticamente.')

# Guardas de rendimiento de la versión 2.3.0.
assert 'ThreadPoolExecutor(max_workers=4' in source
assert 'def cached_json' in source and 'stale is not None' in source
assert "time.monotonic() - last > 12.0" in source
assert "getattr(screen, '_data_revision', -1) != DATA_REVISION" in source
assert "if same_track and track is not None" in source
assert "self._top_render_index + 8" in source
assert 'if not getattr(self, \'_seeking\', False)' in source
assert "temp_path.replace(path)" in source
print('OK: optimizaciones de caché, concurrencia, navegación, mini reproductor y renderizado incremental verificadas estáticamente.')

# Cámara: rutas específicas para Android y escritorio, con guardado persistente.
assert 'from plyer import camera as plyer_camera' in source
assert 'cv2.VideoCapture' in source and 'cv2.imwrite' in source
assert "PROFILE_IMAGES / f'profile_camera_" in source
assert 'release_camera' in source
print('OK: integraciones de cámara Android/escritorio y persistencia de fotografía verificadas estáticamente.')


# --- Versión 2.4.0: apariencia personalizable ---
import sys
sys.path.insert(0, str(ROOT))
from musicbox.theme import (THEME_NAMES, CUSTOM_NAME, WHITE, CLASSIC, build_palette,
                            resolve_theme, contrast, theme_label)

for needle in ['def apply_theme', 'def set_theme', 'def theme_dialog', 'def custom_theme_dialog',
               'class HueBar', "'theme': dict(DEFAULT_THEME)", 'Tema y colores', 'from musicbox.theme import']:
    assert needle in source, f'Falta tema: {needle}'

# Ningún color de interfaz debe quedar congelado en valores por defecto de la firma.
assert 'def __init__(self, color=PANEL' not in source and 'fill=PURPLE_DARK, color=WHITE' not in source
assert '(.76,.32,1,1)' not in source and 'fill=(.22,.12,.34,1)' not in source

# Los 9 temas, el personalizado y los datos corruptos producen paletas válidas.
assert resolve_theme(None) == CLASSIC and resolve_theme({'name': 'Morado'}) == CLASSIC
assert resolve_theme({'name': CUSTOM_NAME, 'hue': 'basura'}) == CLASSIC
assert theme_label({'name': 'No existe'}) == 'Morado'
assert resolve_theme({'name': 'Azul'})['bg'] != CLASSIC['bg']

# Legibilidad: para cualquier tono e intensidad, el texto debe superar 4.5:1 (WCAG AA).
palettes = [resolve_theme({'name': n}) for n in THEME_NAMES]
palettes += [build_palette(h / 60, t / 10) for h in range(60) for t in range(11)]
for p in palettes:
    assert contrast(WHITE, p['panel']) >= 4.5 and contrast(WHITE, p['panel2']) >= 4.5
    assert contrast(WHITE, p['accent_dark']) >= 4.5 and contrast(WHITE, p['mini']) >= 4.5
    assert contrast(p['accent'], p['panel2']) >= 4.5 and contrast(p['accent'], p['soft']) >= 4.5
    assert contrast(p['muted'], p['panel2']) >= 4.5
print(f'OK: tema personalizable; {len(palettes)} paletas con contraste legible (>= 4.5:1).')


# --- Versión 2.5.0: letras de canciones ---
for needle in ['class LyricsScreen', 'class LyricLine', 'def open_lyrics', 'def search_dialog', 'def adjust_offset',
               "LyricsScreen(name='letra'", "Action('VER LETRA'", 'def lrclib_fetch', 'LYRICS_CACHE = LyricsCache',
               "'lyrics_offsets': {}", "'full_duration'", 'multiselect=True', 'from musicbox.lyrics import', 'local_candidates(path)', 'track_queries(track)']:
    assert needle in source, f'Falta letras: {needle}'
assert 'def refresh_player' in source and "self.sm.current == 'letra'" in source
print('OK: integración de letras verificada estáticamente (pruebas del motor: tests/lyrics_test.py).')

assert 'import mutagen' not in source and 'mutagen' not in (ROOT / 'musicbox' / 'tags.py').read_text(encoding='utf-8').split('"""')[2]
print('OK: etiquetas internas (tags.py) integradas sin dependencias externas (pruebas: tests/tags_test.py).')
