"""Lector de etiquetas de audio (título, artista, álbum) en Python puro.

Sin dependencias: no hace falta instalar `mutagen`. Soporta MP3 (ID3v2.2/2.3/2.4 e ID3v1),
M4A/MP4 (átomos ilst) y OGG Vorbis/Opus (comentarios). Nunca lanza errores: si algo no se
puede leer, devuelve campos vacíos.
"""
import struct
from pathlib import Path

MAX_TEXT_FRAME = 64 * 1024          # tamaño máximo de un campo de texto
MAX_TAG_BYTES = 16 * 1024 * 1024    # tope para etiquetas con "unsynchronisation"
_FIELDS = ('title', 'artist', 'album')
_CACHE = {}


def read_tags(path):
    """Devuelve {'title','artist','album'}; cadenas vacías si no hay datos."""
    empty = {key: '' for key in _FIELDS}
    try:
        file_path = Path(path)
        stat = file_path.stat()
        cache_key = (str(file_path), stat.st_mtime_ns, stat.st_size)
        if cache_key in _CACHE:
            return dict(_CACHE[cache_key])
        with open(file_path, 'rb') as handle:
            head = handle.read(12)
            handle.seek(0)
            if head[:3] == b'ID3':
                found = _id3v2(handle)
            elif head[4:8] == b'ftyp':
                found = _mp4(handle, stat.st_size)
            elif head[:4] == b'OggS':
                found = _ogg(handle)
            else:
                found = {}
            if not found.get('title'):
                legacy = _id3v1(handle)
                found = {**legacy, **{k: v for k, v in found.items() if v}}
        tags = {key: _tidy(found.get(key, '')) for key in _FIELDS}
    except Exception:
        return empty
    if len(_CACHE) > 2000:
        _CACHE.clear()
    _CACHE[cache_key] = dict(tags)
    return tags


# ----------------------------------------------------------------------------- texto
def _tidy(text):
    text = _fix_mojibake((text or '').replace('\ufeff', '').replace('\x00', ' '))
    return ' '.join(text.split())


def _fix_mojibake(text):
    """Repara UTF-8 mal guardado como Latin-1 ("Ã±" -> "ñ"), muy común en etiquetas viejas."""
    if any(mark in text for mark in ('Ã', 'Â', 'â€')):
        try:
            repaired = text.encode('cp1252').decode('utf-8')
            return repaired
        except (UnicodeEncodeError, UnicodeDecodeError):
            try:
                return text.encode('latin-1').decode('utf-8')
            except (UnicodeEncodeError, UnicodeDecodeError):
                return text
    return text


