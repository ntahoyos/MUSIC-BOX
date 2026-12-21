"""Pruebas del motor de letras (sin Kivy y sin internet). Ejecutar: python tests/lyrics_test.py"""
import json
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from audio_fixtures import mp3_with_tags
from musicbox.lyrics import (LyricsCache, local_candidates, track_queries, clean_artist, clean_title, current_index, find_lyrics, is_preview,
                             lookup, parse_filename, parse_lrc, plain_lines, primary_artist, read_sidecar,
                             search_candidates, similarity, track_query)

# Canciones y letras INVENTADAS solo para probar.
LRC = "[ar:Banda Falsa]\n[offset:+0]\n[00:05.00]Línea uno\n[00:10.50]Línea dos\n[00:15]\n[00:20.123]Línea tres\n"
DB = [
    {'id': 1, 'trackName': 'Canción de Prueba', 'artistName': 'Banda Falsa', 'albumName': 'Disco Uno',
     'duration': 200, 'instrumental': False, 'plainLyrics': 'Línea uno\nLínea dos\n\nLínea tres', 'syncedLyrics': LRC},
    {'id': 2, 'trackName': 'Canción de Prueba (Remix)', 'artistName': 'Otro Grupo', 'albumName': 'Remixes',
     'duration': 190, 'instrumental': False, 'plainLyrics': 'Remix uno', 'syncedLyrics': None},
    {'id': 3, 'trackName': 'Tema Solo Música', 'artistName': 'Banda Falsa', 'albumName': 'Disco Uno',
     'duration': 120, 'instrumental': True, 'plainLyrics': None, 'syncedLyrics': None},
    {'id': 4, 'trackName': 'Love', 'artistName': 'Dúo Sintético', 'albumName': 'X', 'duration': 180,
     'instrumental': False, 'plainLyrics': 'solo texto', 'syncedLyrics': None},
    {'id': 5, 'trackName': 'Love Story', 'artistName': 'Dúo Sintético', 'albumName': 'X', 'duration': 230,
     'instrumental': False, 'plainLyrics': 'otra historia', 'syncedLyrics': None},
]


class FakeLrclib:
    """Imita /api/get (exacto, 404 si no existe) y /api/search."""
    def __init__(self):
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        parsed = urlparse(url)
        q = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        if parsed.path.endswith('/get'):
            for row in DB:
                if (row['trackName'].lower() == q.get('track_name', '').lower()
                        and row['artistName'].lower() == q.get('artist_name', '').lower()
                        and (not q.get('album_name') or row['albumName'] == q['album_name'])
                        and (not q.get('duration') or abs(row['duration'] - int(q['duration'])) <= 2)):
                    return row
            return None
        if 'q' in q:
            words = q['q'].lower().split()
            return [r for r in DB if all(w in (r['trackName'] + ' ' + r['artistName']).lower() for w in words)]
        return [r for r in DB if q.get('track_name', '').lower() in r['trackName'].lower()
                and q.get('artist_name', '').lower() in r['artistName'].lower()]


def check(condition, message):
    assert condition, message


# ---- nombres de archivo
cases = {
    'Banda Falsa - Canción de Prueba': ('Banda Falsa', 'Canción de Prueba'),
    '01 - Banda Falsa - Canción de Prueba': ('Banda Falsa', 'Canción de Prueba'),
    '01. Canción de Prueba': ('', 'Canción de Prueba'),
    'Banda_Falsa_-_Canción_de_Prueba_(Official_Video)': ('Banda Falsa', 'Canción de Prueba'),
    'Banda Falsa - Canción de Prueba [HD] (Video Oficial)': ('Banda Falsa', 'Canción de Prueba'),
    'Banda Falsa - Disco Uno - 05 - Canción de Prueba': ('Banda Falsa', 'Canción de Prueba'),
    'AC-DC - Rock Falso': ('AC-DC', 'Rock Falso'),
    'Banda Falsa – Canción de Prueba': ('Banda Falsa', 'Canción de Prueba'),
    'Canción de Prueba': ('', 'Canción de Prueba'),
    'Banda Falsa - Canción de Prueba (feat. Invitado)': ('Banda Falsa', 'Canción de Prueba'),
    'Banda Falsa - Tema (Acoustic)': ('Banda Falsa', 'Tema (Acoustic)'),
    '': ('', ''),
}
for stem, expected in cases.items():
    check(parse_filename(stem) == expected, f'parse_filename({stem!r}) = {parse_filename(stem)} != {expected}')
