"""Music Box - reproductor musical multiplataforma construido con Kivy."""
from kivy.config import Config
Config.set('graphics', 'width', '420')
Config.set('graphics', 'height', '900')
Config.set('graphics', 'resizable', '1')

from kivy.app import App
from kivy.clock import Clock
from kivy.core.audio import SoundLoader
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.scrollview import ScrollView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.screenmanager import ScreenManager, Screen, FadeTransition
from kivy.graphics import Color, RoundedRectangle, Rectangle, StencilPush, StencilUse, StencilUnUse, StencilPop, Ellipse, Triangle
from kivy.utils import platform
from kivy.storage.jsonstore import JsonStore
from kivy.animation import Animation
from kivy.uix.slider import Slider
from kivy.uix.image import AsyncImage, Image
from kivy.uix.widget import Widget
from kivy.uix.camera import Camera
from kivy.graphics import Line, Ellipse
from kivy.uix.popup import Popup
from kivy.uix.anchorlayout import AnchorLayout
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import URLError, HTTPError
import hashlib, hmac, json, os, threading, time, uuid, shutil, webbrowser, random
from concurrent.futures import ThreadPoolExecutor
from musicbox.theme import (CLASSIC, CUSTOM_NAME, DEFAULT_LEVEL, DEFAULT_THEME, PRESET_HUES, THEME_NAMES,
                            build_palette, hsv, resolve_theme, theme_label)
from musicbox.lyrics import (
    LyricsCache, current_index, is_preview, local_candidates, lookup, plain_lines,
    search_candidates, track_key, track_queries, track_query
)

import bisect
from kivy.utils import platform
import bisect
from kivy.utils import platform
    
BASE = Path(__file__).resolve().parent
DATA = Path(os.environ.get('MUSICBOX_DATA', str(BASE / 'data')))
CACHE = DATA / 'cache'
LOCAL_MUSIC = DATA / 'music'
PROFILE_IMAGES = DATA / 'profile_images'
for folder in (DATA, CACHE, LOCAL_MUSIC, PROFILE_IMAGES): folder.mkdir(parents=True, exist_ok=True)
# Pool limitado: evita crear decenas de hilos cuando se abren varias secciones.
WORKERS = ThreadPoolExecutor(max_workers=4, thread_name_prefix='musicbox')
_API_CACHE = {}
_API_CACHE_LOCK = threading.RLock()
DATA_REVISION = 0
STORE = JsonStore(str(DATA / 'musicbox.json'))
BG = (0.035, 0.027, 0.055, 1)
PANEL = (0.085, 0.065, 0.12, 1)
PANEL2 = (0.12, 0.085, 0.17, 1)
PURPLE = (0.68, 0.39, 1, 1)
PURPLE_DARK = (0.38, 0.18, 0.64, 1)
WHITE = (0.96, 0.94, 1, 1)
MUTED = (0.65, 0.61, 0.7, 1)
SOFT = CLASSIC['soft']
MINI = CLASSIC['mini']


def apply_theme(theme):
    """Actualiza la paleta global. Las pantallas se reconstruyen con refresh()."""
    global BG, PANEL, PANEL2, PURPLE, PURPLE_DARK, MUTED, SOFT, MINI
    palette = resolve_theme(theme)
    BG, PANEL, PANEL2 = palette['bg'], palette['panel'], palette['panel2']
    PURPLE, PURPLE_DARK, MUTED = palette['accent'], palette['accent_dark'], palette['muted']
    SOFT, MINI = palette['soft'], palette['mini']
    return palette




def submit_worker(function):
    """Ejecuta tareas de red/IO en un pool acotado para mantener libre el hilo gráfico."""
    return WORKERS.submit(function)


def cached_json(url, ttl=600, timeout=12):
    """Caché persistente con expiración y fallback a datos anteriores sin conexión."""
    key = hashlib.sha256(url.encode('utf-8')).hexdigest()
    now = time.time()
    with _API_CACHE_LOCK:
        cached = _API_CACHE.get(key)
        if cached and now - cached[0] < ttl:
            return cached[1]
    cache_file = CACHE / ('api_' + key + '.json')
    stale = None
    try:
        if cache_file.is_file():
            raw = json.loads(cache_file.read_text(encoding='utf-8'))
            stale = raw.get('payload')
            if now - float(raw.get('saved_at', 0)) < ttl:
                with _API_CACHE_LOCK: _API_CACHE[key] = (now, stale)
                return stale
    except Exception:
        stale = None
    try:
        req = Request(url, headers={'User-Agent': 'MusicBox/2.3'})
        with urlopen(req, timeout=timeout) as response:
            payload = json.loads(response.read().decode('utf-8'))
        try:
            temp = cache_file.with_suffix('.tmp')
            temp.write_text(json.dumps({'saved_at': now, 'payload': payload}, ensure_ascii=False), encoding='utf-8')
            temp.replace(cache_file)
        except Exception:
            pass
        with _API_CACHE_LOCK: _API_CACHE[key] = (now, payload)
        return payload
    except Exception:
        if stale is not None:
            with _API_CACHE_LOCK: _API_CACHE[key] = (now, stale)
            return stale
        raise


LYRICS_CACHE = LyricsCache(DATA / 'lyrics')


def lrclib_fetch(url, timeout=12):
    """Consulta LRCLIB. Devuelve None si no existe (404); lanza error si no hay conexión."""
    req = Request(url, headers={'User-Agent': 'MusicBox/2.5.1 (reproductor Kivy)'})
    try:
        with urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode('utf-8'))
    except HTTPError as exc:
        if exc.code == 404: return None
        raise


def defaults():
    return {'favorites': [], 'recent': [], 'playlists': {'Mis canciones': []}, 'user': None, 'guest_profile': {}, 'selected_artists': [], 'home_mode': 'Para ti', 'language': 'Español', 'play_counts': {}, 'artist_play_counts': {}, 'theme': dict(DEFAULT_THEME), 'lyrics_offsets': {}}


def load_data():
    if STORE.exists('app'):
        data = defaults(); data.update(STORE.get('app')); return data
    data = defaults(); STORE.put('app', **data); return data


def save_data(data):
    global DATA_REVISION
    STORE.put('app', **data)
    DATA_REVISION += 1


def api_search(term, limit=24):
    params = urlencode({'term': term, 'entity': 'song', 'limit': limit, 'media': 'music'})
    payload = cached_json('https://itunes.apple.com/search?' + params, ttl=300)
    tracks = []
    for item in payload.get('results', []):
        preview = item.get('previewUrl')
        if not preview: continue
        tracks.append({'id': str(item.get('trackId', uuid.uuid4())), 'title': item.get('trackName','Sin título'),
            'artist': item.get('artistName','Artista desconocido'), 'album': item.get('collectionName',''),
            'artwork': item.get('artworkUrl100','').replace('100x100bb','600x600bb'),
            'preview': preview, 'duration': min(int(item.get('trackTimeMillis',0) / 1000) or 30, 30), 'full_duration': int(item.get('trackTimeMillis',0) / 1000), 'source':'iTunes'})
    return tracks


def api_top_albums(limit=20, country='ec'):
    """Obtiene álbumes destacados del feed público de iTunes RSS."""
    url = f'https://itunes.apple.com/{country}/rss/topalbums/limit={limit}/json'
    payload = cached_json(url, ttl=900)
    albums = []
    for entry in payload.get('feed', {}).get('entry', []):
        title = entry.get('im:name', {}).get('label', 'Álbum')
        artist = entry.get('im:artist', {}).get('label', 'Artista')
        images = entry.get('im:image', [])
        artwork = images[-1].get('label', '') if images else ''
        albums.append({'title': title, 'artist': artist, 'artwork': artwork.replace('170x170bb', '600x600bb'),
                       'id': entry.get('id', {}).get('attributes', {}).get('im:id', title), 'source': 'iTunes'})
    return albums


def api_top_songs(limit=50, country='ec'):
    """Top canciones del feed público de iTunes RSS."""
    url = f'https://itunes.apple.com/{country}/rss/topsongs/limit={limit}/json'
    payload = cached_json(url, ttl=600)
    tracks = []
    for entry in payload.get('feed', {}).get('entry', []):
        images = entry.get('im:image', [])
        artwork = images[-1].get('label', '') if images else ''
        track_id = entry.get('id', {}).get('attributes', {}).get('im:id', str(uuid.uuid4()))
        tracks.append({'id': str(track_id),
            'title': entry.get('im:name', {}).get('label', 'Canción'),
            'artist': entry.get('im:artist', {}).get('label', 'Artista'),
            'album': entry.get('im:collectionName', {}).get('label', ''),
            'artwork': artwork.replace('170x170bb', '600x600bb'), 'preview': '',
            'duration': 30, 'source': 'iTunes RSS'})
    # Completa el ranking con previews cuando iTunes ofrece una para el trackId.
    ids = [t['id'] for t in tracks if str(t['id']).isdigit()]
    if ids:
        try:
            lookup_url = 'https://itunes.apple.com/lookup?' + urlencode({'id': ','.join(ids), 'entity': 'song'})
            lookup = cached_json(lookup_url, ttl=1800)
            by_id = {str(x.get('trackId')): x for x in lookup.get('results', []) if x.get('trackId')}
            for track in tracks:
                match = by_id.get(track['id'], {})
                track['preview'] = match.get('previewUrl', '')
                track['artwork'] = (match.get('artworkUrl100', '') or track['artwork']).replace('100x100bb', '600x600bb')
                track['duration'] = min(int(match.get('trackTimeMillis', 30000) / 1000) or 30, 30)
                track['full_duration'] = int(match.get('trackTimeMillis', 0) / 1000)
        except Exception:
            pass
    return tracks


def api_artist_artwork(name):
    """Obtiene retrato del artista desde Deezer; usa arte de iTunes como respaldo."""
    try:
        payload = cached_json('https://api.deezer.com/search/artist?' + urlencode({'q':name}), ttl=86400, timeout=8)
        artists=payload.get('data',[])
        if artists:
            return artists[0].get('picture_xl') or artists[0].get('picture_big') or artists[0].get('picture_medium') or ''
    except Exception: pass
    params=urlencode({'term':name,'entity':'album','limit':1,'media':'music'})
    payload = cached_json('https://itunes.apple.com/search?' + params, ttl=86400, timeout=10)
    results=payload.get('results',[])
    return (results[0].get('artworkUrl100','').replace('100x100bb','300x300bb') if results else '')


def api_search_artists(term, limit=18):
    params = urlencode({'term': term, 'entity': 'musicArtist', 'limit': limit})
    payload = cached_json('https://itunes.apple.com/search?' + params, ttl=1800)
    return [{'id': str(x.get('artistId')), 'name': x.get('artistName', ''),
             'genre': x.get('primaryGenreName', 'Música')} for x in payload.get('results', []) if x.get('artistName')]


class MusicPlayer:
    """Motor de reproducción con controles independientes y cola administrable."""
    def __init__(self, on_change):
        self.track = None; self.sound = None; self.playing = False; self.position = 0.0
        self.on_change = on_change; self.loading = False; self._generation = 0
        self.repeat_mode = 'off'  # off | all | one
        self.shuffle_enabled = False
        self.muted = False
        self.volume = 1.0
        Clock.schedule_interval(self._tick, .25)

    def play(self, track):
        if not track: return
        if self.track and self.track.get('id') == track.get('id') and self.sound:
            if self.playing: self.pause()
            else: self.resume()
            return
        self._generation += 1; generation = self._generation
        if self.sound:
            try: self.sound.stop()
            except Exception: pass
        self.sound = None; self.track = track; self.loading = True
        self.playing = False; self.position = 0.0; self.on_change()
        def worker():
            try:
                if track.get('path') and Path(track['path']).is_file():
                    path = Path(track['path'])
                else:
                    if not track.get('preview'):
                        raise ValueError('Esta canción no tiene una preview reproducible.')
                    ext = Path(track.get('preview','')).suffix.split('?')[0] or '.m4a'
                    path = CACHE / (str(track['id']) + ext)
                    if not path.exists():
                        req = Request(track['preview'], headers={'User-Agent':'Mozilla/5.0'})
                        temp_path = path.with_suffix(path.suffix + '.part')
                        with urlopen(req, timeout=20) as r: temp_path.write_bytes(r.read())
                        temp_path.replace(path)
                def ready(_dt):
                    if generation != self._generation: return
                    self.sound = SoundLoader.load(str(path)); self.loading = False
                    if self.sound:
                        self.sound.volume = 0.0 if self.muted else self.volume
                        try:
                            length=float(getattr(self.sound,'length',0) or 0)
                            if length > 0 and not track.get('duration'): track['duration']=length
                        except Exception: pass
                        self.sound.play(); self.playing = True
                    else:
                        self.playing = False
                        App.get_running_app().notify('El formato de audio no es compatible con este dispositivo.')
                    self.on_change()
                Clock.schedule_once(ready, 0)
            except Exception:
                def failed(_dt):
                    if generation != self._generation: return
                    self.loading = False; self.playing = False; self.on_change()
                    App.get_running_app().notify('No se pudo cargar el audio. Comprueba la conexión o que la canción tenga preview.')
                Clock.schedule_once(failed, 0)
        submit_worker(worker)

    def pause(self):
        if not self.sound or not self.playing: return
        try: self.position = max(0.0, float(self.sound.get_pos()))
        except Exception: pass
        try: self.sound.stop()
        except Exception: pass
        self.playing = False; self.on_change()

    def resume(self):
        if self.sound:
            try:
                self.sound.play()
                if self.position > 0: Clock.schedule_once(lambda _dt:self.seek(self.position), .12)
                self.playing = True
            except Exception: self.playing = False
            self.on_change()
        elif self.track: self.play(self.track)

    def stop(self):
        self._generation += 1
        if self.sound:
            try:
                self.sound.stop()
                if hasattr(self.sound, 'seek'): self.sound.seek(0)
            except Exception: pass
        self.playing = False; self.loading = False; self.position = 0.0; self.on_change()

    def restart_current(self):
        if not self.track: return
        if self.sound:
            try:
                self.sound.stop(); self.sound.play()
                if hasattr(self.sound, 'seek'): Clock.schedule_once(lambda _dt:self.sound.seek(0) if self.sound else None,.08)
                self.position=0.0; self.playing=True; self.on_change(); return
            except Exception: pass
        self.play(self.track)

    def seek(self, value):
        if self.sound and hasattr(self.sound, 'seek'):
            try:
                target=max(0.0, min(float(value), float(self.track.get('duration') or 30)))
                self.sound.seek(target); self.position=target
            except Exception: pass
        self.on_change()

    def seek_relative(self, seconds): self.seek(self.position + float(seconds))


    def set_volume(self, value):
        self.volume = max(0.0, min(1.0, float(value)))
        self.muted = self.volume <= 0.001

        if self.sound:
            self.sound.volume = 0.0 if self.muted else self.volume

        self.on_change()

    def toggle_mute(self):
        self.muted = not self.muted

        if not self.muted and self.volume <= 0.001:
            self.volume = 0.5

        if self.sound:
            self.sound.volume = 0.0 if self.muted else self.volume

        self.on_change()

    def cycle_repeat(self):
        self.repeat_mode = {'off':'all', 'all':'one', 'one':'off'}[self.repeat_mode]
        self.on_change()
        return self.repeat_mode

    def toggle_shuffle(self, queue=None, current_index=0):
        self.shuffle_enabled = not self.shuffle_enabled
        if self.shuffle_enabled and queue:
            head = queue[:current_index+1]
            tail = queue[current_index+1:]
            random.shuffle(tail)
            queue[:] = head + tail
        self.on_change()
        return self.shuffle_enabled

    def _tick(self, _dt):
        if not self.sound or not self.playing:
            return
        try:
            pos = float(self.sound.get_pos() or 0)
            self.position = max(0.0, pos)
            duration = float((self.track or {}).get('duration') or 0)
            ended = self.sound.state != 'play' or (duration > 0 and pos >= duration - .35)

            if ended:
                self.playing = False
                app = App.get_running_app()
                if self.repeat_mode == 'one' and self.track:
                    self.restart_current()
                elif app:
                    app.advance_track(automatic=True)
                else:
                    self.on_change()
        except Exception:
            pass


