"""Motor de letras de Music Box.

No depende de Kivy: la red se inyecta como función (`fetch`), de modo que toda la
lógica (nombres de archivo, formato LRC, coincidencias y caché) se puede probar
sin conexión. Fuente en línea: LRCLIB (https://lrclib.net), gratuita y sin clave.
"""
import bisect
import difflib
import hashlib
import json
import re
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlencode

from .tags import read_tags

LRCLIB = 'https://lrclib.net/api'
NEGATIVE_TTL = 6 * 3600          # una búsqueda sin resultado se reintenta tras 6 horas
LOCAL_PLACEHOLDER = 'archivo local'

_TIMESTAMP = re.compile(r'\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]')
_WORD_TAG = re.compile(r'<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>')
_OFFSET = re.compile(r'^\s*\[offset:\s*([+-]?\d+)\s*\]', re.I | re.M)

_NOISE = (r'official|oficial|video|v[ií]deo|audio|lyrics?|letra|hd|hq|4k|visuali[sz]er|clip|'
          r'explicit|remaster(?:ed)?|feat\.?|ft\.?|featuring|prod\.?|karaoke')
_BRACKET = re.compile(r'\s*[\(\[\{]([^\)\]\}]*)[\)\]\}]')
_VERSION_SUFFIX = re.compile(
    r'\s*[-–—]\s*(?:\d{4}\s+)?(?:remaster(?:ed)?(?:\s+\d{4})?|'
    r'(?:single|album|radio|mono|stereo|original|deluxe)\s+(?:version|edit|mix))\s*$', re.I)
_FEAT_TAIL = re.compile(r'\s+(?:feat\.?|ft\.?|featuring)\s+.*$', re.I)
_TRACK_NUMBER = re.compile(r'^\s*\d{1,3}\s*[-_.)\]]\s*')
_SEPARATOR = re.compile(r'\s+[-–—]\s+')
_VERSION_WORD = re.compile(
    r'^(?:live|remix|acoustic|version|edit|mix|remaster|instrumental|demo|radio|extended|original|bonus|'
    r'single|album|deluxe|mono|stereo|cover|karaoke|unplugged|sessions?|en vivo|versi[oó]n)\b', re.I)
# Nombres/etiquetas sin información ("descarga 1", "Track 03", "Unknown Artist"...).
_GENERIC_TITLE = re.compile(
    r'^(?:track|pista|audio|descarga|download|canci[oó]n|cancion|song|tema|sonido|archivo|file|mp3|unknown|desconocid[oa]|untitled|sin t[ií]tulo|'
    r'new recording|grabaci[oó]n|video|youtube|music|musica|m[uú]sica)\s*[-_ ]*\(?\d*\)?$', re.I)
_GENERIC_ARTIST = re.compile(
    r'^(?:unknown(?: artist)?|desconocido|artista desconocido|various artists?|varios(?: artistas)?|'
    r'<unknown>|n/?a|youtube|archivo local)$', re.I)


# --------------------------------------------------------------------------- texto
def normalize(text):
    """Minúsculas, sin acentos ni signos; conserva letras de cualquier idioma."""
    text = unicodedata.normalize('NFKD', text or '')
    text = ''.join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r'[\W_]+', ' ', text).strip()


def similarity(a, b, contain=False):
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ratio = difflib.SequenceMatcher(None, na, nb).ratio()
    if contain and min(len(na), len(nb)) >= 3 and (f' {na} ' in f' {nb} ' or f' {nb} ' in f' {na} '):
        ratio = max(ratio, 0.9)
    return ratio


def _strip_noise_brackets(text):
    def replace(match):
        return '' if re.search(r'\b(?:' + _NOISE + r')', match.group(1).lower()) else match.group(0)
    return _BRACKET.sub(replace, text)


def _tidy(text):
    return re.sub(r'\s+', ' ', text).strip(' -–—_.')


def clean_title(text):
    """Quita ruido típico: (Official Video), [HD], - Remastered 2011, feat. ..."""
    text = _strip_noise_brackets((text or '').replace('_', ' '))
    text = _VERSION_SUFFIX.sub('', text)
    text = _FEAT_TAIL.sub('', text)
    return _tidy(text)


def clean_artist(text):
    text = (text or '').replace('_', ' ')
    text = re.sub(r'\s*[-–—]\s*topic\s*$', '', text, flags=re.I)
    text = re.sub(r'\s*vevo\s*$', '', text, flags=re.I)
    return _tidy(text)


def primary_artist(text):
    """Primer artista de "A, B", "A & B", "A feat. B"."""
    first = re.split(r'\s*(?:,|&|\bfeat\.?|\bft\.?|\bfeaturing\b|\bx\b)\s*', text or '', maxsplit=1, flags=re.I)[0]
    return _tidy(first)