check(clean_title('Tema - Remastered 2011') == 'Tema', 'remaster')
check(clean_title('Tema - 2009 Remaster') == 'Tema', 'remaster año')
check(clean_title('Tema - Single Version') == 'Tema', 'single version')
check(clean_artist('Banda Falsa - Topic') == 'Banda Falsa' and clean_artist('BandaVEVO') == 'Banda', 'artista')
check(primary_artist('Ana, Luis & Marta') == 'Ana' and primary_artist('Ana feat. Luis') == 'Ana', 'primer artista')
check(similarity('Canción', 'cancion') == 1.0 and similarity('Love', 'Love Story') < 0.9, 'similitud')

# ---- formato LRC
lines = parse_lrc(LRC)
check(lines == [(5.0, 'Línea uno'), (10.5, 'Línea dos'), (15.0, ''), (20.123, 'Línea tres')], f'LRC: {lines}')
check(parse_lrc('[01:02.5]x')[0][0] == 62.5 and parse_lrc('[00:01.05]y')[0][0] == 1.05, 'fracciones')
check(parse_lrc('[00:10.00][00:30.00]coro') == [(10.0, 'coro'), (30.0, 'coro')], 'varias marcas')
check(parse_lrc('[offset:+500]\n[00:10.00]a')[0][0] == 9.5, 'offset')
check(parse_lrc('[00:01.00]<00:01.00>una <00:01.50>palabra')[0][1] == 'una palabra', 'karaoke')
check(parse_lrc('') == [] and parse_lrc('sin marcas\notra') == [] and parse_lrc(None) == [], 'vacío')
times = [t for t, _ in lines]
check([current_index(times, p) for p in (0, 4.99, 5, 12, 15, 99)] == [-1, -1, 0, 1, 2, 3], 'línea activa')
check(plain_lines('a\n\n\n\nb\n\n') == ['a', '', 'b'], 'líneas planas')

# ---- búsqueda con servidor simulado
fetch = FakeLrclib()
r = find_lyrics(fetch, {'title': 'Canción de Prueba', 'artist': 'Banda Falsa', 'album': 'Disco Uno', 'duration': 200})
check(r and r['synced'] and r['match'] == 'exacta' and len(fetch.calls) == 1, 'get exacto en 1 llamada')

fetch = FakeLrclib()
r = find_lyrics(fetch, {'title': 'Canción de Prueba', 'artist': 'Banda Falsa', 'album': 'Álbum Distinto', 'duration': 999})
check(r and r['id'] == 1, 'sin álbum/duración exactos cae al get simple')

fetch = FakeLrclib()
r = find_lyrics(fetch, {'title': 'canción de PRUEBA', 'artist': 'banda falsa feat. alguien', 'album': '', 'duration': None})
check(r and r['id'] == 1, 'tolera mayúsculas y feat. en el artista')

fetch = FakeLrclib()
r = find_lyrics(fetch, {'title': 'Canción de Prueba', 'artist': '', 'album': '', 'duration': None})
check(r and r['id'] == 1, 'solo título (sin artista) encuentra la correcta')

r = find_lyrics(FakeLrclib(), {'title': 'Love', 'artist': '', 'album': '', 'duration': None})
check(r and r['id'] == 4, 'título corto no se confunde con "Love Story"')

r = find_lyrics(FakeLrclib(), {'title': 'Tema Solo Música', 'artist': 'Banda Falsa', 'album': '', 'duration': None})
check(r and r['instrumental'] and not r['synced'], 'instrumental')

r = find_lyrics(FakeLrclib(), {'title': '07 Canción de Prueba', 'artist': '', 'album': '', 'duration': None})
check(r and r['id'] == 1, 'número de pista suelto al inicio')

check(find_lyrics(FakeLrclib(), {'title': 'No Existe', 'artist': 'Nadie', 'album': '', 'duration': None}) is None, 'sin resultado')
check(find_lyrics(FakeLrclib(), {'title': '', 'artist': 'x', 'album': '', 'duration': None}) is None, 'sin título')

