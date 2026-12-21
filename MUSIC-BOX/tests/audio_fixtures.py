"""Ayudas para crear archivos MP3 mínimos con etiquetas ID3v2.4 en las pruebas."""
import struct

AUDIO = b'\xff\xfb\x40\xc0' + b'\x00' * 400


def synchsafe(n):
    return bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127])


def frame(fid, text, encoding=3, major=4):
    codecs = {0: 'latin-1', 1: 'utf-16', 2: 'utf-16-be', 3: 'utf-8'}
    body = bytes([encoding]) + text.encode(codecs[encoding])
    if major == 2:
        return fid.encode() + len(body).to_bytes(3, 'big') + body
    size = synchsafe(len(body)) if major == 4 else struct.pack('>I', len(body))
    return fid.encode() + size + b'\x00\x00' + body


def id3(frames, major=4, flags=0, padding=0, extra=b''):
    body = extra + b''.join(frames) + b'\x00' * padding
    return b'ID3' + bytes([major, 0, flags]) + synchsafe(len(body)) + body


def mp3_with_tags(title='', artist='', album=''):
    frames = [frame(k, v) for k, v in (('TIT2', title), ('TPE1', artist), ('TALB', album)) if v]
    return (id3(frames) if frames else b'') + AUDIO