def parse_filename(stem):
    """Deduce (artista, título) del nombre de archivo, p. ej. "01 - Artista - Canción".

    Si no hay separador " - ", el artista queda vacío y todo el nombre es el título.
    """
    text = _TRACK_NUMBER.sub('', (stem or '').replace('_', ' '))
    parts = [p.strip() for p in _SEPARATOR.split(text) if p.strip()]
    if len(parts) >= 2:
        artist, title = parts[0], parts[-1]
    else:
        artist, title = '', (parts[0] if parts else text)
    return clean_artist(artist), clean_title(title) or _tidy(title)


def _without_leading_number(title):
    return re.sub(r'^\d{1,3}\s+(?=\D)', '', title or '')


# ------------------------------------------------------------------------ formato LRC
def parse_lrc(text):
    """Convierte texto LRC en [(segundos, línea), ...] ordenado por tiempo."""
    if not text:
        return []
    offset = 0.0
    found = _OFFSET.search(text)
    if found:
        offset = int(found.group(1)) / 1000.0
    lines = []
    for raw in text.splitlines():
        raw = raw.strip('\ufeff \t\r')
        stamps, pos = [], 0
        while True:
            match = _TIMESTAMP.match(raw, pos)
            if not match:
                break
            fraction = match.group(3)
            seconds = int(match.group(1)) * 60 + int(match.group(2))
            if fraction:
                seconds += int(fraction) / 10 ** len(fraction)
            stamps.append(seconds)
            pos = match.end()
        if not stamps:
            continue
        content = _WORD_TAG.sub('', raw[pos:]).strip()
        for seconds in stamps:
            lines.append((max(0.0, round(seconds - offset, 3)), content))
    lines.sort(key=lambda item: item[0])
    return lines


def synced_to_plain(lines):
    return '\n'.join(text for _t, text in lines)


def current_index(times, position):
    """Índice de la línea activa en `position` segundos (-1 si aún no empieza)."""
    return bisect.bisect_right(times, position) - 1


def plain_lines(text):
    """Líneas de una letra sin tiempos; varias líneas en blanco seguidas se reducen a una."""
    lines, previous_blank = [], True
    for raw in (text or '').replace('\r', '').split('\n'):
        line = raw.strip()
        if not line:
            if not previous_blank:
                lines.append('')
            previous_blank = True
        else:
            lines.append(line)
            previous_blank = False
    while lines and lines[-1] == '':
        lines.pop()
    return lines


# ------------------------------------------------------------------------ resultados
def make_result(candidate, match='exacta', source='LRCLIB'):
    synced = parse_lrc(candidate.get('syncedLyrics') or '')
    plain = (candidate.get('plainLyrics') or '').strip() or synced_to_plain(synced)
    return {'id': candidate.get('id'), 'title': candidate.get('trackName') or '',
            'artist': candidate.get('artistName') or '', 'album': candidate.get('albumName') or '',
            'duration': candidate.get('duration') or 0, 'instrumental': bool(candidate.get('instrumental')),
            'synced': synced, 'plain': plain, 'source': source, 'match': match}


def has_content(result):
    return bool(result and (result['instrumental'] or result['synced'] or result['plain'].strip()))


def score_candidate(candidate, query):
    """Puntaje 0-1 y componentes de qué tan bien coincide un resultado con la consulta."""
    title = similarity(candidate.get('trackName', ''), query['title'])
    artist = similarity(candidate.get('artistName', ''), query['artist'], contain=True) if query['artist'] else None
    duration = None
    if query.get('duration') and candidate.get('duration'):
        diff = abs(float(candidate['duration']) - float(query['duration']))
        duration = 1.0 if diff <= 3 else 0.6 if diff <= 8 else 0.2 if diff <= 20 else 0.0
    parts = [(0.5, title)]
    if artist is not None:
        parts.append((0.3, artist))
    if duration is not None:
        parts.append((0.2, duration))
    total = sum(w * v for w, v in parts) / sum(w for w, _ in parts)
    if candidate.get('syncedLyrics'):
        total += 0.03
    return total, title, artist


def pick_best(candidates, query):
    """El mejor candidato aceptable, o None si ninguno se parece lo suficiente."""
    best, best_score = None, 0.0
    for candidate in candidates or []:
        if not isinstance(candidate, dict):
            continue
        total, title, artist = score_candidate(candidate, query)
        if artist is None:
            acceptable = title >= 0.9
        else:
            acceptable = title >= 0.72 and artist >= 0.5 and total >= 0.7
        if acceptable and total > best_score and has_content(make_result(candidate)):
            best, best_score = candidate, total
    return (best, best_score) if best else (None, 0.0)