cands = search_candidates(FakeLrclib(), 'Canción de Prueba', '')
check([c['id'] for c in cands][:1] == [1] and {c['id'] for c in cands} == {1, 2}, 'candidatos manuales')


def broken(url):
    raise OSError('sin conexión')


try:
    find_lyrics(broken, {'title': 'Canción de Prueba', 'artist': 'Banda Falsa', 'album': '', 'duration': None})
    check(False, 'debía propagar el error de red')
except OSError:
    pass

# ---- consulta desde pistas (catálogo y local)
catalog = {'id': '77', 'title': 'Canción de Prueba (Remastered 2011)', 'artist': 'Banda Falsa', 'album': 'Disco Uno - Single',
           'full_duration': 201, 'preview': 'http://x/p.m4a'}
q = track_query(catalog)
check(q == {'title': 'Canción de Prueba', 'artist': 'Banda Falsa', 'album': 'Disco Uno', 'duration': 201.0}, f'consulta catálogo {q}')
check(is_preview(catalog), 'catálogo es preview')
local = {'id': 'local-a.mp3', 'title': 'x', 'artist': 'Archivo local', 'path': '/tmp/Banda Falsa - Canción de Prueba.mp3', 'duration': 199.4}
q = track_query(local)
check(q['title'] == 'Canción de Prueba' and q['artist'] == 'Banda Falsa' and not is_preview(local), f'consulta local {q}')

# ---- caché + lookup + .lrc junto al archivo
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    cache = LyricsCache(tmp / 'lyrics')
    fetch = FakeLrclib()
    res, origin = lookup(catalog, fetch, cache, now=1000)
    check(res and origin == 'internet' and res['synced'], 'primera vez va a internet')
    calls = len(fetch.calls)
    res, origin = lookup(catalog, fetch, cache, now=1001)
    check(origin == 'cache' and len(fetch.calls) == calls and isinstance(res['synced'][0], tuple), 'segunda vez sale de la caché')
    check(lookup(catalog, broken, cache)[1] == 'cache', 'la caché funciona sin conexión')

    ghost = {'id': 'g1', 'title': 'No Existe', 'artist': 'Nadie'}
    check(lookup(ghost, fetch, cache, now=0)[1] == 'ninguno', 'sin letra')
    calls = len(fetch.calls)
    check(lookup(ghost, fetch, cache, now=60)[1] == 'ninguno' and len(fetch.calls) == calls, 'no repite búsquedas vacías recientes')
    lookup(ghost, fetch, cache, now=7 * 3600)
    check(len(fetch.calls) > calls, 'reintenta tras 6 horas')
    try:
        lookup({'id': 'g2', 'title': 'Otra', 'artist': 'Cosa'}, broken, cache)
        check(False, 'debía fallar sin conexión')
    except OSError:
        pass
    check(cache.get('id:g2')[0] == 'miss', 'un error de red no se guarda como "sin letra"')

    # elección manual del usuario sobrescribe la automática
    chosen = search_candidates(FakeLrclib(), 'Canción de Prueba', '')[1]
    cache.put('id:77', chosen, chosen=True)
    check(lookup(catalog, broken, cache)[0]['id'] == 2, 'respeta la letra elegida a mano')

    # .lrc junto a la canción tiene prioridad sobre todo
    song = tmp / 'Banda Falsa - Canción de Prueba.mp3'
    song.write_bytes(b'x')
    (tmp / 'Banda Falsa - Canción de Prueba.LRC').write_text(LRC, encoding='utf-8')
    res, origin = lookup({'id': 'local-1', 'path': str(song)}, broken, cache)
    check(origin == 'archivo' and res['synced'][0] == (5.0, 'Línea uno'), '.lrc local (mayúsculas incluidas)')
    (tmp / 'Solo Texto.mp3').write_bytes(b'x')
    (tmp / 'Solo Texto.txt').write_bytes('Hola\nmundo ñ'.encode('cp1252'))
    res = read_sidecar(tmp / 'Solo Texto.mp3')
    check(res and not res['synced'] and 'mundo ñ' in res['plain'], '.txt en cp1252')
    check(read_sidecar(tmp / 'Nada.mp3') is None, 'sin archivo de letra')

    # archivo de caché dañado no rompe nada
    cache._file('id:77').write_text('{no es json', encoding='utf-8')
    check(cache.get('id:77')[0] == 'miss', 'caché corrupta se ignora')