def _decode_legacy(raw):
    for encoding in ('utf-8', 'cp1252'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode('latin-1', errors='replace')


def _decode_id3_text(body):
    if not body:
        return ''
    encoding, data = body[0], body[1:]
    try:
        if encoding == 0:
            text = data.decode('latin-1')
        elif encoding == 1:
            if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
                text = data.decode('utf-16')
            else:
                text = data.decode('utf-16-le')
        elif encoding == 2:
            text = data.decode('utf-16-be')
        else:
            text = data.decode('utf-8')
    except UnicodeDecodeError:
        text = data.decode('latin-1', errors='replace')
    return text.split('\x00')[0]


# ------------------------------------------------------------------------------ ID3
def _synchsafe(raw):
    return (raw[0] << 21) | (raw[1] << 14) | (raw[2] << 7) | raw[3]


def _id3v2(handle):
    header = handle.read(10)
    if len(header) < 10 or header[:3] != b'ID3':
        return {}
    major, flags, size = header[3], header[5], _synchsafe(header[6:10])
    if major not in (2, 3, 4):
        return {}
    wanted = ({'TIT2': 'title', 'TPE1': 'artist', 'TALB': 'album'} if major > 2
              else {'TT2': 'title', 'TP1': 'artist', 'TAL': 'album'})
    id_len, head_len = (3, 6) if major == 2 else (4, 10)

    if flags & 0x80 and major < 4:                 # "unsynchronisation" de toda la etiqueta
        if size > MAX_TAG_BYTES:
            return {}
        return _scan_frames(_Memory(handle.read(size).replace(b'\xff\x00', b'\xff')), size, major, flags,
                            wanted, id_len, head_len)
    return _scan_frames(handle, size, major, flags, wanted, id_len, head_len)


class _Memory:
    """Mismo trato que un archivo, sobre bytes ya leídos."""
    def __init__(self, data):
        self.data, self.pos = data, 0

    def read(self, count):
        chunk = self.data[self.pos:self.pos + count]
        self.pos += len(chunk)
        return chunk

    def skip(self, count):
        self.pos += count


class _Stream:
    def __init__(self, handle):
        self.handle = handle

    def read(self, count):
        return self.handle.read(count)

    def skip(self, count):
        self.handle.seek(count, 1)


def _scan_frames(source, size, major, flags, wanted, id_len, head_len):
    stream = source if isinstance(source, _Memory) else _Stream(source)
    consumed, out = 0, {}
    if flags & 0x40 and major in (3, 4):           # cabecera extendida
        raw = stream.read(4)
        extended = _synchsafe(raw) if major == 4 else struct.unpack('>I', raw)[0] + 4
        stream.skip(max(0, extended - 4)); consumed += max(extended, 4)
    while consumed + head_len <= size and len(out) < len(wanted):
        header = stream.read(head_len)
        if len(header) < head_len or header[0] == 0:       # relleno al final de la etiqueta
            break
        frame_id = header[:id_len].decode('latin-1')
        if major == 2:
            frame_size = int.from_bytes(header[3:6], 'big')
        elif major == 3:
            frame_size = struct.unpack('>I', header[4:8])[0]
        else:
            frame_size = _synchsafe(header[4:8])
        frame_flags = header[8:10] if major > 2 else b'\x00\x00'
        consumed += head_len + frame_size
        key = wanted.get(frame_id)
        skip_frame = (major == 3 and frame_flags[1] & 0xC0) or (major == 4 and frame_flags[1] & 0x0C)
        if key and key not in out and 0 < frame_size <= MAX_TEXT_FRAME and not skip_frame:
            body = stream.read(frame_size)
            if major == 4 and frame_flags[1] & 0x01:       # indicador de longitud de datos
                body = body[4:]
            if major == 4 and frame_flags[1] & 0x02:       # unsynchronisation por frame
                body = body.replace(b'\xff\x00', b'\xff')
            out[key] = _decode_id3_text(body)
        else:
            stream.skip(frame_size)
    return out


def _id3v1(handle):
    handle.seek(0, 2)
    if handle.tell() < 128:
        return {}
    handle.seek(-128, 2)
    block = handle.read(128)
    if block[:3] != b'TAG':
        return {}

    def field(raw):
        return _decode_legacy(raw.split(b'\x00')[0]).strip()
    return {'title': field(block[3:33]), 'artist': field(block[33:63]), 'album': field(block[63:93])}


# ------------------------------------------------------------------------------ MP4
def _mp4(handle, file_size):
    def atoms(start, end):
        position = start
        while position + 8 <= end:
            handle.seek(position)
            header = handle.read(8)
            if len(header) < 8:
                return
            size, kind, header_len = struct.unpack('>I', header[:4])[0], header[4:8], 8
            if size == 1:
                size, header_len = struct.unpack('>Q', handle.read(8))[0], 16
            elif size == 0:
                size = end - position
            if size < header_len:
                return
            yield kind, position + header_len, min(position + size, end)
            position += size

    def find(path, start, end):
        for kind, content_start, content_end in atoms(start, end):
            if kind != path[0]:
                continue
            if len(path) == 1:
                return content_start, content_end
            found = find(path[1:], content_start + (4 if kind == b'meta' else 0), content_end)
            if found:
                return found
        return None

    wanted = {b'\xa9nam': 'title', b'\xa9ART': 'artist', b'\xa9alb': 'album'}
    ilst = find([b'moov', b'udta', b'meta', b'ilst'], 0, file_size)
    out = {}
    if not ilst:
        return out
    for kind, start, end in atoms(*ilst):
        key = wanted.get(kind)
        if not key:
            continue
        for sub_kind, data_start, data_end in atoms(start, end):
            if sub_kind == b'data' and 8 < data_end - data_start <= MAX_TEXT_FRAME:
                handle.seek(data_start)
                out[key] = handle.read(data_end - data_start)[8:].decode('utf-8', errors='replace')
                break
    return out


# ------------------------------------------------------------------------------ OGG
def _ogg(handle):
    handle.seek(0)
    data = handle.read(256 * 1024)
    for marker in (b'\x03vorbis', b'OpusTags'):
        index = data.find(marker)
        if index >= 0:
            position = index + len(marker)
            break
    else:
        return {}
    wanted = {'TITLE': 'title', 'ARTIST': 'artist', 'ALBUM': 'album'}
    out = {}
    try:
        vendor = struct.unpack('<I', data[position:position + 4])[0]
        position += 4 + vendor
        count = struct.unpack('<I', data[position:position + 4])[0]
        position += 4
        for _ in range(min(count, 256)):
            length = struct.unpack('<I', data[position:position + 4])[0]
            position += 4
            entry = data[position:position + length].decode('utf-8', errors='replace')
            position += length
            name, _, value = entry.partition('=')
            key = wanted.get(name.upper())
            if key and key not in out:
                out[key] = value
    except struct.error:
        pass
    return out