def _is_generic(title):
    """Nombres sin información: vacíos, "descarga 1", "x1", "0042" o con menos de 2 letras."""
    if not title or _GENERIC_TITLE.match(title.strip()):
        return True
    plain = normalize(title)
    return len(plain) < 2 or bool(re.fullmatch(r'[a-z]{0,2}\s*\d+', plain))


def local_candidates(path):
    """Posibles (artista, título) de un archivo local, de la más a la menos fiable.

    1) etiquetas guardadas dentro del archivo; 2) nombre del archivo "Artista - Canción".
    Se descartan los datos genéricos ("descarga 1", "Unknown Artist", "Track 03").
    """
    candidates = []

    def add(artist, title, from_tags=False):
        artist, title = artist.strip(), title.strip()
        if not title or (_GENERIC_TITLE.match(title) if from_tags else _is_generic(title)):
            return
        if artist and _GENERIC_ARTIST.match(artist):
            artist = ''
        key = (normalize(artist), normalize(title))
        if key not in {(normalize(a), normalize(t)) for a, t in candidates}:
            candidates.append((artist, title))

    tags = read_tags(path)
    tag_title, tag_artist = clean_title(tags['title']), clean_artist(tags['artist'])
    if tag_artist and _GENERIC_ARTIST.match(tag_artist):
        tag_artist = ''
    if tag_title and _SEPARATOR.search(tag_title):
        # Título tipo "Artista - Canción" (muy común en convertidores de YouTube).
        split_artist, split_title = parse_filename(tag_title)
        is_version = bool(_VERSION_WORD.match(split_title))      # "Canción - Live at X": no es artista
        if split_artist and not is_version:
            tag_artist, tag_title = split_artist, split_title
    add(tag_artist, tag_title, from_tags=True)
    file_artist, file_title = parse_filename(Path(path).stem)
    add(file_artist, file_title)
    return candidates


def track_queries(track):
    """Todas las consultas posibles para una pista, en orden de confianza."""
    path = track.get('path')
    if path:
        duration = _number(track.get('duration'))
        return [{'title': title, 'artist': artist, 'album': '', 'duration': duration}
                for artist, title in local_candidates(path)]
    query = track_query(track)
    return [query] if query['title'] else []


def track_query(track):
    """Consulta principal de una pista (la que se muestra y precarga la búsqueda manual)."""
    path = track.get('path')
    if path:
        candidates = local_candidates(path)
        if candidates:
            artist, title = candidates[0]
        else:
            artist, title = '', clean_title(Path(path).stem) or Path(path).stem
        return {'title': title, 'artist': artist, 'album': '', 'duration': _number(track.get('duration'))}
    artist = clean_artist(track.get('artist', ''))
    if normalize(artist) == LOCAL_PLACEHOLDER:
        artist = ''
    album = re.sub(r'\s*[-–—]\s*(?:single|ep)\s*$', '', track.get('album', '') or '', flags=re.I).strip()
    return {'title': clean_title(track.get('title', '')), 'artist': artist, 'album': album,
            'duration': _number(track.get('full_duration'))}


def track_key(track):
    return 'id:' + str(track.get('id', ''))


def is_preview(track):
    """Las pistas del catálogo son previews de ~30 s: no sirven para sincronizar líneas."""
    return not track.get('path')


def _number(value):
    try:
        number = float(value)
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------------- búsqueda web
def _get_url(title, artist, album='', duration=None):
    params = {'track_name': title, 'artist_name': artist}
    if album:
        params['album_name'] = album
    if duration:
        params['duration'] = int(round(duration))
    return f'{LRCLIB}/get?' + urlencode(params)


def _search_url(**params):
    return f'{LRCLIB}/search?' + urlencode(params)


def find_lyrics(fetch, query):
    """Busca la letra con varias estrategias. `fetch(url)` devuelve JSON o None si hay 404.

    Los errores de red NO se capturan aquí: así quien llama distingue "sin letra" de "sin conexión".
    """
    title, artist = query['title'], query['artist']
    if not title:
        return None
    titles = [title]
    stripped = _without_leading_number(title)
    if stripped and stripped != title:
        titles.append(stripped)

    if artist:
        for name in titles:
            attempts = []
            if query.get('album') or query.get('duration'):
                attempts.append(_get_url(name, artist, query.get('album', ''), query.get('duration')))
            attempts.append(_get_url(name, artist))
            for url in attempts:
                data = fetch(url)
                if isinstance(data, dict):
                    result = make_result(data, 'exacta')
                    if has_content(result):
                        return result

    searches = []
    for name in titles:
        params = {'track_name': name}
        if artist:
            params['artist_name'] = primary_artist(artist)
        searches.append(_search_url(**params))
    if artist:
        searches.append(_search_url(q=f'{primary_artist(artist)} {title}'))
    else:
        searches.append(_search_url(q=title))

    for url in searches:
        best, score = pick_best(fetch(url) or [], dict(query, title=title))
        if best:
            return make_result(best, 'exacta' if score >= 0.9 else 'aproximada')
    return None


