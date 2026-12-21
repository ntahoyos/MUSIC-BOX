"""Pruebas del lector de etiquetas (sin dependencias). Ejecutar: python tests/tags_test.py"""
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from musicbox.tags import read_tags

EMPTY = {'title': '', 'artist': '', 'album': ''}
from audio_fixtures import AUDIO, frame, id3, synchsafe


def check(condition, message):
    assert condition, message


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)

    def write(name, data):
        path = tmp / name
        path.write_bytes(data)
        return path

    # ID3v2.4 UTF-8
    t = read_tags(write('a.mp3', id3([frame('TIT2', 'Dynamite'), frame('TPE1', 'BTS'), frame('TALB', 'BE')]) + AUDIO))
    check(t == {'title': 'Dynamite', 'artist': 'BTS', 'album': 'BE'}, f'v2.4 utf8 {t}')

    # ID3v2.3 UTF-16 con BOM y acentos
    t = read_tags(write('b.mp3', id3([frame('TIT2', 'Canción ñandú', 1, 3), frame('TPE1', 'Dúo', 1, 3)], major=3) + AUDIO))
    check(t['title'] == 'Canción ñandú' and t['artist'] == 'Dúo', f'v2.3 utf16 {t}')

    # ID3v2.4 UTF-16BE y varios valores separados por nulo (se toma el primero)
    raw = bytes([2]) + 'Uno'.encode('utf-16-be') + b'\x00\x00' + 'Dos'.encode('utf-16-be')
    block = b'TIT2' + synchsafe(len(raw)) + b'\x00\x00' + raw
    check(read_tags(write('c.mp3', id3([block]) + AUDIO))['title'] == 'Uno', 'utf16be multivalor')

    # ID3v2.2 (ids de 3 letras)
    t = read_tags(write('d.mp3', id3([frame('TT2', 'Viejo', 0, 2), frame('TP1', 'Clásico', 0, 2)], major=2) + AUDIO))
    check(t['title'] == 'Viejo' and t['artist'] == 'Clásico', f'v2.2 {t}')

    # relleno, cabecera extendida y un frame grande (portada) que debe saltarse sin leerlo
    cover = b'APIC' + synchsafe(3_000_000) + b'\x00\x00' + b'\x00' * 3_000_000
    ext = synchsafe(6) + b'\x01\x00'
    t = read_tags(write('e.mp3', id3([cover, frame('TIT2', 'Tras la portada'), frame('TPE1', 'Artista')],
                                     flags=0x40, padding=500, extra=ext) + AUDIO))
    check(t['title'] == 'Tras la portada' and t['artist'] == 'Artista', f'portada + ext {t}')

    # ID3v1 al final del archivo (sin ID3v2)
    v1 = b'TAG' + b'Old Tag'.ljust(30, b'\x00') + 'Viejo Artísta'.encode('cp1252').ljust(30, b'\x00') + b'Disco'.ljust(30, b'\x00') + b'\x00' * 35
    t = read_tags(write('f.mp3', AUDIO + v1))
    check(t['title'] == 'Old Tag' and t['artist'] == 'Viejo Artísta' and t['album'] == 'Disco', f'v1 {t}')

    # mojibake (UTF-8 guardado como Latin-1) se repara
    t = read_tags(write('g.mp3', id3([frame('TIT2', 'ConciÃ³n', 0, 3)], major=3) + AUDIO))
    check(t['title'] == 'Conción', f'mojibake {t["title"]!r}')

    # frame comprimido/encriptado se ignora sin romper
    bad = b'TIT2' + struct.pack('>I', 6) + b'\x00\x80' + b'\x00abcde'
    check(read_tags(write('h.mp3', id3([bad, frame('TPE1', 'Ok', 0, 3)], major=3) + AUDIO))['artist'] == 'Ok', 'frame comprimido')

    # archivos rotos o raros: nunca lanzan error
    check(read_tags(write('i.mp3', b'')) == EMPTY, 'vacío')
    check(read_tags(write('j.mp3', b'ID3')) == EMPTY, 'cabecera truncada')
    check(read_tags(write('k.mp3', b'ID3\x04\x00\x00' + synchsafe(10_000) + b'TIT2')) == EMPTY, 'etiqueta truncada')
    check(read_tags(write('l.mp3', b'ID3\x09\x00\x00' + synchsafe(10))) == EMPTY, 'versión desconocida')
    check(read_tags(write('m.wav', b'RIFF' + b'\x00' * 100)) == EMPTY, 'wav sin etiquetas')
    check(read_tags(tmp / 'no_existe.mp3') == EMPTY, 'archivo inexistente')
    check(read_tags(write('n.m4a', b'\x00\x00\x00\x08ftyp')) == EMPTY, 'mp4 truncado')
    check(read_tags(write('o.ogg', b'OggS' + b'\x00' * 50 + b'\x03vorbis' + b'\xff' * 10)) == EMPTY, 'ogg truncado')

    # caché por fecha de modificación: si el archivo cambia, se vuelve a leer
    path = write('p.mp3', id3([frame('TIT2', 'Primero')]) + AUDIO)
    check(read_tags(path)['title'] == 'Primero', 'primera lectura')
    path.write_bytes(id3([frame('TIT2', 'Segundo!!')]) + AUDIO)
    check(read_tags(path)['title'] == 'Segundo!!', 'la caché detecta cambios')

    # ---- archivos REALES creados con ffmpeg (solo si está instalado)
    if shutil.which('ffmpeg'):
        def make(name, *args):
            out = tmp / name
            subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=duration=1', *args, str(out)], check=True)
            return out
        meta = ['-metadata', 'title=Butter ñandú', '-metadata', 'artist=BTS', '-metadata', 'album=Álbum']
        for name, extra in (('real23.mp3', ['-id3v2_version', '3']), ('real24.mp3', ['-id3v2_version', '4']),
                            ('real.m4a', []), ('real.ogg', [])):
            t = read_tags(make(name, *meta, *extra))
            check(t == {'title': 'Butter ñandú', 'artist': 'BTS', 'album': 'Álbum'}, f'{name}: {t}')
        check(read_tags(make('real_sin_tags.mp3', '-map_metadata', '-1')) == EMPTY, 'mp3 real sin etiquetas')
        print('OK: lector de etiquetas (sintéticas + archivos reales mp3/m4a/ogg de ffmpeg).')
    else:
        print('OK: lector de etiquetas (sintéticas; ffmpeg no instalado, se omitieron los archivos reales).')