# ---- archivos locales con NOMBRE inútil: se identifican por las etiquetas internas
with tempfile.TemporaryDirectory() as tmp2:
    tmp2 = Path(tmp2)

    def song(name, **tags):
        path = tmp2 / name
        path.write_bytes(mp3_with_tags(**tags))
        return str(path)

    check(local_candidates(song('descarga (1).mp3', title='Canción de Prueba', artist='Banda Falsa')) == [('Banda Falsa', 'Canción de Prueba')], 'etiquetas con nombre inútil')
    check(local_candidates(song('cancion 1.mp3', title='Canción de Prueba (Official Video)', artist='Banda Falsa - Topic')) == [('Banda Falsa', 'Canción de Prueba')], 'etiquetas con ruido')
    check(local_candidates(song('x1.mp3', title='Banda Falsa - Canción de Prueba (Official MV)')) == [('Banda Falsa', 'Canción de Prueba')], 'título "Artista - Canción" sin artista')
    check(local_candidates(song('x2.mp3', title='Banda Falsa - Canción de Prueba', artist='CANAL VEVO')) == [('Banda Falsa', 'Canción de Prueba')], 'artista = canal de YouTube')
    check(local_candidates(song('x3.mp3', title='Canción de Prueba - Live at Estadio', artist='Banda Falsa')) == [('Banda Falsa', 'Canción de Prueba - Live at Estadio')], 'versión en vivo no se parte')
    check(local_candidates(song('Coldplay - Yellow.mp3', title='Track 01', artist='Unknown Artist')) == [('Coldplay', 'Yellow')], 'etiquetas genéricas se ignoran, vale el nombre')
    check(local_candidates(song('Banda Falsa - Canción de Prueba.mp3', title='Canción de Prueba', artist='Banda Falsa')) == [('Banda Falsa', 'Canción de Prueba')], 'etiqueta y nombre coinciden: una sola consulta')
    check(local_candidates(song('Otro - Nombre.mp3', title='Canción de Prueba', artist='Banda Falsa')) == [('Banda Falsa', 'Canción de Prueba'), ('Otro', 'Nombre')], 'etiquetas primero, nombre de respaldo')
    check(local_candidates(song('descarga_1.mp3')) == [], 'sin etiquetas y nombre inútil: nada que buscar')
    check(local_candidates(song('descarga 2.mp3', title='1999', artist='Banda Falsa')) == [('Banda Falsa', '1999')], 'título numérico válido en etiquetas')
    check(local_candidates(song('descarga 3.mp3', title='Track 03', artist='Unknown Artist')) == [], 'todo genérico')
    check(track_query({'path': song('descarga_1.mp3')})['title'] == 'descarga 1', 'se muestra algo aunque no haya datos')

    # de principio a fin: "descarga 1.mp3" con etiquetas encuentra la letra sin que el usuario escriba nada
    cache2 = LyricsCache(tmp2 / 'c')
    fetch2 = FakeLrclib()
    res, origin = lookup({'id': 'local-d', 'path': song('descarga 1.mp3', title='Canción de Prueba', artist='Banda Falsa'), 'duration': 200}, fetch2, cache2)
    check(res and res['id'] == 1 and res['synced'] and origin == 'internet', 'letra encontrada solo con etiquetas')
    # si las etiquetas fallan, prueba con el nombre del archivo
    res, origin = lookup({'id': 'local-e', 'path': song('Banda Falsa - Canción de Prueba.mp3', title='Titulo Equivocado', artist='Nadie')}, FakeLrclib(), cache2)
    check(res and res['id'] == 1, 'cae al nombre del archivo si las etiquetas no dan resultado')
    # sin nada útil: no hace peticiones inútiles
    quiet = FakeLrclib()
    res, origin = lookup({'id': 'local-f', 'path': song('descarga_1.mp3')}, quiet, cache2)
    check(res is None and quiet.calls == [], 'sin datos no consulta internet')

print('OK: motor de letras (nombres de archivo, LRC, coincidencias, caché, .lrc, sin conexión).')