class CircularAsyncImage(AsyncImage):
    """AsyncImage recortada en círculo mediante stencil de Kivy."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            StencilPush(); self._clip = Ellipse(pos=self.pos, size=self.size); StencilUse()
        with self.canvas.after:
            StencilUnUse(); StencilPop()
        self.bind(pos=self._sync_circle, size=self._sync_circle)
    def _sync_circle(self, *_):
        self._clip.pos=self.pos; self._clip.size=self.size


def contrast_on(color):
    """Color de icono legible (claro u oscuro) sobre un fondo dado."""
    r,g,b=color[:3]; lum=.2126*r+.7152*g+.0722*b
    return (0.07,0.05,0.12,1) if lum>.62 else (1,1,1,1)


class AvatarCircle(Widget):
    """Foto de perfil perfectamente circular (recorte centrado, sin deformar) con aro de color.
    Sin foto, muestra la inicial del nombre dentro del círculo."""
    def __init__(self, source='', initial='I', ring=None, ring_width=3, **kwargs):
        super().__init__(**kwargs)
        self._ring_color = PURPLE if ring is None else ring
        self._ring_width = dp(ring_width)
        self._texture = None
        if source:
            try:
                from kivy.core.image import Image as CoreImage
                self._texture = CoreImage(str(source), nocache=True).texture
            except Exception:
                self._texture = None
        self._label = None
        if self._texture is None:
            self._label = Label(text=(initial or 'I')[:1].upper(), bold=True, color=contrast_on(self._ring_color),
                                font_size=dp(48))
            self.add_widget(self._label)
        self.bind(pos=self._draw, size=self._draw); self._draw()
    def _draw(self, *_):
        self.canvas.before.clear()
        d = min(self.width, self.height)
        if d <= 0: return
        cx, cy = self.center_x, self.center_y
        ring = self._ring_width
        with self.canvas.before:
            Color(*self._ring_color)
            Ellipse(pos=(cx-d/2, cy-d/2), size=(d, d))
            inner = d - 2*ring
            if self._texture is not None:
                tex = self._texture
                w, h = tex.size
                fx = fy = 0.0
                if w > h: fx = (1 - h/float(w)) / 2.0
                elif h > w: fy = (1 - w/float(h)) / 2.0
                u0, v0 = tex.uvpos; du, dv = tex.uvsize
                ua, ub = u0 + du*fx, u0 + du*(1-fx)
                va, vb = v0 + dv*fy, v0 + dv*(1-fy)
                Color(1, 1, 1, 1)
                Ellipse(pos=(cx-inner/2, cy-inner/2), size=(inner, inner), texture=tex,
                        tex_coords=(ua, va, ub, va, ub, vb, ua, vb))
            else:
                Color(*self._ring_color)
                Ellipse(pos=(cx-inner/2, cy-inner/2), size=(inner, inner))
        if self._label is not None:
            self._label.size = (d, d); self._label.center = (cx, cy)
            self._label.font_size = d * .38


class Surface(BoxLayout):
    def __init__(self, color=None, radius=18, **kwargs):
        super().__init__(**kwargs)
        color = PANEL if color is None else color
        with self.canvas.before:
            self._c = Color(*color); self._r = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius)])
        self.bind(pos=self._update, size=self._update)
    def _update(self, *_): self._r.pos=self.pos; self._r.size=self.size


class Txt(Label):
    def __init__(self, text='', size=14, color=WHITE, bold=False, align='left', **kwargs):
        super().__init__(text=text, font_size=dp(size), color=color, bold=bold,
            halign=align, valign='middle', **kwargs)
        self.bind(size=lambda *_: setattr(self, 'text_size', self.size))


class Action(Button):
    def __init__(self, text, callback=None, fill=None, color=WHITE, height=46, **kwargs):
        fill = PURPLE_DARK if fill is None else fill
        super().__init__(text=text, size_hint_y=None, height=dp(height), font_size=dp(14),
            bold=True, color=color, background_normal='', background_down='',
            background_color=(0,0,0,0), **kwargs)
        self._fill=fill; self.callback=callback
        with self.canvas.before:
            self._color=Color(*fill); self._rect=RoundedRectangle(pos=self.pos,size=self.size,radius=[dp(13)])
        self.bind(pos=self._sync,size=self._sync,on_release=self._run)
    def _sync(self,*_): self._rect.pos=self.pos; self._rect.size=self.size
    def _run(self,*_):
        if self.callback: self.callback()



class HueBar(Widget):
    """Franja arcoíris táctil para elegir el tono (0-1) del tema."""
    def __init__(self, hue=0.6, on_change=None, **kwargs):
        super().__init__(**kwargs)
        self.hue = hue; self.on_change = on_change
        self.bind(pos=self.draw, size=self.draw); self.draw()
    def draw(self, *_):
        self.canvas.clear()
        steps = 48; width = self.width / steps
        with self.canvas:
            for i in range(steps):
                Color(*hsv(i / steps, 0.75, 0.95))
                Rectangle(pos=(self.x + i * width, self.y), size=(width + 1, self.height))
            x = self.x + self.width * self.hue
            Color(1, 1, 1, 1)
            Line(rectangle=(x - dp(3), self.y - dp(2), dp(6), self.height + dp(4)), width=dp(1.6))
    def _set_from_touch(self, touch):
        if self.width <= 0: return
        self.hue = min(1.0, max(0.0, (touch.x - self.x) / self.width)); self.draw()
        if self.on_change: self.on_change(self.hue)
    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            touch.grab(self); self._set_from_touch(touch); return True
        return super().on_touch_down(touch)
    def on_touch_move(self, touch):
        if touch.grab_current is self: self._set_from_touch(touch); return True
        return super().on_touch_move(touch)
    def on_touch_up(self, touch):
        if touch.grab_current is self: touch.ungrab(self); return True
        return super().on_touch_up(touch)


class PremiumIcon(Widget):
    """Iconos vectoriales dibujados con el canvas de Kivy; no dependen de fuentes externas."""
    def __init__(self, kind='home', color=WHITE, **kwargs):
        super().__init__(**kwargs); self.kind=kind; self.icon_color=color
        self.bind(pos=self.draw, size=self.draw); self.draw()
    def draw(self, *_):
        self.canvas.clear(); x,y=self.x,self.y; w,h=self.width,self.height
        if w <= 0 or h <= 0: return
        cx,cy=x+w/2,y+h/2; u=min(w,h)*.34
        with self.canvas:
            Color(*self.icon_color)
            def line(points, width=1.8, close=False): Line(points=points, width=width, close=close, cap='round', joint='round')
            def circle(px,py,r,fill=False):
                if fill: Ellipse(pos=(px-r,py-r),size=(2*r,2*r))
                else: Line(circle=(px,py,r),width=1.8)
            k=self.kind
            if k=='home':
                line([cx-u,cy-u*.05,cx,cy+u*.9,cx+u,cy-u*.05]); line([cx-u*.68,cy-u*.02,cx-u*.68,cy-u*.95,cx-u*.25,cy-u*.95,cx-u*.25,cy-u*.52]); line([cx+u*.68,cy-u*.02,cx+u*.68,cy-u*.95,cx-u*.68,cy-u*.95])
            elif k=='search': circle(cx-u*.15,cy+u*.15,u*.62); line([cx+u*.3,cy-u*.3,cx+u,cy-u])
            elif k=='music': line([cx+u*.25,cy+u*.75,cx+u*.25,cy-u*.6,cx+u*.85,cy-u*.45,cx+u*.85,cy+u*.25]); circle(cx-u*.05,cy-u*.1,u*.3,True); circle(cx+u*.55,cy-u*.28,u*.3,True)
            elif k=='user': circle(cx,cy+u*.48,u*.38); line([cx-u*.85,cy-u*.8,cx-u*.7,cy-u*.35,cx-u*.35,cy-u*.12,cx+u*.35,cy-u*.12,cx+u*.7,cy-u*.35,cx+u*.85,cy-u*.8])
            elif k=='play':
                Triangle(points=[cx-u*.5,cy-u*.8,cx-u*.5,cy+u*.8,cx+u*.85,cy]); line([cx-u*.5,cy-u*.8,cx+u*.85,cy,cx-u*.5,cy+u*.8],2.4,True)
            elif k=='pause':
                RoundedRectangle(pos=(cx-u*.65,cy-u*.7),size=(u*.38,u*1.4),radius=[u*.12]); RoundedRectangle(pos=(cx+u*.27,cy-u*.7),size=(u*.38,u*1.4),radius=[u*.12])
            elif k=='next':
                Triangle(points=[cx-u*.75,cy-u*.72,cx-u*.75,cy+u*.72,cx+u*.35,cy]); line([cx-u*.75,cy-u*.72,cx+u*.35,cy,cx-u*.75,cy+u*.72],2,True); line([cx+u*.72,cy-u*.75,cx+u*.72,cy+u*.75],2.8)
            elif k=='prev':
                Triangle(points=[cx+u*.75,cy-u*.72,cx+u*.75,cy+u*.72,cx-u*.35,cy]); line([cx+u*.75,cy-u*.72,cx-u*.35,cy,cx+u*.75,cy+u*.72],2,True); line([cx-u*.72,cy-u*.75,cx-u*.72,cy+u*.75],2.8)
            elif k in ('heart','heart_filled'):
                if k=='heart_filled':
                    Ellipse(pos=(cx-u*.78,cy-u*.2),size=(u*.92,u*.92))
                    Ellipse(pos=(cx-u*.14,cy-u*.2),size=(u*.92,u*.92))
                    Triangle(points=[cx-u*.78,cy+u*.12,cx+u*.78,cy+u*.12,cx,cy-u*.92])
                else:
                    pts=[]
                    for i in range(41):
                        import math
                        a=math.pi*2*i/40; px=16*math.sin(a)**3/17; py=(13*math.cos(a)-5*math.cos(2*a)-2*math.cos(3*a)-math.cos(4*a))/17
                        pts.extend([cx+px*u,cy+py*u])
                    line(pts,1.8,True)
            elif k=='stop': RoundedRectangle(pos=(cx-u*.58,cy-u*.58),size=(u*1.16,u*1.16),radius=[u*.12])
            elif k=='shuffle':
                line([cx-u,cy+u*.55,cx-u*.25,cy+u*.55,cx+u*.25,cy-u*.55,cx+u,cy-u*.55]); line([cx+u*.48,cy-u*.88,cx+u,cy-u*.55,cx+u*.48,cy-u*.2]); line([cx-u,cy-u*.55,cx-u*.25,cy-u*.55,cx+u*.25,cy+u*.55,cx+u,cy+u*.55]); line([cx+u*.48,cy+u*.2,cx+u,cy+u*.55,cx+u*.48,cy+u*.88])
            elif k=='repeat':
                line([cx-u*.7,cy+u*.25,cx-u*.7,cy+u*.65,cx+u*.55,cy+u*.65,cx+u*.8,cy+u*.35]); line([cx+u*.45,cy+u*.35,cx+u*.8,cy+u*.35,cx+u*.8,cy+u*.7]); line([cx+u*.7,cy-u*.25,cx+u*.7,cy-u*.65,cx-u*.55,cy-u*.65,cx-u*.8,cy-u*.35]); line([cx-u*.45,cy-u*.35,cx-u*.8,cy-u*.35,cx-u*.8,cy-u*.7])
            elif k=='repeat_one':
                line([cx-u*.7,cy+u*.25,cx-u*.7,cy+u*.65,cx+u*.55,cy+u*.65,cx+u*.8,cy+u*.35]); line([cx+u*.45,cy+u*.35,cx+u*.8,cy+u*.35,cx+u*.8,cy+u*.7]); line([cx+u*.7,cy-u*.25,cx+u*.7,cy-u*.65,cx-u*.55,cy-u*.65,cx-u*.8,cy-u*.35]); line([cx-u*.45,cy-u*.35,cx-u*.8,cy-u*.35,cx-u*.8,cy-u*.7]); line([cx,cy-u*.25,cx,cy+u*.3])
            elif k=='forward': line([cx-u*.7,cy-u*.65,cx+u*.1,cy,cx-u*.7,cy+u*.65],2.2,True); line([cx+u*.15,cy-u*.65,cx+u*.95,cy,cx+u*.15,cy+u*.65],2.2,True)
            elif k=='rewind': line([cx+u*.7,cy-u*.65,cx-u*.1,cy,cx+u*.7,cy+u*.65],2.2,True); line([cx-u*.15,cy-u*.65,cx-u*.95,cy,cx-u*.15,cy+u*.65],2.2,True)
            elif k=='volume':
                line([cx-u*.85,cy-u*.3,cx-u*.45,cy-u*.3,cx+u*.1,cy-u*.75,cx+u*.1,cy+u*.75,cx-u*.45,cy+u*.3,cx-u*.85,cy+u*.3],1.9,True); line([cx+u*.35,cy-u*.45,cx+u*.65,cy,cx+u*.35,cy+u*.45])
            elif k=='mute':
                line([cx-u*.85,cy-u*.3,cx-u*.45,cy-u*.3,cx+u*.1,cy-u*.75,cx+u*.1,cy+u*.75,cx-u*.45,cy+u*.3,cx-u*.85,cy+u*.3],1.9,True); line([cx+u*.35,cy-u*.35,cx+u*.85,cy+u*.35]); line([cx+u*.85,cy-u*.35,cx+u*.35,cy+u*.35])
            elif k=='settings':
                circle(cx,cy,u*.42); circle(cx,cy,u*.12)
                import math
                for i in range(8):
                    a=i*math.pi/4; px=cx+math.cos(a)*u*.72; py=cy+math.sin(a)*u*.72; circle(px,py,u*.12,True)
            elif k=='plus': line([cx-u*.7,cy,cx+u*.7,cy],2.2); line([cx,cy-u*.7,cx,cy+u*.7],2.2)
            elif k=='camera':
                line([cx-u,cy-u*.45,cx-u*.55,cy-u*.45,cx-u*.35,cy-u*.78,cx+u*.35,cy-u*.78,cx+u*.55,cy-u*.45,cx+u,cy-u*.45,cx+u,cy+u*.65,cx-u,cy+u*.65],1.8,True); circle(cx,cy,u*.35)
            elif k=='image':
                line([cx-u,cy-u*.7,cx+u,cy-u*.7,cx+u,cy+u*.7,cx-u,cy+u*.7],1.8,True); circle(cx-u*.35,cy+u*.3,u*.13,True); line([cx-u*.8,cy-u*.4,cx-u*.2,cy+u*.15,cx+u*.15,cy-u*.1,cx+u*.8,cy+u*.5])
            elif k=='back': line([cx+u*.7,cy,cx-u*.7,cy,cx-u*.1,cy+u*.6]); line([cx-u*.7,cy,cx-u*.1,cy-u*.6])
            elif k=='list':
                for j in range(3): circle(cx-u*.75,cy+(j-1)*u*.55,u*.09,True); line([cx-u*.4,cy+(j-1)*u*.55,cx+u*.8,cy+(j-1)*u*.55])
            elif k=='youtube':
                RoundedRectangle(pos=(cx-u,cy-u*.62),size=(u*2,u*1.24),radius=[u*.28]); Color(*BG); line([cx-u*.22,cy-u*.34,cx+u*.42,cy,cx-u*.22,cy+u*.34],2,True)

class IconButton(Button):
    def __init__(self, kind, callback=None, color=WHITE,
                 fill=(0,0,0,0), icon_size=24, **kwargs):

        super().__init__(
            text='',
            background_normal='',
            background_down='',
            background_color=(0, 0, 0, 0),
            **kwargs
        )
        # Fondo redondeado propio y brillo suave al presionar (el fondo cuadrado de Button se evita).
        with self.canvas.before:
            self._fill_color = Color(*fill)
            self._fill_rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(16)])
            self._press_color = Color(1, 1, 1, 0)
            self._press_rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(16)])
        self.bind(pos=self._sync_bg, size=self._sync_bg, state=self._on_press_state)

        self.icon_size = dp(icon_size)

        self.icon = PremiumIcon(
            kind=kind,
            color=color,
            size_hint=(None, None),
            size=(self.icon_size, self.icon_size),
            pos_hint={'center_x': .5, 'center_y': .5}
        )

        self.add_widget(self.icon)
        self.bind(pos=self._sync_icon, size=self._sync_icon)

        if callback:
            self.bind(on_release=lambda *_: callback())

    def _sync_bg(self, *_):
        for r in (self._fill_rect, self._press_rect):
            r.pos = self.pos; r.size = self.size
    def _on_press_state(self, _w, state):
        self._press_color.a = .14 if state == 'down' else 0
    def _sync_icon(self, *_):
        self.icon.size = (self.icon_size, self.icon_size)
        self.icon.center = self.center

class MusicBoxApp(App):
    title = 'Music Box'
    def build(self):
        self.data=load_data(); apply_theme(self.data.get('theme')); Window.clearcolor = BG
        self.logged_in=bool(self.data.get('user')); self.player=MusicPlayer(self.refresh_player)
        self.track_cache=[]; self.queue=[]; self.queue_original=[]; self.queue_index=0; self.active_tab='Inicio'; self.current_screen=None
        self.root_layout=BoxLayout(orientation='vertical', spacing=0)
        self.sm=ScreenManager(transition=FadeTransition(duration=.18))
        for name, cls in [('Inicio',HomeScreen),('Buscar',DiscoverScreen),('Música',LibraryScreen),('Tú',ProfileScreen)]:
            self.sm.add_widget(cls(name=name.lower(), app=self))
        self.sm.add_widget(PlayerScreen(name='reproductor', app=self))
        self.sm.add_widget(LyricsScreen(name='letra', app=self))
        self.root_layout.add_widget(self.sm)
        self.sm.current_screen.refresh()
        self.mini=Surface(color=MINI, radius=20, size_hint_y=None, height=dp(76), padding=[dp(12),dp(8)], spacing=dp(8))
        self.root_layout.add_widget(self.mini)
        self.mini.bind(on_touch_down=lambda _w,touch:self.open_player() if self.mini.collide_point(*touch.pos) and touch.x < self.mini.right-dp(125) else None)
        self.nav=BoxLayout(size_hint_y=None,height=dp(66),padding=[dp(6),dp(5)],spacing=dp(4))
        for title,kind in [('Inicio','home'),('Buscar','search'),('Música','music'),('Tú','user')]:
            b=Button(text=title, font_size=dp(11), bold=True, color=PURPLE if title=='Inicio' else MUTED,
                background_normal='',background_color=(0,0,0,0),halign='center',valign='bottom',padding=[0,dp(3)])
            icon=PremiumIcon(kind=kind,color=PURPLE if title=='Inicio' else MUTED,size_hint=(None,None),size=(dp(25),dp(25)),pos_hint={'center_x':.5,'top':.98})
            b.add_widget(icon); b.bind(pos=lambda _b,*_,ic=icon: setattr(ic,'center',( _b.center_x, _b.y+dp(42))),size=lambda _b,*_,ic=icon: setattr(ic,'center',(_b.center_x,_b.y+dp(42)))); icon.center=(b.center_x,b.y+dp(42)); b.bind(on_release=lambda _b,t=title:self.navigate(t)); self.nav.add_widget(b)
        self.root_layout.add_widget(self.nav)
        self.refresh_player(); return self.root_layout

    def navigate(self, tab):
        self.active_tab=tab; self.sm.current=tab.lower()
        for i,b in enumerate(self.nav.children[::-1]):
            active=['Inicio','Buscar','Música','Tú'][i]==tab
            b.color=PURPLE if active else MUTED
            if b.children: b.children[0].icon_color=PURPLE if active else MUTED; b.children[0].draw()
        if tab != 'Reproductor':
            screen = self.sm.current_screen
            last = getattr(screen, '_last_rendered_at', 0.0)
            if (not getattr(screen, '_has_rendered', False)
                    or getattr(screen, '_data_revision', -1) != DATA_REVISION
                    or time.monotonic() - last > 12.0):
                screen.refresh()
    def notify(self,message):
        p=Popup(title='Music Box',content=Txt(message,color=WHITE),size_hint=(.84,None),height=dp(180))
        p.open(); Clock.schedule_once(lambda _dt:p.dismiss(),3.5)
    def set_theme(self, theme):
        """Guarda y aplica un tema, repintando navegación, mini reproductor y pantallas."""
        self.data['theme'] = dict(theme); save_data(self.data)
        apply_theme(theme); Window.clearcolor = BG
        self.mini._c.rgba = MINI
        for screen in self.sm.screens: screen._has_rendered = False
        self._mini_track_id = object()   # fuerza reconstruir el mini reproductor con los colores nuevos
        self.refresh_player()
        self.navigate(self.active_tab if self.active_tab in ('Inicio','Buscar','Música','Tú') else 'Tú')
    def open_lyrics(self):
        if not self.player.track:
            self.notify('Reproduce una canción para ver su letra.'); return
        self.sm.current = 'letra'; self.sm.current_screen.refresh()
    def refresh_player(self):
        """Actualiza el mini reproductor sin reconstruirlo en cada cambio de estado."""
        if not hasattr(self, 'mini'):
            return
        track = self.player.track
        track_id = str(track.get('id')) if track else None
        same_track = getattr(self, '_mini_track_id', object()) == track_id
        if track_id and self.sm.current == 'letra' and getattr(self.sm.current_screen, '_rendered_track_id', None) != track_id:
            self.sm.current_screen.refresh()   # cambió la canción mientras se veía la letra

        if same_track and track is not None:
            # Solo cambian los estados de los controles: evita parpadeos y recargas de portada.
            if hasattr(self, 'mini_play_button'):
                self.mini_play_button.icon.kind = 'pause' if self.player.playing else 'play'
                self.mini_play_button.icon.draw()
            if hasattr(self, 'mini_favorite_button'):
                liked = self.is_favorite(track)
                self.mini_favorite_button.icon.kind = 'heart_filled' if liked else 'heart'
                self.mini_favorite_button.icon.icon_color = PURPLE if liked else WHITE
                self.mini_favorite_button.icon.draw()
        else:
            self.mini.clear_widgets()
            self._mini_track_id = track_id
            self.mini_play_button = None
            self.mini_favorite_button = None
            if not track:
                self.mini.add_widget(PremiumIcon('music', color=WHITE, size_hint=(None, None), size=(dp(28), dp(28))))
                self.mini.add_widget(Txt('Selecciona una canción para comenzar', size=13, color=WHITE))
            else:
                if track.get('artwork'):
                    self.mini.add_widget(AsyncImage(source=track['artwork'], size_hint=(None, None), size=(dp(54), dp(54))))
                info = BoxLayout(orientation='vertical', spacing=0)
                info.add_widget(Txt(track.get('title', 'Canción'), size=13, bold=True))
                info.add_widget(Txt(track.get('artist', ''), size=11, color=(.9, .85, 1, 1)))
                self.mini.add_widget(info)
                liked = self.is_favorite(track)
                self.mini_favorite_button = IconButton('heart_filled' if liked else 'heart',
                    lambda t=track: self.toggle_favorite(t), color=PURPLE if liked else WHITE,
                    size_hint_x=None, width=dp(38))
                self.mini.add_widget(self.mini_favorite_button)
                self.mini_play_button = CirclePlayButton('pause' if self.player.playing else 'play',
                    lambda: self.player.pause() if self.player.playing else self.player.resume(),
                    size_hint=(None, None), size=(dp(44), dp(44)), icon_size=22, pos_hint={'center_y': .5})
                self.mini.add_widget(self.mini_play_button)
                self.mini.add_widget(IconButton('next', self.next_track, color=WHITE, size_hint_x=None, width=dp(38)))
                self.mini.opacity = .72
                Animation(opacity=1, duration=.22, t='out_quad').start(self.mini)

        if self.sm.current == 'reproductor':
            screen = self.sm.current_screen
            current_id = track_id
            if getattr(screen, '_rendered_track_id', None) != current_id and current_id is not None:
                screen.refresh()
            else:
                screen.update_progress()
                if hasattr(screen, 'update_control_states'):
                    screen.update_control_states()
                # La cola solo cambia al cambiar de pista, no al pausar, silenciar o repetir.
                if not same_track and hasattr(screen, 'refresh_queue'):
                    screen.refresh_queue()
    def play_from_list(self,track,tracks):
        self.queue=list(tracks) if tracks else [track]
        self.queue_original=list(self.queue)
        self.queue_index=next((i for i,x in enumerate(self.queue) if x.get('id')==track.get('id')),0)
        self.player.play(track); self.add_recent(track)
        self.load_related_tracks(track)
    def load_related_tracks(self, track):
        """Completa una cola corta con temas del mismo artista si la fuente no aportó más."""
        if len(self.queue) > self.queue_index + 1: return
        artist=track.get('artist','').strip()
        if not artist: return
        def worker():
            try: related=api_search(artist,limit=12)
            except Exception: related=[]
            def done(_dt):
                known={str(x.get('id')) for x in self.queue}
                additions=[x for x in related if str(x.get('id')) not in known and x.get('preview')]
                self.queue.extend(additions[:8])
                if not self.player.shuffle_enabled: self.queue_original=list(self.queue)
                else:
                    tail=self.queue[self.queue_index+1:]; random.shuffle(tail); self.queue[self.queue_index+1:]=tail
                if self.sm.current == 'reproductor': self.sm.current_screen.refresh_queue()
            Clock.schedule_once(done,0)
        submit_worker(worker)
    def toggle_shuffle(self):
        was_enabled=self.player.shuffle_enabled
        if not was_enabled:
            self.queue_original=list(self.queue)
            self.player.toggle_shuffle(self.queue,self.queue_index)
        else:
            current_id=self.player.track.get('id') if self.player.track else None
            restored=list(self.queue_original or self.queue)
            self.queue=restored
            self.queue_index=next((i for i,x in enumerate(self.queue) if x.get('id')==current_id),0)
            self.player.shuffle_enabled=False; self.player.on_change()
        if self.sm.current=='reproductor': self.sm.current_screen.refresh_queue()

    def advance_track(self, automatic=False):
        if not self.queue:
            if self.player.track and self.player.repeat_mode == 'all': self.player.restart_current()
            else: self.player.stop()
            return
        if self.queue_index + 1 < len(self.queue): self.queue_index += 1
        elif self.player.repeat_mode == 'all': self.queue_index=0
        else:
            self.player.stop(); return
        track=self.queue[self.queue_index]; self.player.play(track); self.add_recent(track)
        if len(self.queue) <= self.queue_index + 1: self.load_related_tracks(track)
    def next_track(self): self.advance_track(automatic=False)
    def previous_track(self):
        if not self.player.track: return
        if self.player.position > 3.0:
            self.player.seek(0); return
        if self.queue:
            if self.queue_index > 0: self.queue_index -= 1
            elif self.player.repeat_mode == 'all': self.queue_index=len(self.queue)-1
            else: self.player.seek(0); return
            track=self.queue[self.queue_index]; self.player.play(track); self.add_recent(track)
        else: self.player.seek(0)
    def open_player(self):
        if not self.player.track: self.notify('Busca una canción para reproducirla.'); return
        self.sm.current='reproductor'; self.sm.current_screen.refresh()
    def toggle_favorite(self,track):
        fav=self.data['favorites']; tid=track['id']
        self.data['favorites']=[x for x in fav if x.get('id')!=tid] if any(x.get('id')==tid for x in fav) else fav+[track]
        save_data(self.data); self.refresh_player()
        for button in (getattr(self,'mini_favorite_button',None), getattr(self.sm.get_screen('reproductor'),'favorite_button',None)):
            if button is not None:
                button.opacity=.35
                Animation(opacity=1,duration=.24).start(button)
                if hasattr(button,'icon'):
                    button.icon.kind='heart_filled' if self.is_favorite(track) else 'heart'
                    button.icon.icon_color=PURPLE if self.is_favorite(track) else WHITE
                    button.icon.draw()
        if self.sm.current == 'reproductor': self.sm.current_screen.update_control_states()
        self.notify('Añadida a favoritos 💜' if self.is_favorite(track) else 'Eliminada de favoritos')
    def is_favorite(self,track): return any(x.get('id')==track.get('id') for x in self.data['favorites'])
    def add_recent(self,track):
        counts=self.data.setdefault('play_counts', {})
        counts[str(track.get('id'))]=int(counts.get(str(track.get('id')),0))+1
        artist=track.get('artist','').strip()
        if artist:
            artist_counts=self.data.setdefault('artist_play_counts', {})
            artist_counts[artist]=int(artist_counts.get(artist,0))+1
        self.data['recent']=[track]+[x for x in self.data['recent'] if x.get('id')!=track.get('id')]
        self.data['recent']=self.data['recent'][:30]; save_data(self.data)
    def search(self,term,callback):
        if not term.strip(): return
        def worker():
            try: results=api_search(term.strip())
            except Exception as exc: results=[]; error=str(exc)
            else: error=''
            Clock.schedule_once(lambda _dt:callback(results,error),0)
        submit_worker(worker)


class BaseScreen(Screen):
    def __init__(self,app,**kwargs): super().__init__(**kwargs); self.app=app
    def shell(self,title,subtitle=None):
        self._last_rendered_at = time.monotonic(); self._has_rendered = True
        self._data_revision = DATA_REVISION
        self.clear_widgets(); outer=BoxLayout(orientation='vertical',padding=[dp(20),dp(14),dp(20),dp(12)],spacing=dp(12))
        header=BoxLayout(size_hint_y=None,height=dp(58))
        header.add_widget(Txt(title,size=31,bold=True))
        outer.add_widget(header)
        if subtitle: outer.add_widget(Txt(subtitle,size=13,color=MUTED,size_hint_y=None,height=dp(24)))
        scroll=ScrollView(do_scroll_x=False,bar_width=dp(2)); self.content=GridLayout(cols=1,spacing=dp(15),size_hint_y=None)
        self.content.bind(minimum_height=self.content.setter('height')); scroll.add_widget(self.content); outer.add_widget(scroll)
        self.add_widget(outer); return self.content
    def section(self,title):
        self.content.add_widget(Txt(title,size=21,bold=True,size_hint_y=None,height=dp(36)))
    def card(self,title,subtitle='',callback=None):
        c=Surface(color=PANEL,radius=16,padding=dp(14),spacing=dp(5),size_hint_y=None,height=dp(76),orientation='vertical')
        c.add_widget(Txt(title,size=15,bold=True));
        if subtitle: c.add_widget(Txt(subtitle,size=12,color=MUTED))
        if callback:
            c.bind(on_touch_down=lambda _w,t: callback() if c.collide_point(*t.pos) else None)
        self.content.add_widget(c); return c
    def track_row(self,t):
        row=Surface(color=PANEL,radius=13,padding=[dp(10),dp(7)],spacing=dp(8),size_hint_y=None,height=dp(68))
        artwork=t.get('artwork')
        if artwork:
            row.add_widget(AsyncImage(source=artwork,size_hint=(None,None),size=(dp(50),dp(50))))
        info=BoxLayout(orientation='vertical',spacing=0); info.add_widget(Txt(t.get('title',''),size=14,bold=True)); info.add_widget(Txt(t.get('artist',''),size=11,color=MUTED))
        row.add_widget(info)
        row.add_widget(IconButton('heart_filled' if self.app.is_favorite(t) else 'heart',lambda:self.app.toggle_favorite(t),color=PURPLE if self.app.is_favorite(t) else WHITE,size_hint_x=None,width=dp(38),size_hint_y=None,height=dp(42)))
        row.add_widget(Action('+',lambda:self.add_to_playlist(t),height=42,fill=PANEL2,size_hint_x=None,width=dp(38)))
        row.add_widget(IconButton('play',lambda:self.play_track(t),color=WHITE,size_hint_x=None,width=dp(44),size_hint_y=None,height=dp(42)))
        row.bind(on_touch_down=lambda _w,touch:self.open_track(t) if row.collide_point(*touch.pos) and touch.x < row.right-dp(125) else None)
        self.content.add_widget(row)
    def open_track(self,t): self.app.play_from_list(t,self.app.track_cache if any(x.get('id')==t.get('id') for x in self.app.track_cache) else [t]); self.app.open_player()
    def play_track(self,t):
        self.app.play_from_list(t,self.app.track_cache if any(x.get('id')==t.get('id') for x in self.app.track_cache) else [t])
        self.app.open_player()
    def add_to_playlist(self,track):
        names=list(self.app.data['playlists'].keys())
        if not names: self.app.notify('Primero crea una lista de reproducción.'); return
        box=BoxLayout(orientation='vertical',padding=dp(12),spacing=dp(7))
        pop=Popup(title='Añadir a una lista',content=box,size_hint=(.86,None),height=dp(min(130+len(names)*58,430)))
        for name in names:
            def add(n=name):
                items=self.app.data['playlists'].setdefault(n,[])
                if not any(x.get('id')==track.get('id') for x in items): items.append(track)
                save_data(self.app.data); pop.dismiss(); self.app.notify('Canción añadida a '+n)
            box.add_widget(Action(name,add,height=46))
        pop.open()
    def refresh(self): pass
    def show_player(self): self.app.open_player()



class HomeScreen(BaseScreen):
    """Inicio con modo Para ti/Tendencias, onboarding de artistas y carruseles editoriales."""
    def __init__(self, app, **kwargs):
        super().__init__(app, **kwargs)
        self.top_albums=[]; self.top_songs=[]; self.artist_results=[]
        self.top_loading=False; self.artist_query=''; self.recommendations_loading=False; self.personalized_tracks=[]

    def refresh(self):
        self.shell('Music Box', None)
        # Buscador principal
        search = Surface(color=PANEL, radius=22, size_hint_y=None, height=dp(54), padding=[dp(14), dp(4)], spacing=dp(10))
        search.orientation='horizontal'
        search.add_widget(PremiumIcon('search', color=MUTED, size_hint=(None,None), size=(dp(23),dp(23))))
        field=TextInput(hint_text='Canciones, artistas, álbumes', multiline=False, background_normal='',
            background_active='', background_color=(0,0,0,0), foreground_color=WHITE, hint_text_color=MUTED,
            cursor_color=PURPLE, font_size=dp(15), padding=[dp(4),dp(12)])
        field.bind(on_text_validate=lambda *_: self._go_search(field.text))
        search.add_widget(field)
        search.add_widget(IconButton('search',lambda:self._go_search(field.text),color=PURPLE,size_hint_x=None,width=dp(36)))
        self.content.add_widget(search)

        modebox=Surface(color=PANEL, radius=25, size_hint_y=None, height=dp(58), padding=dp(5), spacing=dp(5))
        modebox.orientation='horizontal'
        current=self.app.data.get('home_mode','Para ti')
        modebox.add_widget(self._home_mode_option('Para ti','music',current=='Para ti'))
        modebox.add_widget(self._home_mode_option('Tendencias','youtube',current=='Tendencias'))
        self.content.add_widget(modebox)
        if current=='Tendencias': self.render_trends()
        elif len(self.app.data.get('selected_artists',[]))<5: self.render_artist_setup()
        else: self.render_for_you()

    def _home_mode_option(self, label, icon, active):
        option=Surface(color=PURPLE if active else (0,0,0,0),radius=21,
                       padding=[dp(8),dp(4)],spacing=dp(7))
        option.orientation='horizontal'
        option.add_widget(PremiumIcon(icon,color=BG if active else MUTED,
                                      size_hint=(None,None),size=(dp(21),dp(21))))
        option.add_widget(Txt(label,size=14,bold=True,color=BG if active else WHITE,align='center'))
        option.bind(on_touch_down=lambda w,t,mode=label:self.set_mode(mode) if w.collide_point(*t.pos) else None)
        return option

    def set_mode(self,mode,from_switch=False):
        self.app.data['home_mode']=mode
        save_data(self.app.data)
        # Reconstruye la cabecera y el selector con el estado nuevo.
        self.refresh()

    def _go_search(self,term):
        self.app.navigate('Buscar'); self.app.sm.get_screen('buscar').quick_search(term)

    def render_artist_setup(self):
        panel=Surface(color=PANEL,radius=20,orientation='vertical',padding=dp(17),spacing=dp(8),size_hint_y=None,height=dp(145))
        panel.add_widget(Txt('Activa la sección Para ti',size=19,bold=True))
        panel.add_widget(Txt(f"Guarda {max(0,5-len(self.app.data.get('selected_artists',[])))} artistas más para activar tus recomendaciones personalizadas.",size=13,color=MUTED))
        panel.add_widget(Action('ELEGIR ARTISTAS',self.focus_artist_search,fill=SOFT,color=PURPLE,height=40))
        self.content.add_widget(panel)
        self.section('Configura tu selección para ti')
        self.content.add_widget(Txt('Guarda algunos de tus artistas favoritos y prepararemos recomendaciones a partir de ellos.',size=13,color=MUTED,size_hint_y=None,height=dp(42)))
        self.section('Elegir artistas')
        selected=self.app.data.setdefault('selected_artists',[])
        progress=BoxLayout(size_hint_y=None,height=dp(28),spacing=dp(8))
        progress.add_widget(Txt(f'{len(selected)} / 5 artistas',size=12,bold=True,color=PURPLE,size_hint_x=None,width=dp(95)))
        bar=Surface(color=PANEL2,radius=8,size_hint_y=None,height=dp(10)); bar.orientation='horizontal'
        fill=Widget(size_hint=(None,1),width=0)
        with fill.canvas.before: Color(*PURPLE); fill._r=RoundedRectangle(pos=fill.pos,size=fill.size,radius=[dp(6)])
        fill.bind(pos=lambda w,*_:setattr(w._r,'pos',w.pos),size=lambda w,*_:setattr(w._r,'size',w.size))
        def update_fill(*_): fill.width=max(0,bar.width*min(len(selected),5)/5)
        bar.bind(width=update_fill); Clock.schedule_once(update_fill,0)
        bar.add_widget(fill); progress.add_widget(bar); self.content.add_widget(progress)
        if selected:
            self.section('Tus artistas seleccionados')
            selected_scroll=ScrollView(do_scroll_x=True,do_scroll_y=False,bar_width=0,size_hint=(1,None),height=dp(142))
            selected_row=BoxLayout(orientation='horizontal',size_hint=(None,1),spacing=dp(12))
            selected_row.bind(minimum_width=selected_row.setter('width'))
            for name in selected:
                selected_row.add_widget(self._artist_photo_card(name, removable=True, width=dp(104)))
            selected_scroll.add_widget(selected_row); self.content.add_widget(selected_scroll)
        searchrow=BoxLayout(size_hint_y=None,height=dp(48),spacing=dp(7))
        self.artist_input=TextInput(hint_text='Buscar artista',multiline=False,background_normal='',background_active='',background_color=PANEL,
            foreground_color=WHITE,hint_text_color=MUTED,cursor_color=PURPLE,padding=dp(12))
        self.artist_input.bind(on_text_validate=lambda *_:self.search_artists())
        searchrow.add_widget(self.artist_input); searchrow.add_widget(Action('BUSCAR',self.search_artists,height=48,size_hint_x=None,width=dp(92)))
        self.content.add_widget(searchrow)
        self.artist_results_box=GridLayout(cols=1,spacing=dp(6),size_hint_y=None); self.artist_results_box.bind(minimum_height=self.artist_results_box.setter('height'))
        self.content.add_widget(self.artist_results_box)
        self.section('Artistas populares para empezar')
        for name in ['Bad Bunny','Feid','Trueno','Nicki Nicole','Duki','Karol G','Bizarrap','Rauw Alejandro']:
            self._artist_choice(name,'Popular')

    def focus_artist_search(self):
        if hasattr(self,'artist_input'): self.artist_input.focus=True

    def search_artists(self):
        term=self.artist_input.text.strip()
        if not term: self.app.notify('Escribe el nombre de un artista.'); return
        self.artist_results_box.clear_widgets(); self.artist_results_box.add_widget(Txt('Buscando artistas…',size=12,color=MUTED,size_hint_y=None,height=dp(32)))
        def worker():
            try: result=api_search_artists(term)
            except Exception: result=[]
            def done(_dt):
                self.artist_results_box.clear_widgets()
                if not result: self.artist_results_box.add_widget(Txt('No encontramos artistas. Comprueba tu conexión.',size=12,color=MUTED,size_hint_y=None,height=dp(36)))
                for a in result: self._artist_choice(a['name'],a.get('genre','Artista'),self.artist_results_box)
            Clock.schedule_once(done,0)
        submit_worker(worker)

    def _artist_photo_card(self, name, removable=False, width=None):
        card=BoxLayout(orientation='vertical',size_hint=(None,1),width=width or dp(112),spacing=dp(4))
        frame=Surface(color=PANEL2,radius=100,size_hint=(None,None),size=(dp(82),dp(82)),pos_hint={'center_x':.5},padding=dp(2))
        photo=CircularAsyncImage(source='',allow_stretch=True,keep_ratio=False)
        frame.add_widget(photo); card.add_widget(frame)
        card.add_widget(Txt(name,size=11,bold=True,align='center',size_hint_y=None,height=dp(30)))
        if removable:
            card.add_widget(Action('QUITAR',lambda n=name:self.remove_artist(n),height=dp(28),fill=PANEL2,color=MUTED))
        if name not in getattr(self,'_artist_art_requested',set()):
            if not hasattr(self,'_artist_art_requested'): self._artist_art_requested=set()
            self._artist_art_requested.add(name)
            def worker():
                try: artwork=api_artist_artwork(name)
                except Exception: artwork=''
                def apply(_dt):
                    if artwork: photo.source=artwork; photo.reload()
                Clock.schedule_once(apply,0)
            submit_worker(worker)
        return card

    def _artist_choice(self,name,subtitle='Artista',parent=None):
        parent=parent or self.content
        selected=self.app.data.setdefault('selected_artists',[])
        row=Surface(color=PANEL,radius=16,padding=[dp(9),dp(7)],spacing=dp(10),size_hint_y=None,height=dp(76))
        thumb=Surface(color=PANEL2,radius=50,size_hint=(None,None),size=(dp(58),dp(58)),padding=dp(1))
        photo=CircularAsyncImage(source='',allow_stretch=True,keep_ratio=False); thumb.add_widget(photo); row.add_widget(thumb)
        info=BoxLayout(orientation='vertical',spacing=dp(2)); info.add_widget(Txt(name,size=13,bold=True)); info.add_widget(Txt(subtitle,size=10,color=MUTED)); row.add_widget(info)
        active=name in selected
        row.add_widget(Action('AGREGADO' if active else 'AÑADIR',lambda n=name:self.add_artist(n),height=dp(36),fill=PURPLE_DARK if active else PANEL2,size_hint_x=None,width=dp(92)))
        if not hasattr(self,'_artist_art_requested'): self._artist_art_requested=set()
        if name not in self._artist_art_requested:
            self._artist_art_requested.add(name)
            def worker():
                try: artwork=api_artist_artwork(name)
                except Exception: artwork=''
                def apply(_dt):
                    if artwork: photo.source=artwork; photo.reload()
                Clock.schedule_once(apply,0)
            submit_worker(worker)
        parent.add_widget(row)

    def add_artist(self,name):
        artists=self.app.data.setdefault('selected_artists',[])
        if name not in artists and len(artists)<5: artists.append(name)
        elif name not in artists: self.app.notify('Ya elegiste 5 artistas. Puedes quitar uno para cambiarlo.'); return
        save_data(self.app.data); self.refresh()
        if len(artists)>=5: self.app.notify('¡Para ti está activado! Tus recomendaciones ya pueden personalizarse.')

    def remove_artist(self,name):
        self.app.data['selected_artists']=[x for x in self.app.data.get('selected_artists',[]) if x!=name]
        save_data(self.app.data); self.refresh()

    def render_for_you(self):
        recent=self.app.data.get('recent',[])[:12]
        if recent: self.horizontal_section('Seguir escuchando',recent,self._open_track,tile_width=dp(155),image_size=dp(145),show_artist=True)
        else: self._empty_card('Seguir escuchando','Cuando reproduzcas música, aparecerá aquí.')
        self.section('Top global · Álbumes destacados')
        self.top_container=BoxLayout(orientation='vertical',size_hint_y=None,height=dp(208))
        self.content.add_widget(self.top_container)
        if self.top_albums: self._album_carousel(self.top_container,self.top_albums[:20],height=dp(205))
        else:
            self.top_container.add_widget(Txt('Cargando álbumes populares…',size=12,color=MUTED,size_hint_y=None,height=dp(32)))
            if not self.top_loading: self._load_top_albums()
        self.section('Mix diario')
        mixes=self._ranked_mixes(recent)
        self.horizontal_section('',mixes,lambda x:self._go_search(x[2]),tile_width=dp(185),custom=True,mix_tiles=True)
        self.section('Estaciones para ti')
        artists=self.app.data.get('selected_artists',[])
        stations=[(f'Radio de {a}','Basada en tus artistas favoritos',a) for a in artists[:4]] or [('Radio urbana','Descubre sonidos urbanos','música urbana'),('Radio chill','Música para relajarte','chill')]
        self.horizontal_section('',stations,lambda x:self._go_search(x[2]),tile_width=dp(185),custom=True)
        self.section('Recomendaciones para ti')
        favs=self.app.data.get('favorites',[]); recs=favs[:8] or recent[:8] or getattr(self,'personalized_tracks',[])
        self.recommendation_box=BoxLayout(orientation='vertical',size_hint_y=None,height=dp(205))
        self.content.add_widget(self.recommendation_box)
        if recs: self._render_recommendations(recs)
        elif self.app.data.get('selected_artists'):
            self.recommendation_box.add_widget(Txt('Preparando recomendaciones según tus artistas…',size=12,color=MUTED,size_hint_y=None,height=dp(32)))
            self._load_artist_recommendations()
        else: self.recommendation_box.add_widget(Txt('Busca música y guarda tus favoritas para recibir recomendaciones.',size=12,color=MUTED,size_hint_y=None,height=dp(40)))
        self.section('Artistas sugeridos')
        suggested=artists or ['Bad Bunny','Feid','Trueno','Nicki Nicole']
        self.horizontal_section('',suggested,lambda a:self._go_search(a),tile_width=dp(120),image_size=dp(104),artist_tiles=True)
        self.section('Novedades')
        self._render_releases()
        self.section('Listas recomendadas')
        for name,tracks in list(self.app.data.get('playlists',{}).items())[:5]:
            self.card(name,f'{len(tracks)} canciones · Tu biblioteca',lambda:self.app.navigate('Música'))

    def _render_recommendations(self,tracks):
        self.recommendation_box.clear_widgets()
        scroll=ScrollView(do_scroll_x=True,do_scroll_y=False,bar_width=0,size_hint=(1,None),height=dp(200))
        row=BoxLayout(orientation='horizontal',size_hint=(None,1),spacing=dp(12)); row.bind(minimum_width=row.setter('width'))
        for track in tracks[:12]:
            tile=BoxLayout(orientation='vertical',size_hint=(None,1),width=dp(145),spacing=dp(4))
            if track.get('artwork'): tile.add_widget(AsyncImage(source=track['artwork'],size_hint=(1,None),height=dp(140)))
            tile.add_widget(Txt(track.get('title',''),size=11,bold=True,size_hint_y=None,height=dp(23)))
            tile.add_widget(Txt(track.get('artist',''),size=10,color=MUTED,size_hint_y=None,height=dp(20)))
            tile.bind(on_touch_down=lambda w,t,tr=track:self._open_track(tr) if w.collide_point(*t.pos) else None)
            row.add_widget(tile)
        scroll.add_widget(row); self.recommendation_box.add_widget(scroll)
    def _load_artist_recommendations(self):
        if self.recommendations_loading: return
        self.recommendations_loading=True
        artists=list(self.app.data.get('selected_artists',[]))
        def worker():
            found=[]; seen=set()
            for artist in artists[:3]:
                try: tracks=api_search(artist,limit=8)
                except Exception: tracks=[]
                for track in tracks:
                    if track.get('id') not in seen: seen.add(track.get('id')); found.append(track)
            def done(_dt):
                self.recommendations_loading=False
                self.personalized_tracks=found
                if self.manager and self.manager.current==self.name and self.app.data.get('home_mode')=='Para ti' and hasattr(self,'recommendation_box'):
                    if found: self._render_recommendations(found)
                    else: self.recommendation_box.clear_widgets(); self.recommendation_box.add_widget(Txt('No pudimos cargar recomendaciones. Comprueba tu conexión.',size=12,color=MUTED,size_hint_y=None,height=dp(38)))
            Clock.schedule_once(done,0)
        submit_worker(worker)

    def _ranked_mixes(self,recent):
        counts=dict(self.app.data.get('artist_play_counts',{}))
        if not counts:
            for track in recent:
                artist=track.get('artist','').strip()
                if artist: counts[artist]=counts.get(artist,0)+1
        for t in self.app.data.get('favorites',[]):
            artist=t.get('artist','').strip()
            if artist: counts[artist]=counts.get(artist,0)+1
        preferred=self.app.data.get('selected_artists',[])
        ranked=sorted(counts,key=counts.get,reverse=True)
        ordered=[]
        for a in ranked+preferred:
            if a not in ordered: ordered.append(a)
        if not ordered: ordered=['Música urbana','Pop latino','Chill']
        mixes=[(f'Mix de {a}','Personalizado según tu actividad',a) for a in ordered[:6]]
        mixes.append(('Descubrimientos','Artistas y canciones nuevas',ordered[0]))
        return mixes

    def render_trends(self):
        self.section('Lo más escuchado')
        self.trends_box=GridLayout(cols=1,spacing=dp(7),size_hint_y=None); self.trends_box.bind(minimum_height=self.trends_box.setter('height'))
        self.content.add_widget(self.trends_box)
        if self.top_songs: self._show_top_songs()
        else:
            self.trends_box.add_widget(Txt('Cargando ranking global…',size=12,color=MUTED,size_hint_y=None,height=dp(34)))
            self._load_trends()
        self.section('Artistas que marcan tendencia')
        monthly=self.app.data.get('selected_artists',[]) or ['Bad Bunny','Feid','Trueno','Nicki Nicole']
        self.horizontal_section('',monthly,lambda a:self._go_search(a),tile_width=dp(112),image_size=dp(96),artist_tiles=True)
        self.section('Novedades musicales')
        self._render_releases()

    def _load_trends(self):
        def worker():
            try: songs=api_top_songs(50)
            except Exception: songs=[]
            Clock.schedule_once(lambda _dt:self._set_trends(songs),0)
        submit_worker(worker)

    def _set_trends(self,songs):
        self.top_songs=songs
        if hasattr(self,'trends_box') and self.app.data.get('home_mode')=='Tendencias': self._show_top_songs()

    def _show_top_songs(self):
        self.trends_box.clear_widgets()
        if not self.top_songs:
            self.trends_box.add_widget(Txt('No se pudo cargar el ranking. Comprueba internet.',size=12,color=MUTED,size_hint_y=None,height=dp(40)))
            self.trends_box.add_widget(Action('REINTENTAR',self._load_trends,height=38)); return
        for i,t in enumerate(self.top_songs[:20],1):
            row=Surface(color=PANEL,radius=12,padding=dp(8),spacing=dp(9),size_hint_y=None,height=dp(64))
            row.add_widget(Txt(str(i),size=15,bold=True,color=PURPLE,size_hint_x=None,width=dp(24)))
            if t.get('artwork'): row.add_widget(AsyncImage(source=t['artwork'],size_hint=(None,None),size=(dp(48),dp(48))))
            info=BoxLayout(orientation='vertical'); info.add_widget(Txt(t['title'],size=12,bold=True)); info.add_widget(Txt(t['artist'],size=11,color=MUTED)); row.add_widget(info)
            if t.get('preview'):
                row.add_widget(IconButton('play',lambda x=t:(self.app.play_from_list(x,self.top_songs),self.app.open_player()),size_hint_x=None,width=dp(36),color=PURPLE))
            else:
                row.add_widget(IconButton('search',lambda x=t:self._go_search(x['title']+' '+x['artist']),size_hint_x=None,width=dp(36),color=PURPLE))
            self.trends_box.add_widget(row)

    def _render_releases(self):
        self.release_container=BoxLayout(orientation='vertical',size_hint_y=None,height=dp(205))
        self.content.add_widget(self.release_container)
        if self.top_albums: self._album_carousel(self.release_container,self.top_albums[:12],height=dp(200))
        else:
            self.release_container.add_widget(Txt('Cargando novedades del catálogo…',size=12,color=MUTED,size_hint_y=None,height=dp(32)))
            if not self.top_loading: self._load_top_albums()

    def _load_top_albums(self):
        self.top_loading=True
        def worker():
            try: albums=api_top_albums(20)
            except Exception: albums=[]
            def done(_dt):
                self.top_loading=False
                if albums:
                    self.top_albums=albums
                    if self.manager and self.manager.current==self.name:
                        if self.app.data.get('home_mode')=='Para ti' and hasattr(self,'top_container'):
                            self.top_container.clear_widgets(); self._album_carousel(self.top_container,albums[:20],height=dp(205))
                        if self.app.data.get('home_mode')=='Tendencias' and hasattr(self,'release_container'):
                            self.release_container.clear_widgets(); self._album_carousel(self.release_container,albums[:12],height=dp(200))
                elif self.manager and self.manager.current==self.name:
                    target=getattr(self,'top_container',None) if self.app.data.get('home_mode')=='Para ti' else getattr(self,'release_container',None)
                    if target is not None:
                        target.clear_widgets(); target.add_widget(Txt('No se pudieron cargar los álbumes. Comprueba tu conexión.',size=12,color=MUTED,size_hint_y=None,height=dp(42)))
            Clock.schedule_once(done,0)
        submit_worker(worker)

    def _album_carousel(self,parent,albums,height=None):
        scroll=ScrollView(do_scroll_x=True,do_scroll_y=False,bar_width=0,size_hint=(1,None),height=height or dp(210))
        row=BoxLayout(orientation='horizontal',size_hint=(None,1),spacing=dp(12)); row.bind(minimum_width=row.setter('width'))
        for i,a in enumerate(albums,1):
            tile=BoxLayout(orientation='vertical',size_hint=(None,1),width=dp(140),spacing=dp(4))
            tile.add_widget(AsyncImage(source=a.get('artwork',''),size_hint=(1,None),height=dp(140)))
            tile.add_widget(Txt(f'{i}. {a.get("title","Álbum")}',size=11,bold=True,size_hint_y=None,height=dp(25)))
            tile.add_widget(Txt(a.get('artist',''),size=10,color=MUTED,size_hint_y=None,height=dp(20)))
            tile.bind(on_touch_down=lambda w,t,a=a:self._go_search(a['artist']+' '+a['title']) if w.collide_point(*t.pos) else None)
            row.add_widget(tile)
        scroll.add_widget(row); parent.add_widget(scroll)

    def _load_artist_photo(self,name,photo):
        if not hasattr(self,'_artist_photo_cache'): self._artist_photo_cache=set()
        if name in self._artist_photo_cache: return
        self._artist_photo_cache.add(name)
        def worker():
            try: artwork=api_artist_artwork(name)
            except Exception: artwork=''
            if artwork: Clock.schedule_once(lambda _dt:(setattr(photo,'source',artwork),photo.reload()),0)
        submit_worker(worker)

    def horizontal_section(self,title,items,callback,tile_width=None,image_size=None,show_artist=False,custom=False,artist_tiles=False,mix_tiles=False):
        if title.strip(): self.section(title)
        height=dp(202 if (image_size and image_size>0) or mix_tiles else 120)
        scroll=ScrollView(do_scroll_x=True,do_scroll_y=False,bar_width=0,size_hint=(1,None),height=height)
        row=BoxLayout(orientation='horizontal',size_hint=(None,1),spacing=dp(12)); row.bind(minimum_width=row.setter('width'))
        for item in items:
            tile=BoxLayout(orientation='vertical',size_hint=(None,1),width=tile_width or dp(150),spacing=dp(4))
            if artist_tiles:
                avatar=Surface(color=PANEL2,radius=100,size_hint=(None,None),size=(image_size or dp(100),image_size or dp(100)),pos_hint={'center_x':.5})
                avatar.add_widget(CircularAsyncImage(source='',allow_stretch=True,keep_ratio=False)); tile.add_widget(avatar)
                photo=avatar.children[0]
                self._load_artist_photo(item,photo)
                tile.add_widget(Txt(item,size=12,bold=True,align='center',size_hint_y=None,height=dp(25)))
            elif mix_tiles:
                recent=self.app.data.get('recent',[]); fav=self.app.data.get('favorites',[])
                mix_artist=item[2] if len(item)>2 else ''
                cover=next((x.get('artwork') for x in recent+fav if x.get('artist')==mix_artist and x.get('artwork')), '') or next((x.get('artwork') for x in recent+fav if x.get('artwork')), '')
                artbox=Surface(color=PANEL2,radius=16,size_hint=(1,None),height=dp(138),padding=dp(2))
                if cover: artbox.add_widget(AsyncImage(source=cover))
                else: artbox.add_widget(PremiumIcon('music',color=PURPLE,size_hint=(None,None),size=(dp(42),dp(42)),pos_hint={'center_x':.5,'center_y':.5}))
                tile.add_widget(artbox); tile.add_widget(Txt(item[0],size=12,bold=True,size_hint_y=None,height=dp(23))); tile.add_widget(Txt(item[1],size=10,color=MUTED,size_hint_y=None,height=dp(20)))
            elif isinstance(item,tuple):
                card=Surface(color=PANEL,radius=16,size_hint=(1,None),height=dp(72),padding=dp(10)); card.add_widget(PremiumIcon('music',color=PURPLE,size_hint=(None,None),size=(dp(30),dp(30)),pos_hint={'center_x':.5,'center_y':.5})); tile.add_widget(card)
                tile.add_widget(Txt(item[0],size=12,bold=True,size_hint_y=None,height=dp(22))); tile.add_widget(Txt(item[1],size=10,color=MUTED,size_hint_y=None,height=dp(20)))
            else:
                if image_size and image_size>0: tile.add_widget(AsyncImage(source=item.get('artwork',''),size_hint=(1,None),height=image_size))
                tile.add_widget(Txt(item.get('title',''),size=12,bold=True,size_hint_y=None,height=dp(24)))
                if show_artist: tile.add_widget(Txt(item.get('artist',''),size=11,color=MUTED,size_hint_y=None,height=dp(20)))
            tile.bind(on_touch_down=lambda w,t,it=item:callback(it) if w.collide_point(*t.pos) else None)
            row.add_widget(tile)
        scroll.add_widget(row); self.content.add_widget(scroll)

    def _empty_card(self,title,desc): self.card(title,desc,lambda:self.app.navigate('Buscar'))
    def _open_track(self,t): self.app.play_from_list(t,self.app.data.get('recent',[])+[t]); self.app.open_player()


class DiscoverScreen(BaseScreen):
    def refresh(self):
        self.shell('Descubrir','Encuentra música, artistas y videos.')
        search=Surface(color=PANEL,radius=20,size_hint_y=None,height=dp(54),padding=[dp(12),dp(4)],spacing=dp(8)); search.orientation='horizontal'
        search.add_widget(PremiumIcon('search',color=MUTED,size_hint=(None,None),size=(dp(22),dp(22))))
        self.query=TextInput(hint_text='Buscar música',multiline=False,background_normal='',background_active='',background_color=(0,0,0,0),foreground_color=WHITE,hint_text_color=MUTED,cursor_color=PURPLE,padding=dp(10))
        self.query.bind(on_text_validate=lambda *_:self.do_search()); search.add_widget(self.query)
        search.add_widget(IconButton('search',self.do_search,color=PURPLE,size_hint_x=None,width=dp(36))); self.content.add_widget(search)
        toggle=Surface(color=PANEL,radius=22,size_hint_y=None,height=dp(52),padding=dp(4),spacing=dp(5)); toggle.orientation='horizontal'
        self.mode='Música'
        toggle.add_widget(self._mode_option('music','MÚSICA',mode='Música',active=True))
        toggle.add_widget(self._mode_option('youtube','YOUTUBE',mode='YouTube',active=False))
        self.mode_toggle=toggle; self.content.add_widget(toggle)
        self.results_box=GridLayout(cols=1,spacing=dp(7),size_hint_y=None); self.results_box.bind(minimum_height=self.results_box.setter('height')); self.content.add_widget(self.results_box)
        self.render_music_discovery()

    def _mode_option(self,icon,label,mode,active=False):
        item=Surface(color=PURPLE if active else PANEL,radius=18,size_hint_y=None,height=dp(44),padding=[dp(9),dp(4)],spacing=dp(7))
        item.add_widget(PremiumIcon(icon,color=BG if active else MUTED,size_hint=(None,None),size=(dp(22),dp(22))))
        item.add_widget(Txt(label,size=12,bold=True,color=BG if active else WHITE,align='center'))
        item.bind(on_touch_down=lambda w,t:self.set_mode(mode) if w.collide_point(*t.pos) else None)
        return item

    def set_mode(self,mode):
        self.mode=mode; self.content.clear_widgets()
        # Rebuild search and selector with current mode.
        search=Surface(color=PANEL,radius=20,size_hint_y=None,height=dp(54),padding=[dp(12),dp(4)],spacing=dp(8)); search.orientation='horizontal'
        search.add_widget(PremiumIcon('search',color=MUTED,size_hint=(None,None),size=(dp(22),dp(22))))
        self.query=TextInput(hint_text='Buscar '+('videos' if mode=='YouTube' else 'música'),multiline=False,background_normal='',background_active='',background_color=(0,0,0,0),foreground_color=WHITE,hint_text_color=MUTED,cursor_color=PURPLE,padding=dp(10))
        self.query.bind(on_text_validate=lambda *_:self.do_search()); search.add_widget(self.query); search.add_widget(IconButton('search',self.do_search,color=PURPLE,size_hint_x=None,width=dp(36))); self.content.add_widget(search)
        toggle=Surface(color=PANEL,radius=22,size_hint_y=None,height=dp(52),padding=dp(4),spacing=dp(5)); toggle.orientation='horizontal'
        toggle.add_widget(self._mode_option('music','MÚSICA',mode='Música',active=mode=='Música'))
        toggle.add_widget(self._mode_option('youtube','YOUTUBE',mode='YouTube',active=mode=='YouTube'))
        self.content.add_widget(toggle)
        self.results_box=GridLayout(cols=1,spacing=dp(7),size_hint_y=None); self.results_box.bind(minimum_height=self.results_box.setter('height')); self.content.add_widget(self.results_box)
        if mode=='Música': self.render_music_discovery()
        else: self.render_youtube_discovery()

    def render_music_discovery(self):
        self.section('Destacado · Álbumes de la semana')
        self.featured_box=BoxLayout(orientation='vertical',size_hint_y=None,height=dp(205)); self.content.add_widget(self.featured_box)
        self.featured_box.add_widget(Txt('Cargando álbumes…',size=12,color=MUTED,size_hint_y=None,height=dp(30)))
        self._load_featured_albums()
        self.section('Lo más escuchado ahora · Top 50')
        self.top_box=GridLayout(cols=1,spacing=dp(6),size_hint_y=None); self.top_box.bind(minimum_height=self.top_box.setter('height'))
        self.content.add_widget(self.top_box)
        self.top_box.add_widget(Txt('Cargando Top 50…',size=12,color=MUTED,size_hint_y=None,height=dp(32)))
        self._load_discover_top()
        self.section('Explorar por género')
        genres=['Pop','Urbano latino','Reguetón','Rock','Hip-Hop/Rap','Electrónica','Indie','Regional mexicano','R&B','Jazz']
        grid=GridLayout(cols=2,spacing=dp(8),size_hint_y=None); grid.bind(minimum_height=grid.setter('height'))
        for genre in genres:
            grid.add_widget(Action(genre,lambda g=genre:self.open_genre(g),fill=PANEL,height=56))
        self.content.add_widget(grid)
        self.section('Artistas que sigues')
        artists=self.app.data.get('selected_artists',[])
        for a in artists[:6]: self.card(a,'Ver canciones y música relacionada',lambda x=a:self.quick_search(x))

    def open_genre(self,genre):
        self.content.clear_widgets()
        self.section(genre+' · Explorar género')
        self.content.add_widget(Txt('Artistas referentes, canciones y sonidos relacionados.',size=12,color=MUTED,size_hint_y=None,height=dp(30)))
        references={
            'Pop':['Taylor Swift','Dua Lipa','Ariana Grande','The Weeknd'],
            'Urbano latino':['Bad Bunny','Feid','Rauw Alejandro','Myke Towers'],
            'Reguetón':['Daddy Yankee','J Balvin','Karol G','Ozuna'],
            'Rock':['Queen','Imagine Dragons','Arctic Monkeys','Linkin Park'],
            'Hip-Hop/Rap':['Kendrick Lamar','Drake','Travis Scott','Eminem'],
            'Electrónica':['David Guetta','Calvin Harris','Tiësto','Skrillex'],
            'Indie':['Tame Impala','Arctic Monkeys','Lana Del Rey','The 1975'],
            'Regional mexicano':['Peso Pluma','Grupo Frontera','Carin León','Natanael Cano'],
            'R&B':['SZA','Frank Ocean','Bruno Mars','The Weeknd'],
            'Jazz':['Miles Davis','Louis Armstrong','Nina Simone','John Coltrane']}
        artists=references.get(genre,references['Pop'])
        self.section('Artistas referentes')
        self.horizontal_section('',artists,lambda a:self.quick_search(a),tile_width=dp(112),image_size=dp(92),artist_tiles=True)
        self.section('Explorar sonidos relacionados')
        related={
            'Pop':['Dance Pop','Synth-pop','Electropop'], 'Urbano latino':['Latin Trap','Dembow','Pop latino'],
            'Reguetón':['Urbano latino','Dembow','Latin Trap'], 'Hip-Hop/Rap':['Trap','Rap latino','Drill'],
            'Rock':['Alternative Rock','Indie Rock','Pop Rock'], 'Electrónica':['House','EDM','Techno'],
            'Indie':['Indie Pop','Alternative','Dream Pop'], 'Regional mexicano':['Corridos tumbados','Norteño','Banda'],
            'R&B':['Neo Soul','Soul','Contemporary R&B'], 'Jazz':['Smooth Jazz','Bebop','Soul Jazz']}
        chips=GridLayout(cols=3,spacing=dp(6),size_hint_y=None,height=dp(42))
        for related_genre in related.get(genre,['Pop','Rock','Indie']):
            chips.add_widget(Action(related_genre,lambda g=related_genre:self.open_genre(g),fill=PANEL2,height=38,font_size=dp(10)))
        self.content.add_widget(chips)
        self.section('Canciones populares de '+genre)
        box=GridLayout(cols=1,spacing=dp(7),size_hint_y=None); box.bind(minimum_height=box.setter('height')); self.content.add_widget(box)
        box.add_widget(Txt('Buscando canciones…',size=12,color=MUTED,size_hint_y=None,height=dp(30)))
        def worker():
            try: tracks=api_search(genre+' popular',limit=18)
            except Exception: tracks=[]
            def done(_dt):
                box.clear_widgets()
                if not tracks: box.add_widget(Txt('No hay resultados disponibles para este género ahora.',size=12,color=MUTED,size_hint_y=None,height=dp(40)))
                for track in tracks: self._genre_track_row(track,tracks,box)
            Clock.schedule_once(done,0)
        submit_worker(worker)
        self.content.add_widget(Action('VOLVER A DESCUBRIR',lambda:self.set_mode('Música'),fill=PANEL2,height=44))
    def _genre_track_row(self,track,tracks,parent):
        row=Surface(color=PANEL,radius=12,padding=dp(7),spacing=dp(8),size_hint_y=None,height=dp(62))
        if track.get('artwork'): row.add_widget(AsyncImage(source=track['artwork'],size_hint=(None,None),size=(dp(48),dp(48))))
        info=BoxLayout(orientation='vertical'); info.add_widget(Txt(track.get('title',''),size=12,bold=True)); info.add_widget(Txt(track.get('artist',''),size=10,color=MUTED)); row.add_widget(info)
        row.add_widget(IconButton('play',lambda t=track:self._open_genre_track(t,tracks),color=PURPLE,size_hint_x=None,width=dp(38)))
        parent.add_widget(row)
    def _open_genre_track(self,track,tracks): self.app.play_from_list(track,tracks); self.app.open_player()

    def _load_featured_albums(self):
        def worker():
            try: albums=api_top_albums(12)
            except Exception: albums=[]
            def done(_dt):
                self.featured_box.clear_widgets()
                if not albums:
                    self.featured_box.add_widget(Txt('No se pudieron cargar los álbumes destacados.',size=12,color=MUTED,size_hint_y=None,height=dp(36))); return
                scroll=ScrollView(do_scroll_x=True,do_scroll_y=False,bar_width=0,size_hint=(1,None),height=dp(200))
                row=BoxLayout(orientation='horizontal',size_hint=(None,1),spacing=dp(11)); row.bind(minimum_width=row.setter('width'))
                for album in albums:
                    tile=BoxLayout(orientation='vertical',size_hint=(None,1),width=dp(135),spacing=dp(4))
                    tile.add_widget(AsyncImage(source=album.get('artwork',''),size_hint=(1,None),height=dp(135)))
                    tile.add_widget(Txt(album.get('title','Álbum'),size=11,bold=True,size_hint_y=None,height=dp(24)))
                    tile.add_widget(Txt(album.get('artist',''),size=10,color=MUTED,size_hint_y=None,height=dp(20)))
                    tile.bind(on_touch_down=lambda w,t,a=album:self.quick_search(a['artist']+' '+a['title']) if w.collide_point(*t.pos) else None)
                    row.add_widget(tile)
                scroll.add_widget(row); self.featured_box.add_widget(scroll)
            Clock.schedule_once(done,0)
        submit_worker(worker)

    def _load_discover_top(self):
        def worker():
            try: songs=api_top_songs(50)
            except Exception: songs=[]
            Clock.schedule_once(lambda _dt:self._show_discover_top(songs),0)
        submit_worker(worker)
    def _show_discover_top(self,songs):
        self.top_box.clear_widgets()
        if not songs:
            self.top_box.add_widget(Txt('No se pudo cargar el Top 50. Revisa tu conexión.',size=12,color=MUTED,size_hint_y=None,height=dp(38)))
            self.top_box.add_widget(Action('REINTENTAR',self._load_discover_top,height=38)); return
        # Render por pequeños lotes: evita congelar un frame al construir 50 filas juntas.
        if getattr(self, '_top_render_event', None):
            self._top_render_event.cancel()
        self._top_render_items = list(enumerate(songs[:50], 1))
        self._top_render_index = 0
        def render_batch(_dt):
            end = min(self._top_render_index + 8, len(self._top_render_items))
            for i, track in self._top_render_items[self._top_render_index:end]:
                row=Surface(color=PANEL,radius=11,padding=dp(7),spacing=dp(8),size_hint_y=None,height=dp(58))
                row.add_widget(Txt(str(i),size=13,bold=True,color=PURPLE,size_hint_x=None,width=dp(22)))
                if track.get('artwork'): row.add_widget(AsyncImage(source=track['artwork'],size_hint=(None,None),size=(dp(44),dp(44))))
                info=BoxLayout(orientation='vertical'); info.add_widget(Txt(track['title'],size=12,bold=True)); info.add_widget(Txt(track['artist'],size=10,color=MUTED)); row.add_widget(info)
                if track.get('preview'):
                    row.add_widget(IconButton('play',lambda t=track:(self.app.play_from_list(t,songs),self.app.open_player()),color=PURPLE,size_hint_x=None,width=dp(34)))
                else:
                    row.add_widget(IconButton('search',lambda t=track:self.quick_search(t['title']+' '+t['artist']),color=PURPLE,size_hint_x=None,width=dp(34)))
                self.top_box.add_widget(row)
            self._top_render_index = end
            if end >= len(self._top_render_items):
                self._top_render_event = None
                return False
            return True
        self._top_render_event = Clock.schedule_interval(render_batch, .016)

    def render_youtube_discovery(self):
        self.section('Videos musicales destacados')
        self.card('Explorar tendencias en YouTube','Abrir resultados actuales de videos musicales.',lambda:webbrowser.open('https://www.youtube.com/feed/trending'))
        self.section('Novedades de tus artistas')
        artists=self.app.data.get('selected_artists',[]) or ['Bad Bunny','Feid','Trueno']
        for artist in artists[:8]:
            self.card(artist,'Buscar videos musicales recientes',lambda a=artist:webbrowser.open('https://www.youtube.com/results?search_query='+__import__('urllib.parse').parse.quote(a+' official music video')))
        self.section('Buscar videos')
        self.card('Abrir YouTube','La reproducción de videos se realiza en YouTube o en el navegador.',lambda:webbrowser.open('https://www.youtube.com'))

    def quick_search(self,term): self.query.text=term; self.do_search()
    def do_search(self):
        term=self.query.text.strip()
        if not term: self.app.notify('Escribe una búsqueda.'); return
        if self.mode=='YouTube':
            url='https://www.youtube.com/results?search_query='+__import__('urllib.parse').parse.quote(term+' music')
            webbrowser.open(url); self.app.notify('Abriendo resultados de YouTube.'); return
        self.results_box.clear_widgets(); self.results_box.add_widget(Txt('Buscando…',color=MUTED,size_hint_y=None,height=dp(38)))
        def done(results,error):
            self.results_box.clear_widgets()
            if error: self.results_box.add_widget(Txt('No se pudo conectar. Revisa tu internet.',color=MUTED,size_hint_y=None,height=dp(45))); return
            if not results: self.results_box.add_widget(Txt('No hay previews disponibles para esta búsqueda.',color=MUTED,size_hint_y=None,height=dp(45))); return
            self.app.track_cache=results
            for t in results: self.add_result(t)
        self.app.search(term,done)
    def add_result(self,t):
        row=Surface(color=PANEL,radius=12,padding=dp(8),spacing=dp(8),size_hint_y=None,height=dp(66))
        if t.get('artwork'): row.add_widget(AsyncImage(source=t['artwork'],size_hint=(None,None),size=(dp(50),dp(50))))
        info=BoxLayout(orientation='vertical'); info.add_widget(Txt(t['title'],size=13,bold=True)); info.add_widget(Txt(t['artist'],size=11,color=MUTED)); row.add_widget(info)
        row.add_widget(IconButton('play',lambda:self.play_track(t),color=WHITE,size_hint_x=None,width=dp(42)))
        row.add_widget(IconButton('heart_filled' if self.app.is_favorite(t) else 'heart',lambda:self.app.toggle_favorite(t),color=PURPLE if self.app.is_favorite(t) else WHITE,size_hint_x=None,width=dp(36)))
        row.bind(on_touch_down=lambda _w,touch:self.open_result(t) if row.collide_point(*touch.pos) and touch.x<row.right-dp(90) else None)
        self.results_box.add_widget(row)
    def open_result(self,t): self.app.play_from_list(t,self.app.track_cache); self.app.open_player()


class LibraryScreen(BaseScreen):
    def refresh(self):
        self.shell('Música','Tu biblioteca personal')
        self.section('Tu colección')
        self.card('Canciones que te gustan',f"CANCIONES · {len(self.app.data['favorites'])}",lambda:self._open_group('Canciones que te gustan',self.app.data.get('favorites',[])))
        self.section('Escuchado recientemente')
        for t in self.app.data['recent'][:8]: self.track_row(t)
        self.section('Música del dispositivo')
        local_files=[]
        for path in sorted(LOCAL_MUSIC.iterdir()):
            if path.is_file() and path.suffix.lower() in ('.mp3','.wav','.ogg','.m4a'):
                candidates=local_candidates(path); artist,title=candidates[0] if candidates else ('',path.stem)
                local_files.append({'id':'local-'+path.name,'title':title or path.stem,'artist':artist or 'Archivo local','path':str(path),'source':'local'})
        if local_files:
            for track in local_files: self.track_row(track)
        else: self.card('Sin archivos locales','Importa canciones desde tu perfil.')
        self.section('Carpetas de tu biblioteca')
        self.card('Álbumes', 'Agrupados desde tus canciones guardadas', self.open_album_folder)
        self.card('Artistas', 'Tu colección organizada por artista', self.open_artist_folder)
        self.section('Listas de reproducción')
        for name,tracks in self.app.data['playlists'].items():
            self.card(name,f'LISTA DE REPRODUCCIÓN · PISTAS: {len(tracks)}',lambda n=name:self.open_playlist(n))
        self.content.add_widget(Action('+  CREAR LISTA DE REPRODUCCIÓN',self.create_playlist,fill=SOFT,color=PURPLE,height=52))
        self.section('Canciones favoritas')
        for t in self.app.data['favorites']: self.track_row(t)
    def _library_tracks(self):
        unique={}
        for track in self.app.data.get('favorites',[])+self.app.data.get('recent',[]): unique[str(track.get('id'))]=track
        for tracks in self.app.data.get('playlists',{}).values():
            for track in tracks: unique[str(track.get('id'))]=track
        return list(unique.values())
    def _open_group(self,title,tracks):
        box=BoxLayout(orientation='vertical',padding=dp(10),spacing=dp(6))
        scroll=ScrollView(); rows=GridLayout(cols=1,spacing=dp(6),size_hint_y=None); rows.bind(minimum_height=rows.setter('height'))
        for track in tracks:
            row=Surface(color=PANEL,radius=10,padding=dp(7),spacing=dp(7),size_hint_y=None,height=dp(58))
            if track.get('artwork'): row.add_widget(AsyncImage(source=track['artwork'],size_hint=(None,None),size=(dp(44),dp(44))))
            info=BoxLayout(orientation='vertical'); info.add_widget(Txt(track.get('title',''),size=12,bold=True)); info.add_widget(Txt(track.get('artist',''),size=10,color=MUTED)); row.add_widget(info)
            row.add_widget(IconButton('play',lambda t=track:self._play_library_track(t),color=PURPLE,size_hint_x=None,width=dp(40)))
            rows.add_widget(row)
        if not tracks: rows.add_widget(Txt('Todavía no hay elementos guardados aquí.',size=12,color=MUTED,size_hint_y=None,height=dp(45)))
        scroll.add_widget(rows); box.add_widget(scroll)
        pop=Popup(title=title,content=box,size_hint=(.94,.78)); pop.open()
    def _play_library_track(self,track):
        tracks=self._library_tracks(); self.app.play_from_list(track,tracks); self.app.open_player()
    def _open_group_index(self,title,groups):
        box=BoxLayout(orientation='vertical',padding=dp(10),spacing=dp(6)); scroll=ScrollView()
        rows=GridLayout(cols=1,spacing=dp(6),size_hint_y=None); rows.bind(minimum_height=rows.setter('height'))
        for name,tracks in sorted(groups.items()):
            sample=tracks[0]; row=Surface(color=PANEL,radius=11,padding=dp(7),spacing=dp(8),size_hint_y=None,height=dp(58))
            if sample.get('artwork'): row.add_widget(AsyncImage(source=sample['artwork'],size_hint=(None,None),size=(dp(44),dp(44))))
            info=BoxLayout(orientation='vertical'); info.add_widget(Txt(name,size=12,bold=True)); info.add_widget(Txt(f'{len(tracks)} canción(es)',size=10,color=MUTED)); row.add_widget(info)
            row.bind(on_touch_down=lambda w,t,n=name,items=tracks:self._open_group(n,items) if w.collide_point(*t.pos) else None)
            rows.add_widget(row)
        if not groups: rows.add_widget(Txt('Todavía no hay elementos guardados aquí.',size=12,color=MUTED,size_hint_y=None,height=dp(42)))
        scroll.add_widget(rows); box.add_widget(scroll); pop=Popup(title=title,content=box,size_hint=(.92,.78)); pop.open()
    def open_album_folder(self):
        groups={}
        for track in self._library_tracks(): groups.setdefault(track.get('album') or 'Sin álbum',[]).append(track)
        self._open_group_index('Álbumes guardados',groups)
    def open_artist_folder(self):
        groups={}
        for track in self._library_tracks(): groups.setdefault(track.get('artist') or 'Artista desconocido',[]).append(track)
        self._open_group_index('Artistas guardados',groups)

    def create_playlist(self):
        box=BoxLayout(orientation='vertical',padding=dp(12),spacing=dp(10)); field=TextInput(hint_text='Nombre de la lista',multiline=False,size_hint_y=None,height=dp(48))
        box.add_widget(field); box.add_widget(Action('CREAR',lambda:self._save_playlist(field.text,popup),height=48))
        popup=Popup(title='Nueva playlist',content=box,size_hint=(.85,None),height=dp(190)); popup.open()
    def _save_playlist(self,name,popup):
        name=name.strip()
        if name and name not in self.app.data['playlists']:
            self.app.data['playlists'][name]=[]; save_data(self.app.data); popup.dismiss(); self.refresh()
        else: self.app.notify('Escribe un nombre nuevo para la lista.')
    def open_playlist(self,name):
        tracks=self.app.data['playlists'].get(name,[])
        box=BoxLayout(orientation='vertical',padding=dp(10),spacing=dp(7))
        pop=Popup(title=f'{name} · {len(tracks)} canciones',content=box,size_hint=(.92,.75))
        if not tracks: box.add_widget(Txt('Esta lista todavía está vacía.',color=MUTED))
        for track in tracks:
            row=BoxLayout(size_hint_y=None,height=dp(52),spacing=dp(5))
            info=BoxLayout(orientation='vertical'); info.add_widget(Txt(track.get('title',''),size=12,bold=True)); info.add_widget(Txt(track.get('artist',''),size=10,color=MUTED)); row.add_widget(info)
            row.add_widget(IconButton('prev',self.app.previous_track,color=WHITE,size_hint_x=None,width=dp(40),size_hint_y=None,height=dp(42)))
            row.add_widget(IconButton('play',lambda:(self.app.play_from_list(track,tracks),self.app.open_player()),color=WHITE,size_hint_x=None,width=dp(45),size_hint_y=None,height=dp(42)))
            row.add_widget(IconButton('next',self.app.next_track,color=WHITE,size_hint_x=None,width=dp(40),size_hint_y=None,height=dp(42)))
            def remove(t=track):
                self.app.data['playlists'][name]=[x for x in self.app.data['playlists'][name] if x.get('id')!=t.get('id')]
                save_data(self.app.data); pop.dismiss(); self.open_playlist(name); self.refresh()
            row.add_widget(Action('ELIMINAR',remove,height=42,fill=PANEL2,size_hint_x=None,width=dp(76)))
            box.add_widget(row)
        box.add_widget(Action('CERRAR',pop.dismiss,height=44)); pop.open()


class ProfileScreen(BaseScreen):
    def refresh(self):
        self.shell('Perfil','Personaliza tu espacio en Music Box')
        user=(self.app.data.get('user') if self.app.logged_in else None) or self.app.data.get('guest_profile') or {'name':'Invitado','email':'Dispositivo'}
        avatar_path=user.get('avatar')
        avatar=AvatarCircle(source=avatar_path if (avatar_path and Path(avatar_path).is_file()) else '',
                            initial=user.get('name','I'),size_hint=(None,None),size=(dp(126),dp(126)))
        avatar_holder=AnchorLayout(anchor_x='center',anchor_y='center',size_hint_y=None,height=dp(142))
        avatar_holder.add_widget(avatar)
        self.content.add_widget(avatar_holder)
        self.content.add_widget(Txt(user.get('name','Invitado'),size=25,bold=True,align='center',size_hint_y=None,height=dp(38)))
        self.content.add_widget(Txt(user.get('email','Dispositivo'),size=13,color=MUTED,align='center',size_hint_y=None,height=dp(24)))
        actions=BoxLayout(size_hint_y=None,height=dp(48),spacing=dp(8))
        actions.add_widget(Action('EDITAR PERFIL',self.edit_profile,height=46))
        actions.add_widget(Action('FOTO / CÁMARA',self.photo_options,fill=PANEL2,height=46))
        self.content.add_widget(actions)
        self.content.add_widget(Action('ABRIR CARPETA DE IMÁGENES',lambda:self.choose_photo(str(PROFILE_IMAGES)),fill=SOFT,height=dp(44)))
        self.section('Tu actividad')
        stats=BoxLayout(size_hint_y=None,height=dp(88),spacing=dp(8))
        for value,label in [(len(self.app.data['playlists']),'Listas'),(len(self.app.data['favorites']),'Me gusta'),(len(self.app.data['recent']),'Reproducciones')]:
            tile=Surface(color=PANEL,radius=15,orientation='vertical',padding=dp(8),spacing=dp(2)); tile.add_widget(Txt(str(value),size=23,bold=True,align='center')); tile.add_widget(Txt(label,size=11,color=MUTED,align='center')); stats.add_widget(tile)
        self.content.add_widget(stats)
        self.section('Apariencia')
        self.card('Tema y colores',theme_label(self.app.data.get('theme'))+'  ·  Cambia el color de toda la aplicación',self.theme_dialog)
        self.section('Cuenta y ajustes')
        self.card('Cuenta y seguridad','Inicio de sesión y datos de tu cuenta',self.account_dialog)
        self.card('Preferencias de reproducción','Calidad de audio, reproducción y biblioteca',self.settings_dialog)
        self.card('Privacidad','Datos guardados en este dispositivo',lambda:self.app.notify('Tu biblioteca se guarda localmente en este dispositivo.'))
        self.content.add_widget(Action('IMPORTAR MÚSICA LOCAL',self.import_music,fill=PANEL2,height=50))
        if self.app.logged_in: self.content.add_widget(Action('CERRAR SESIÓN',self.logout,fill=PANEL2,height=46))
        self.card('Idioma',self.app.data.get('language','Español'),self.language_dialog)
        self.content.add_widget(Action('TÉRMINOS DE SERVICIO',self.terms_dialog,fill=PANEL2,height=46))
        self.content.add_widget(Action('ACERCA DE MUSIC BOX',lambda:self.about_dialog(),fill=PANEL2,height=46))
    def theme_dialog(self):
        current=theme_label(self.app.data.get('theme'))
        box=BoxLayout(orientation='vertical',padding=dp(12),spacing=dp(10))
        pop=Popup(title='Apariencia',content=box,size_hint=(.94,None),height=dp(470))
        box.add_widget(Txt('Elige el color de la aplicación. Se guarda y se aplica a todas las pantallas.',size=12,color=MUTED,size_hint_y=None,height=dp(36)))
        grid=GridLayout(cols=3,spacing=dp(8),size_hint_y=None); grid.bind(minimum_height=grid.setter('height'))
        for name in THEME_NAMES:
            palette=resolve_theme({'name':name})
            grid.add_widget(Action(('• ' if name==current else '')+name,lambda n=name:(pop.dismiss(),self.app.set_theme({'name':n})),
                fill=palette['panel2'],color=palette['accent'],height=54))
        scroll=ScrollView(do_scroll_x=False,bar_width=dp(2)); scroll.add_widget(grid); box.add_widget(scroll)
        box.add_widget(Action('ELEGIR MI PROPIO COLOR',lambda:(pop.dismiss(),self.custom_theme_dialog()),fill=SOFT,color=PURPLE,height=50))
        box.add_widget(Action('CERRAR',pop.dismiss,fill=PANEL2,height=44)); pop.open()
    def custom_theme_dialog(self):
        theme=self.app.data.get('theme') or {}
        custom=theme.get('name')==CUSTOM_NAME
        try: hue=float(theme.get('hue',.6)) if custom else .6; level=float(theme.get('level',DEFAULT_LEVEL)) if custom else DEFAULT_LEVEL
        except (TypeError,ValueError): hue,level=.6,DEFAULT_LEVEL
        box=BoxLayout(orientation='vertical',padding=dp(14),spacing=dp(8))
        pop=Popup(title='Tu propio color',content=box,size_hint=(.94,None),height=dp(470))
        box.add_widget(Txt('Color',size=13,bold=True,size_hint_y=None,height=dp(24)))
        bar=HueBar(hue=hue,size_hint_y=None,height=dp(38)); box.add_widget(bar)
        box.add_widget(Txt('Intensidad del fondo',size=13,bold=True,size_hint_y=None,height=dp(28)))
        slider=Slider(min=0,max=1,value=level,size_hint_y=None,height=dp(36),value_track=True,value_track_color=PURPLE); box.add_widget(slider)
        preview=Surface(color=BG,radius=16,padding=dp(10),size_hint_y=None,height=dp(112))
        card=Surface(color=PANEL2,radius=12,orientation='vertical',padding=dp(10),spacing=dp(2))
        title=Txt('Music Box',size=17,bold=True,color=PURPLE); sub=Txt('Así se verán tu fondo y tus tarjetas',size=12,color=MUTED)
        card.add_widget(title); card.add_widget(sub); preview.add_widget(card); box.add_widget(preview)
        def update(*_):
            palette=build_palette(bar.hue,slider.value)
            preview._c.rgba=palette['bg']; card._c.rgba=palette['panel2']; title.color=palette['accent']; sub.color=palette['muted']
        bar.on_change=update; slider.bind(value=update); update()
        box.add_widget(Txt('El texto siempre se ajusta para que se lea bien con el color que elijas.',size=11,color=MUTED,size_hint_y=None,height=dp(32)))
        row=BoxLayout(size_hint_y=None,height=dp(48),spacing=dp(8))
        row.add_widget(Action('CANCELAR',pop.dismiss,fill=PANEL2,height=46))
        row.add_widget(Action('APLICAR',lambda:(pop.dismiss(),self.app.set_theme({'name':CUSTOM_NAME,'hue':round(bar.hue,4),'level':round(slider.value,3)})),height=46))
        box.add_widget(row); pop.open()
    def language_dialog(self):
        box=BoxLayout(orientation='vertical',padding=dp(12),spacing=dp(8)); pop=Popup(title='Idioma',content=box,size_hint=(.82,None),height=dp(190))
        for lang in ('Español','English'):
            box.add_widget(Action(lang,lambda value=lang:self._set_language(value,pop),height=44))
        pop.open()
    def _set_language(self,value,pop):
        self.app.data['language']=value; save_data(self.app.data); pop.dismiss(); self.refresh(); self.app.notify('Preferencia de idioma guardada. La traducción completa se incorporará en una actualización posterior.')
    def about_dialog(self):
        box=BoxLayout(orientation='vertical',padding=dp(14),spacing=dp(8)); box.add_widget(Txt('Music Box\nTu música, tu espacio.\nVersión 2.5.1 · Python + Kivy',size=15,align='center'))
        pop=Popup(title='Acerca de Music Box',content=box,size_hint=(.85,None),height=dp(190)); box.add_widget(Action('CERRAR',pop.dismiss,height=42)); pop.open()
    def terms_dialog(self):
        box=BoxLayout(orientation='vertical',padding=dp(12),spacing=dp(8)); box.add_widget(Txt('Music Box guarda localmente tus preferencias, listas, favoritos y actividad. Las búsquedas y previews musicales se consultan mediante servicios de terceros (iTunes/Apple). Los videos se abren en YouTube y están sujetos a sus condiciones. La disponibilidad de contenido depende de cada proveedor.',size=13,color=MUTED))
        pop=Popup(title='Términos de servicio',content=box,size_hint=(.9,None),height=dp(280)); box.add_widget(Action('ENTENDIDO',pop.dismiss,height=44)); pop.open()
    def edit_profile(self):
        user=(self.app.data.get('user') if self.app.logged_in else None) or self.app.data.get('guest_profile') or {'name':'Invitado','email':'Dispositivo'}
        box=BoxLayout(orientation='vertical',padding=dp(14),spacing=dp(9))
        name=TextInput(text=user.get('name',''),hint_text='Nombre visible',multiline=False,size_hint_y=None,height=dp(46))
        email=TextInput(text=user.get('email',''),hint_text='Correo electrónico',multiline=False,size_hint_y=None,height=dp(46))
        box.add_widget(name); box.add_widget(email)
        pop=Popup(title='Editar perfil',content=box,size_hint=(.88,None),height=dp(245))
        def save():
            current=(self.app.data.get('user') if self.app.logged_in else None) or self.app.data.get('guest_profile') or {}
            current['name']=name.text.strip() or 'Invitado'; current['email']=email.text.strip() or 'Dispositivo'
            if self.app.logged_in: self.app.data['user']=current
            else: self.app.data['guest_profile']=current
            save_data(self.app.data); pop.dismiss(); self.refresh(); self.app.notify('Perfil actualizado.')
        box.add_widget(Action('GUARDAR CAMBIOS',save,height=46)); pop.open()
    def photo_options(self):
        box=BoxLayout(orientation='vertical',padding=dp(12),spacing=dp(9))
        pop=Popup(title='Foto de perfil',content=box,size_hint=(.84,None),height=dp(205))
        box.add_widget(Action('ELEGIR DE LA GALERÍA',lambda:(pop.dismiss(),self.choose_photo()),height=48))
        box.add_widget(Action('TOMAR UNA FOTO',lambda:(pop.dismiss(),self.camera_photo()),fill=PANEL2,height=48))
        box.add_widget(Action('QUITAR FOTO',lambda:(pop.dismiss(),self.remove_photo()),fill=PANEL2,height=44)); pop.open()
    def choose_photo(self, start_path=None):
        try:
            from kivy.uix.filechooser import FileChooserIconView
            pictures=Path.home() / 'Pictures'
            start=Path(start_path) if start_path else (pictures if pictures.is_dir() else Path.home())
            start.mkdir(parents=True, exist_ok=True)
            chooser=FileChooserIconView(path=str(start),filters=['*.png','*.jpg','*.jpeg','*.webp'],dirselect=False)
            box=BoxLayout(orientation='vertical',spacing=dp(8)); box.add_widget(chooser)
            pop=Popup(title='Selecciona tu fotografía',content=box,size_hint=(.94,.88))
            def apply():
                if not chooser.selection: self.app.notify('Selecciona una imagen.'); return
                src=Path(chooser.selection[0]); dest=PROFILE_IMAGES / ('profile_photo'+src.suffix.lower())
                shutil.copy2(src,dest); self._set_avatar(str(dest)); pop.dismiss()
            box.add_widget(Action('USAR ESTA FOTO',apply,height=48)); pop.open()
        except Exception as exc: self.app.notify(f'No se pudo abrir la galería: {exc}')
    def camera_photo(self):
        """Abre la cámara nativa en Android y una vista previa OpenCV en escritorio."""
        if platform == 'android':
            try:
                from android.permissions import request_permissions, Permission
                request_permissions(
                    [Permission.CAMERA],
                    lambda permissions, grants: Clock.schedule_once(
                        lambda _dt: self._capture_android_photo()
                        if grants and grants[0]
                        else self.app.notify('Se necesita permiso de cámara para tomar la foto.'), 0
                    )
                )
                return
            except Exception as exc:
                self.app.notify('No se pudo solicitar el permiso de cámara: ' + str(exc))
                return
        self._open_desktop_camera()

    def _capture_android_photo(self):
        """Usa el selector/capturador nativo de Android mediante Plyer."""
        try:
            from plyer import camera as plyer_camera
            dest = PROFILE_IMAGES / f'profile_camera_{int(time.time() * 1000)}.jpg'
            def completed(_path):
                def finish(_dt):
                    if dest.is_file() and dest.stat().st_size > 0:
                        self._set_avatar(str(dest))
                    else:
                        self.app.notify('La cámara se cerró sin guardar una fotografía.')
                Clock.schedule_once(finish, 0)
            plyer_camera.take_picture(filename=str(dest), on_complete=completed)
        except Exception as exc:
            self.app.notify('No se pudo abrir la cámara de Android. Comprueba que Plyer esté instalado y que el dispositivo tenga cámara. ' + str(exc))

    def _open_desktop_camera(self):
        """Vista previa de cámara para Windows/Linux usando OpenCV opcional."""
        try:
            import cv2
        except Exception:
            self.app.notify('Falta el módulo de cámara. Ejecuta run_windows.bat para instalar las dependencias actualizadas.')
            return
        cap = None
        indices = (0, 1, 2) if platform == 'win' else (0, 1)
        for index in indices:
            try:
                candidate = cv2.VideoCapture(index, cv2.CAP_DSHOW) if platform == 'win' else cv2.VideoCapture(index)
                if candidate is not None and not candidate.isOpened() and platform == 'win':
                    candidate.release()
                    candidate = cv2.VideoCapture(index)
                if candidate is not None and candidate.isOpened():
                    cap = candidate
                    break
                if candidate is not None:
                    candidate.release()
            except Exception:
                continue
        if cap is None:
            self.app.notify('No se detectó una cámara disponible. Conéctala y cierra otras aplicaciones que la estén usando.')
            return

        preview = Image(allow_stretch=True, keep_ratio=True)
        latest = {'frame': None}
        box = BoxLayout(orientation='vertical', spacing=dp(8), padding=dp(10))
        box.add_widget(preview)
        pop = Popup(title='Tomar foto de perfil', content=box, size_hint=(.94, .86), auto_dismiss=True)
        event = {'clock': None, 'closed': False, 'texture': None}

        def release_camera(*_args):
            if event['closed']:
                return
            event['closed'] = True
            if event['clock'] is not None:
                event['clock'].cancel()
            try:
                cap.release()
            except Exception:
                pass

        def update_preview(_dt):
            if event['closed']:
                return False
            ok, frame = cap.read()
            if not ok or frame is None:
                return True
            latest['frame'] = frame
            rgb = cv2.cvtColor(cv2.flip(frame, 1), cv2.COLOR_BGR2RGB)
            h, w = rgb.shape[:2]
            from kivy.graphics.texture import Texture
            if event['texture'] is None or event['texture'].size != (w, h):
                event['texture'] = Texture.create(size=(w, h), colorfmt='rgb')
                event['texture'].flip_vertical()
                preview.texture = event['texture']
            event['texture'].blit_buffer(rgb.tobytes(), colorfmt='rgb', bufferfmt='ubyte')
            
            preview.texture = event['texture']
            preview.canvas.ask_update()

            return True

        def capture():
            frame = latest['frame']
            if frame is None:
                self.app.notify('La cámara todavía se está inicializando. Inténtalo de nuevo en un momento.')
                return
            dest = PROFILE_IMAGES / f'profile_camera_{int(time.time() * 1000)}.jpg'
            try:
                if not cv2.imwrite(str(dest), frame):
                    raise OSError('No se pudo guardar la imagen capturada.')
                release_camera()
                pop.dismiss()
                self._set_avatar(str(dest))
            except Exception as exc:
                self.app.notify('No se pudo guardar la fotografía: ' + str(exc))

        box.add_widget(Action('CAPTURAR FOTO', capture, height=dp(48)))
        pop.bind(on_dismiss=release_camera)
        event['clock'] = Clock.schedule_interval(update_preview, 1 / 30)
        pop.open()

    def _set_avatar(self, path):
        user = (
            (self.app.data.get('user') if self.app.logged_in else None)
            or self.app.data.get('guest_profile')
            or {'name': 'Invitado', 'email': 'Dispositivo'}
        )

        path = str(Path(path).resolve())
        user['avatar'] = path

        if self.app.logged_in:
            self.app.data['user'] = user
        else:
            self.app.data['guest_profile'] = user

        save_data(self.app.data)
        self.refresh()
        self.app.notify('Foto de perfil actualizada.')
    def remove_photo(self):
        user=(self.app.data.get('user') if self.app.logged_in else None) or self.app.data.get('guest_profile') or {}; user.pop('avatar',None)
        if self.app.logged_in: self.app.data['user']=user
        else: self.app.data['guest_profile']=user
        save_data(self.app.data); self.refresh(); self.app.notify('Foto de perfil eliminada.')
    def settings_dialog(self):
        box=BoxLayout(orientation='vertical',padding=dp(14),spacing=dp(10))
        box.add_widget(Txt('Las previews de iTunes duran aproximadamente 30 segundos. Los archivos locales dependen de su formato y duración.',size=13,color=MUTED))
        box.add_widget(Action('LIMPIAR CACHÉ DE AUDIO',self.clear_cache,fill=PANEL2,height=46))
        pop=Popup(title='Preferencias de reproducción',content=box,size_hint=(.88,None),height=dp(210)); box.add_widget(Action('CERRAR',pop.dismiss,height=42)); pop.open()
    def clear_cache(self):
        count=0
        for f in CACHE.iterdir():
            if f.is_file():
                try: f.unlink(); count+=1
                except OSError: pass
        self.app.notify(f'Caché limpiada: {count} archivo(s).')
    def account_dialog(self):
        existing=self.app.data.get('user')
        box=BoxLayout(orientation='vertical',padding=dp(12),spacing=dp(8))
        name=TextInput(hint_text='Nombre de usuario',multiline=False,size_hint_y=None,height=dp(42))
        email=TextInput(hint_text='Correo electrónico',multiline=False,size_hint_y=None,height=dp(42))
        password=TextInput(hint_text='Contraseña',password=True,multiline=False,size_hint_y=None,height=dp(42))
        if not existing: box.add_widget(name)
        box.add_widget(email); box.add_widget(password)
        pop=Popup(title='Iniciar sesión' if existing else 'Crear cuenta local',content=box,size_hint=(.88,None),height=dp(260 if existing else 310))
        def submit():
            if not email.text.strip() or not password.text: self.app.notify('Completa correo y contraseña.'); return
            if existing:
                salt=bytes.fromhex(existing.get('salt','')); digest=hashlib.pbkdf2_hmac('sha256',password.text.encode(),salt,180000).hex()
                if email.text.strip().lower()!=existing.get('email','').lower() or not hmac.compare_digest(digest,existing.get('password','')): self.app.notify('Correo o contraseña incorrectos.'); return
                self.app.logged_in=True; pop.dismiss(); self.refresh(); self.app.notify('Sesión iniciada.')
            else:
                if len(password.text)<6: self.app.notify('La contraseña debe tener al menos 6 caracteres.'); return
                salt=os.urandom(16); digest=hashlib.pbkdf2_hmac('sha256',password.text.encode(),salt,180000)
                self.app.data['user']={'name':name.text.strip() or email.text.split('@')[0], 'email':email.text.strip(), 'salt':salt.hex(), 'password':digest.hex()}
                self.app.logged_in=True; save_data(self.app.data); pop.dismiss(); self.refresh(); self.app.notify('Cuenta creada en este dispositivo.')
        box.add_widget(Action('INICIAR SESIÓN' if existing else 'REGISTRARME',submit,height=44)); pop.open()
    def logout(self): self.app.logged_in=False; self.refresh(); self.app.notify('Sesión cerrada. Tus datos siguen guardados en este dispositivo.')
    def import_music(self):
        try:
            from kivy.uix.filechooser import FileChooserListView
            chooser=FileChooserListView(path=str(Path.home()),filters=['*.mp3','*.wav','*.ogg','*.m4a','*.lrc'],dirselect=False,multiselect=True)
            box=BoxLayout(orientation='vertical',spacing=dp(8)); box.add_widget(chooser)
            pop=Popup(title='Selecciona canciones (y sus letras .lrc)',content=box,size_hint=(.94,.85))
            def add():
                count=0
                for src in chooser.selection:
                    src=Path(src)
                    if not src.is_file(): continue
                    shutil.copy2(src,LOCAL_MUSIC/src.name)
                    if src.suffix.lower()=='.lrc': continue
                    count+=1
                    # Si hay una letra con el mismo nombre al lado, se importa también.
                    for sibling in src.parent.iterdir():
                        if sibling.is_file() and sibling.suffix.lower()=='.lrc' and sibling.stem.lower()==src.stem.lower():
                            shutil.copy2(sibling,LOCAL_MUSIC/sibling.name)
                pop.dismiss(); self.app.notify(f'{count} canción(es) importada(s).'); self.refresh()
            box.add_widget(Action('IMPORTAR SELECCIONADOS',add,height=48)); pop.open()
        except Exception as exc: self.app.notify(f'No se pudo abrir el selector: {exc}')

class CirclePlayButton(IconButton):
    """Botón principal circular de play/pausa: círculo de acento con icono de alto contraste."""
    def __init__(self, kind='play', callback=None, **kwargs):
        kwargs.setdefault('icon_size', 34)
        super().__init__(kind, callback, color=contrast_on(PURPLE), fill=(0, 0, 0, 0), **kwargs)
        self.icon_fixed_color = contrast_on(PURPLE)
        with self.canvas.before:
            self._glow_color = Color(PURPLE[0], PURPLE[1], PURPLE[2], .28)
            self._glow = Ellipse(pos=self.pos, size=self.size)
            self._circle_color = Color(*PURPLE)
            self._circle = Ellipse(pos=self.pos, size=self.size)
        self.bind(pos=self._sync_circle, size=self._sync_circle, state=self._press)
        self._sync_circle()
    def _press(self, _w, state):
        self._circle_color.rgba = PURPLE_DARK if state == 'down' else PURPLE
    def _sync_circle(self, *_):
        diameter = min(self.width, self.height)
        glow = diameter + dp(8)
        self._circle.size = (diameter, diameter)
        self._circle.pos = (self.center_x - diameter / 2, self.center_y - diameter / 2)
        self._glow.size = (glow, glow)
        self._glow.pos = (self.center_x - glow / 2, self.center_y - glow / 2)
        if hasattr(self, 'icon'):
            self.icon.center = self.center


class PlayerScreen(BaseScreen):
    def refresh(self):
        if hasattr(self,'_progress_event'): self._progress_event.cancel()
        self.shell('Reproduciendo','Ahora suena en Music Box')
        t=self.app.player.track
        if not t: self.card('Sin canción','Busca música para comenzar.'); return
        self._rendered_track_id=t.get('id')
        top=BoxLayout(size_hint_y=None,height=dp(42)); top.add_widget(IconButton('back',lambda:self.app.navigate(self.app.active_tab if self.app.active_tab in ('Inicio','Buscar','Música','Tú') else 'Inicio'),color=PURPLE,size_hint_x=None,width=dp(42))); top.add_widget(Txt('REPRODUCTOR',size=12,color=MUTED,bold=True,align='center')); self.content.add_widget(top)
        art=t.get('artwork')
        if art: self.content.add_widget(AsyncImage(source=art,size_hint=(1,None),height=dp(245),allow_stretch=True))
        else:
            placeholder=Surface(color=PANEL2,radius=22,size_hint=(1,None),height=dp(245)); placeholder.add_widget(PremiumIcon('music',color=PURPLE,size_hint=(None,None),size=(dp(42),dp(42)),pos_hint={'center_x':.5,'center_y':.5})); self.content.add_widget(placeholder)
        self.content.add_widget(Txt(t.get('title','Sin título'),size=21,bold=True,align='center',size_hint_y=None,height=dp(54)))
        self.content.add_widget(Txt(t.get('artist','Artista desconocido'),size=15,color=MUTED,align='center',size_hint_y=None,height=dp(28)))
        self.content.add_widget(Txt(t.get('album',''),size=12,color=MUTED,align='center',size_hint_y=None,height=dp(23)))
        duration=max(t.get('duration',30),1)
        slider=Slider(min=0,max=duration,value=min(self.app.player.position,duration),size_hint_y=None,height=dp(34),value_track=True,value_track_color=PURPLE); self.progress_slider=slider
        self._seeking = False
        self.content.add_widget(slider)
        times=BoxLayout(size_hint_y=None,height=dp(20)); self.elapsed_label=Txt(self.format_time(self.app.player.position),size=11,color=MUTED); times.add_widget(self.elapsed_label); self.duration_label=Txt(self.format_time(duration),size=11,color=MUTED,align='right'); times.add_widget(self.duration_label); self.content.add_widget(times)
        self._progress_event=Clock.schedule_interval(lambda _dt:self.update_progress(),.25)
        self._build_controls()
        self.section('Canciones en cola')
        self.queue_box=GridLayout(cols=1,spacing=dp(6),size_hint_y=None); self.queue_box.bind(minimum_height=self.queue_box.setter('height')); self.content.add_widget(self.queue_box)
        self.refresh_queue()

    def _progress_touch_down(self, slider, touch):
        if slider.collide_point(*touch.pos):
            self._seeking = True

    def _progress_touch_up(self, slider, touch):
        if self._seeking and slider.collide_point(*touch.pos):
            self._seeking = False
            self.app.player.seek(slider.value)
            return True

        self._seeking = False
        return False
    def format_time(self, seconds):
        seconds = int(seconds)
        minutes = seconds // 60
        seconds = seconds % 60
        return f"{minutes}:{seconds:02d}"

    def _build_controls(self):
        """Controles en una sola franja, conservando el diseño visual original."""
        player = self.app.player
        self.control_buttons = {}

        # Una sola fila: modos a la izquierda, transporte al centro y volumen a la derecha.
        bar = BoxLayout(
            orientation='horizontal',
            size_hint_y=None,
            height=dp(82),
            spacing=dp(5),
            padding=[dp(5), dp(1), dp(5), dp(1)],
        )

        modes = BoxLayout(size_hint_x=None, width=dp(62), spacing=dp(1))
        shuffle = IconButton(
            'shuffle',
            lambda: player.toggle_shuffle(self.app.queue, self.app.queue_index),
            color=PURPLE if player.shuffle_enabled else MUTED,
            size_hint_x=1, icon_size=22,
        )
        repeat = IconButton(
            'repeat_one' if player.repeat_mode == 'one' else 'repeat',
            player.cycle_repeat,
            color=PURPLE if player.repeat_mode != 'off' else MUTED,
            size_hint_x=1, icon_size=22,
        )
        self.control_buttons['shuffle'] = shuffle
        self.control_buttons['repeat'] = repeat
        modes.add_widget(shuffle)
        modes.add_widget(repeat)
        bar.add_widget(modes)

        navigation = BoxLayout(size_hint_x=1, spacing=dp(1))
        nav_buttons = [
            ('rewind', IconButton('rewind', lambda: player.seek_relative(-10), color=WHITE, size_hint_x=1, icon_size=19)),
            ('prev', IconButton('prev', self.app.previous_track, color=WHITE, size_hint_x=1, icon_size=25)),
            ('playback', CirclePlayButton('pause' if player.playing else 'play', player.pause if player.playing else player.resume, size_hint_x=None, width=dp(68), height=dp(68))),
            ('next', IconButton('next', self.app.next_track, color=WHITE, size_hint_x=1, icon_size=25)),
            ('forward', IconButton('forward', lambda: player.seek_relative(10), color=WHITE, size_hint_x=1, icon_size=19)),
        ]
        for key, button in nav_buttons:
            self.control_buttons[key] = button
            navigation.add_widget(button)
        bar.add_widget(navigation)

        volume_group = BoxLayout(size_hint_x=None, width=dp(104), spacing=dp(1))
        self.volume_button = IconButton(
            'mute' if player.muted else 'volume',
            player.toggle_mute,
            color=WHITE,
            size_hint_x=None,
            width=dp(30),
            icon_size=23,
        )
        self.control_buttons['volume'] = self.volume_button
        volume_group.add_widget(self.volume_button)
        self.volume_slider = Slider(
            min=0,
            max=1,
            value=0 if player.muted else player.volume,
            size_hint_x=1,
            size_hint_y=None,
            height=dp(34),
            value_track=True,
            value_track_color=(1, 1, 1, 1),
            cursor_size=(dp(14), dp(14)),
        )
        self.volume_slider.bind(value=self._set_inline_volume)
        volume_group.add_widget(self.volume_slider)
        bar.add_widget(volume_group)

        self.content.add_widget(bar)

        # Fila de acciones: favorito y letra.
        extras = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(48), spacing=dp(10))
        liked = bool(player.track) and self.app.is_favorite(player.track)
        self.favorite_button = IconButton(
            'heart_filled' if liked else 'heart',
            lambda: player.track and self.app.toggle_favorite(player.track),
            color=PURPLE if liked else WHITE, fill=PANEL2, size_hint_x=None, width=dp(56), icon_size=24,
        )
        extras.add_widget(self.favorite_button)
        extras.add_widget(Action('VER LETRA', self.app.open_lyrics, height=48))
        self.content.add_widget(extras)
        self.update_control_states()

    def _set_inline_volume(self, _slider, value):
        self.app.player.set_volume(value)
        if hasattr(self, 'volume_button'):
            self.volume_button.icon.kind = 'mute' if value <= 0.001 else 'volume'
            self.volume_button.icon.draw()

    def show_volume_control(self):
        # Compatibilidad con llamadas antiguas: el volumen ya está visible.
        return

    def update_control_states(self):
        if not hasattr(self, 'control_buttons'):
            return
        player = self.app.player
        states = {
            'playback': ('pause' if player.playing else 'play', contrast_on(PURPLE)),
            'shuffle': ('shuffle', PURPLE if player.shuffle_enabled else MUTED),
            'repeat': ('repeat_one' if player.repeat_mode == 'one' else 'repeat', PURPLE if player.repeat_mode != 'off' else MUTED),
            'volume': ('mute' if player.muted else 'volume', WHITE),
        }
        for key, (kind, color) in states.items():
            button = self.control_buttons.get(key)
            if button and hasattr(button, 'icon'):
                button.icon.kind = kind
                button.icon.icon_color = color
                button.icon.draw()
        if hasattr(self, 'volume_slider'):
            target = 0 if player.muted else player.volume
            if abs(self.volume_slider.value - target) > 0.01:
                self.volume_slider.value = target
        if hasattr(self, 'favorite_button') and player.track:
            liked = self.app.is_favorite(player.track)
            self.favorite_button.icon.kind = 'heart_filled' if liked else 'heart'
            self.favorite_button.icon.icon_color = PURPLE if liked else WHITE
            self.favorite_button.icon.draw()

    def refresh_queue(self):
        if not hasattr(self, 'queue_box'):
            return
        self.queue_box.clear_widgets()
        upcoming = self.app.queue[self.app.queue_index + 1:self.app.queue_index + 9]
        if not upcoming:
            self.queue_box.add_widget(Txt('Buscando canciones similares…', size=12,
                                          color=MUTED, size_hint_y=None, height=dp(32)))
            return
        for track in upcoming:
            row = Surface(color=PANEL, radius=12, padding=dp(7), spacing=dp(8),
                          size_hint_y=None, height=dp(60))
            if track.get('artwork'):
                row.add_widget(AsyncImage(source=track['artwork'],
                                          size_hint=(None, None), size=(dp(46), dp(46))))
            info = BoxLayout(orientation='vertical', spacing=0)
            info.add_widget(Txt(track.get('title', 'Canción'), size=12, bold=True))
            info.add_widget(Txt(track.get('artist', 'Artista'), size=10, color=MUTED))
            row.add_widget(info)
            row.add_widget(IconButton('play',
                lambda t=track: (self.app.play_from_list(t, self.app.queue), self.app.open_player()),
                color=PURPLE, size_hint_x=None, width=dp(38)))
            self.queue_box.add_widget(row)

    def on_leave(self, *_):
        if hasattr(self, '_progress_event'):
            self._progress_event.cancel()

    def update_progress(self):
        if not hasattr(self, 'progress_slider') or not self.app.player.track:
            return
        duration = max(self.app.player.track.get('duration', 30), 1)
        self.progress_slider.max = duration
        if not getattr(self, '_seeking', False):
            self.progress_slider.value = min(self.app.player.position, duration)
        self.elapsed_label.text = self.format_time(self.app.player.position)
        if hasattr(self, 'duration_label'):
            self.duration_label.text = self.format_time(duration)
        self.update_control_states()

    @staticmethod
    def format_time(seconds):
        seconds = max(0, int(seconds or 0))
        return f'{seconds // 60}:{seconds % 60:02d}'


class LyricLine(Label):
    """Una línea de letra; la activa se resalta con el color del tema."""
    def __init__(self, text, **kwargs):
        super().__init__(text=text or '· · ·', font_size=dp(18), color=MUTED, halign='center', valign='middle',
                         size_hint_y=None, height=dp(40), **kwargs)
        self.bind(width=self._wrap, texture_size=self._fit)
    def _wrap(self, *_): self.text_size = (max(self.width - dp(12), 1), None)
    def _fit(self, *_): self.height = max(dp(36), self.texture_size[1] + dp(14))
    def set_active(self, active):
        self.color = PURPLE if active else MUTED; self.bold = bool(active)


class LyricsScreen(BaseScreen):
    """Letra de la canción actual: sincronizada con la música local y completa para el catálogo."""
    def __init__(self, app, **kwargs):
        super().__init__(app, **kwargs)
        self._token = 0; self._tick_event = None; self._manual_until = 0.0
        self.times = []; self.line_widgets = []; self.active_index = -2
    def _cancel_tick(self):
        if self._tick_event: self._tick_event.cancel(); self._tick_event = None
    def on_leave(self, *_): self._cancel_tick()
    def refresh(self):
        self._cancel_tick(); self._token += 1
        self._last_rendered_at = time.monotonic(); self._has_rendered = True; self._data_revision = DATA_REVISION
        self.times = []; self.line_widgets = []; self.active_index = -2
        track = self.app.player.track
        self.clear_widgets()
        outer = BoxLayout(orientation='vertical', padding=[dp(20), dp(14), dp(20), dp(10)], spacing=dp(8))
        top = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(6))
        top.add_widget(IconButton('back', self.app.open_player, color=PURPLE, size_hint_x=None, width=dp(42)))
        top.add_widget(Txt('Letra', size=26, bold=True)); outer.add_widget(top)
        self.add_widget(outer)
        if not track:
            outer.add_widget(Txt('Reproduce una canción para ver su letra.', size=14, color=MUTED)); return
        self._rendered_track_id = str(track.get('id'))
        query = track_query(track)
        heading = query['title'] + ('  ·  ' + query['artist'] if query['artist'] else '')
        outer.add_widget(Txt(heading, size=14, bold=True, color=PURPLE, size_hint_y=None, height=dp(26)))
        self.info_label = Txt('', size=11, color=MUTED, size_hint_y=None, height=dp(34)); outer.add_widget(self.info_label)
        self.scroll = ScrollView(do_scroll_x=False, bar_width=dp(2))
        self.scroll.bind(on_scroll_move=lambda *_: setattr(self, '_manual_until', time.monotonic() + 4))
        self.body = GridLayout(cols=1, spacing=dp(6), size_hint_y=None, padding=[0, dp(12)])
        self.body.bind(minimum_height=self.body.setter('height'))
        self.scroll.add_widget(self.body); outer.add_widget(self.scroll)
        self.footer = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8)); outer.add_widget(self.footer)
        self.load()
    def _offset(self):
        track = self.app.player.track
        try: return float(self.app.data.get('lyrics_offsets', {}).get(str(track.get('id')), 0.0)) if track else 0.0
        except (TypeError, ValueError): return 0.0
    def _set_footer(self, synced=False):
        self.footer.clear_widgets()
        self.footer.add_widget(Action('BUSCAR OTRA LETRA', self.search_dialog, fill=PANEL2, height=46))
        if synced:
            self.footer.add_widget(Action('-0.5', lambda: self.adjust_offset(-0.5), fill=PANEL2, height=46, size_hint_x=None, width=dp(58)))
            self.offset_label = Txt(self._offset_text(), size=12, color=MUTED, align='center', size_hint_x=None, width=dp(62))
            self.footer.add_widget(self.offset_label)
            self.footer.add_widget(Action('+0.5', lambda: self.adjust_offset(0.5), fill=PANEL2, height=46, size_hint_x=None, width=dp(58)))
    def _offset_text(self): return f'{self._offset():+.1f} s'
    def adjust_offset(self, delta):
        track = self.app.player.track
        if not track: return
        offsets = self.app.data.setdefault('lyrics_offsets', {})
        offsets[str(track.get('id'))] = round(max(-30.0, min(30.0, self._offset() + delta)), 1)
        save_data(self.app.data); self.offset_label.text = self._offset_text(); self.active_index = -2
    def load(self, force=False):
        track = self.app.player.track
        if not track: return
        self._cancel_tick(); self._token += 1; token = self._token
        self.body.clear_widgets(); self.times = []; self.line_widgets = []; self.active_index = -2
        self.body.add_widget(Txt('Buscando la letra…', size=14, color=MUTED, align='center', size_hint_y=None, height=dp(44)))
        self.info_label.text = ''; self._set_footer(False)
        def worker():
            result, source, error = None, 'ninguno', ''
            try: result, source = lookup(track, lrclib_fetch, LYRICS_CACHE, force=force)
            except Exception as exc: source, error = 'error', str(exc)
            Clock.schedule_once(lambda _dt: self._show(token, track, result, source, error), 0)
        submit_worker(worker)
    def _message(self, text, retry=False):
        self.body.clear_widgets()
        self.body.add_widget(Txt(text, size=14, color=MUTED, align='center', size_hint_y=None, height=dp(120)))
        if retry: self.body.add_widget(Action('REINTENTAR', lambda: self.load(force=True), fill=SOFT, color=PURPLE, height=48))
    def _show(self, token, track, result, source, error):
        if token != self._token or self.app.player.track is not track: return
        if source == 'error':
            self._message('No se pudo conectar para buscar la letra.\nRevisa tu conexión a internet.', retry=True); return
        if result is None:
            if track.get('path') and not track_queries(track):
                hint = 'Este archivo no trae título ni artista (ni en el nombre ni dentro del archivo).\nToca BUSCAR OTRA LETRA y escribe la canción: la app lo recordará.'
            elif track.get('path'):
                hint = 'Prueba nombrar el archivo "Artista - Canción.mp3" o busca la letra a mano.'
            else:
                hint = 'Puedes buscarla a mano con otro título o artista.'
            self._message('No encontramos la letra de esta canción.\n' + hint, retry=True); return
        if result['instrumental'] and not result['plain'].strip():
            self._message('Esta pista es instrumental. No tiene letra.'); return
        labels = {'archivo': 'Letra de tu archivo', 'cache': 'Guardada en tu dispositivo', 'internet': 'Fuente: LRCLIB'}
        note = labels.get(source, 'Fuente: ' + str(result.get('source', 'LRCLIB')))
        if result.get('source', '').startswith('Archivo'): note = 'Letra de tu archivo ' + result['source'].replace('Archivo ', '')
        if result.get('match') == 'aproximada' and result.get('title'):
            note += f"  ·  Coincidencia aproximada: {result['title']} - {result['artist']}"
        synced = bool(result['synced']) and not is_preview(track)
        if result['synced'] and not synced: note += '  ·  Vista previa de 30 s: sin sincronizar'
        self.info_label.text = note
        self.body.clear_widgets()
        entries = [text for _t, text in result['synced']] if synced else plain_lines(result['plain'] or '')
        for text in entries:
            line = LyricLine(text); self.line_widgets.append(line); self.body.add_widget(line)
        self._set_footer(synced)
        if synced:
            self.times = [t for t, _text in result['synced']]
            self._tick_event = Clock.schedule_interval(self._tick, .2); self._tick(0)
    def _tick(self, _dt):
        if self.manager is None or self.manager.current != 'letra': self._cancel_tick(); return
        if not self.times: return
        index = current_index(self.times, self.app.player.position + self._offset() + .15)
        if index == self.active_index: return
        if 0 <= self.active_index < len(self.line_widgets): self.line_widgets[self.active_index].set_active(False)
        self.active_index = index
        if 0 <= index < len(self.line_widgets):
            self.line_widgets[index].set_active(True)
            Clock.schedule_once(lambda _dt: self._center_on(self.line_widgets[index]), 0)
    def _center_on(self, widget):
        if time.monotonic() < self._manual_until: return
        extra = self.body.height - self.scroll.height
        if extra <= 1: return
        target = min(1.0, max(0.0, (widget.center_y - self.body.y - self.scroll.height / 2) / extra))
        Animation.cancel_all(self.scroll, 'scroll_y'); Animation(scroll_y=target, duration=.3, t='out_quad').start(self.scroll)
    def search_dialog(self):
        track = self.app.player.track
        if not track: return
        query = track_query(track)
        box = BoxLayout(orientation='vertical', padding=dp(12), spacing=dp(8))
        pop = Popup(title='Buscar otra letra', content=box, size_hint=(.94, .9))
        title = TextInput(text=query['title'], hint_text='Canción', multiline=False, size_hint_y=None, height=dp(44))
        artist = TextInput(text=query['artist'], hint_text='Artista (opcional)', multiline=False, size_hint_y=None, height=dp(44))
        status = Txt('Cambia el título o el artista y toca BUSCAR.', size=12, color=MUTED, size_hint_y=None, height=dp(28))
        results = GridLayout(cols=1, spacing=dp(6), size_hint_y=None); results.bind(minimum_height=results.setter('height'))
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(2)); scroll.add_widget(results)
        def choose(item):
            LYRICS_CACHE.put(track_key(track), item, chosen=True); pop.dismiss(); self.load()
        def show(items, error):
            results.clear_widgets()
            if error: status.text = error; return
            if not items: status.text = 'Sin resultados. Prueba con otro título o artista.'; return
            status.text = f'{len(items)} resultado(s). Toca USAR en el correcto.'
            for item in items:
                kind = 'sincronizada' if item['synced'] else ('instrumental' if item['instrumental'] else 'solo texto')
                row = Surface(color=PANEL, radius=12, padding=dp(8), spacing=dp(6), size_hint_y=None, height=dp(64))
                info = BoxLayout(orientation='vertical')
                info.add_widget(Txt(item['title'] or 'Sin título', size=13, bold=True))
                info.add_widget(Txt(f"{item['artist']} · {kind}", size=11, color=MUTED)); row.add_widget(info)
                row.add_widget(Action('USAR', lambda it=item: choose(it), height=42, size_hint_x=None, width=dp(66))); results.add_widget(row)
        def run():
            wanted_title, wanted_artist = title.text.strip(), artist.text.strip()
            if not wanted_title and not wanted_artist: status.text = 'Escribe una canción o un artista.'; return
            status.text = 'Buscando…'
            def worker():
                items, error = [], ''
                try: items = search_candidates(lrclib_fetch, wanted_title, wanted_artist)
                except Exception: error = 'No se pudo conectar. Revisa tu conexión.'
                Clock.schedule_once(lambda _dt: show(items, error), 0)
            submit_worker(worker)
        for widget in (title, artist, status): box.add_widget(widget)
        box.add_widget(Action('BUSCAR', run, height=46)); box.add_widget(scroll)
        box.add_widget(Action('CERRAR', pop.dismiss, fill=PANEL2, height=44)); pop.open()


if __name__ == '__main__':
    MusicBoxApp().run()