def search_candidates(fetch, title, artist='', limit=8):
    """Lista de letras posibles para que el usuario elija a mano (búsqueda manual)."""
    query = {'title': title, 'artist': artist, 'duration': None}
    searches = []
    if title:
        params = {'track_name': title}
        if artist:
            params['artist_name'] = artist
        searches.append(_search_url(**params))
    searches.append(_search_url(q=f'{artist} {title}'.strip()))
    found, seen = [], set()
    for url in searches:
        for candidate in fetch(url) or []:
            if not isinstance(candidate, dict) or candidate.get('id') in seen:
                continue
            seen.add(candidate.get('id'))
            result = make_result(candidate, 'elegida')
            if has_content(result):
                result['score'] = score_candidate(candidate, query)[0]
                found.append(result)
        if len(found) >= limit:
            break
    found.sort(key=lambda r: r['score'], reverse=True)
    return found[:limit]


# ---------------------------------------------------------------------- archivo .lrc
def _read_text(path):
    raw = Path(path).read_bytes()
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode('latin-1', errors='replace')


def read_sidecar(audio_path):
    """Letra guardada junto a la canción (mismo nombre, .lrc o .txt). Tiene prioridad."""
    audio = Path(audio_path)
    try:
        siblings = [f for f in audio.parent.iterdir() if f.is_file() and f.stem.lower() == audio.stem.lower()]
    except OSError:
        return None
    for suffix in ('.lrc', '.txt'):
        for sibling in siblings:
            if sibling.suffix.lower() != suffix:
                continue
            try:
                text = _read_text(sibling)
            except OSError:
                continue
            synced = parse_lrc(text) if suffix == '.lrc' else []
            plain = synced_to_plain(synced) if synced else text.strip()
            if plain.strip():
                return {'id': None, 'title': audio.stem, 'artist': '', 'album': '', 'duration': 0,
                        'instrumental': False, 'synced': synced, 'plain': plain,
                        'source': 'Archivo ' + suffix, 'match': 'exacta'}
    return None


# --------------------------------------------------------------------------- caché
class LyricsCache:
    """Guarda letras en disco para verlas sin conexión y no repetir búsquedas."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def _file(self, key):
        return self.folder / (hashlib.sha1(str(key).encode('utf-8')).hexdigest()[:24] + '.json')

    def get(self, key, now=None):
        """Devuelve ('hit', resultado) | ('none', None) si hubo una búsqueda vacía reciente | ('miss', None)."""
        now = time.time() if now is None else now
        try:
            raw = json.loads(self._file(key).read_text(encoding='utf-8'))
            result = raw.get('result')
            if result:
                result['synced'] = [(float(t), str(line)) for t, line in result.get('synced', [])]
                return 'hit', result
            if now - float(raw.get('saved_at', 0)) < NEGATIVE_TTL:
                return 'none', None
        except (OSError, ValueError, TypeError, KeyError):
            pass
        return 'miss', None

    def _write(self, key, payload):
        target = self._file(key)
        temp = target.with_suffix('.tmp')
        temp.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        temp.replace(target)

    def put(self, key, result, chosen=False, now=None):
        self._write(key, {'saved_at': time.time() if now is None else now, 'chosen': chosen, 'result': result})

    def put_none(self, key, now=None):
        self._write(key, {'saved_at': time.time() if now is None else now, 'result': None})

    def clear(self):
        for item in self.folder.glob('*.json'):
            try:
                item.unlink()
            except OSError:
                pass


def lookup(track, fetch, cache, force=False, now=None):
    """Resuelve la letra de una pista. Devuelve (resultado | None, origen).

    origen: 'archivo' (.lrc/.txt junto a la canción), 'cache', 'internet' o 'ninguno'.
    Lanza la excepción de red si no hay conexión (para poder mostrar "reintentar").
    """
    if track.get('path'):
        sidecar = read_sidecar(track['path'])
        if sidecar:
            return sidecar, 'archivo'
    key = track_key(track)
    if not force:
        state, cached = cache.get(key, now)
        if state == 'hit':
            return cached, 'cache'
        if state == 'none':
            return None, 'ninguno'
    queries = track_queries(track)
    if not queries:
        return None, 'ninguno'
    for query in queries:
        result = find_lyrics(fetch, query)
        if result:
            cache.put(key, result, now=now)
            return result, 'internet'
    cache.put_none(key, now=now)
    return None, 'ninguno'
