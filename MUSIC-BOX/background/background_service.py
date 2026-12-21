
import json
import socket
import time

from jnius import autoclass


HOST = "127.0.0.1"
PORT = 43821


class BackgroundAudio:

    servicio_iniciado = False

    @classmethod
    def iniciar(cls, ruta, titulo="Music Box"):

        PythonActivity = autoclass(
            "org.kivy.android.PythonActivity"
        )

        # IMPORTANTE:
        # Cambiar este paquete si tu buildozer.spec
        # utiliza otro package.domain/package.name.
        ServiceMusic = autoclass(
            "org.musicbox.musicbox.ServiceMusic"
        )

        actividad = PythonActivity.mActivity

        ServiceMusic.start(actividad, "")

        cls.servicio_iniciado = True

        # Esperar a que el servicio abra su puerto
        for intento in range(20):
            try:
                cls.enviar("play", source=ruta)
                return True
            except OSError:
                time.sleep(0.25)

        return False

    @classmethod
    def enviar(cls, comando, **datos):

        mensaje = {
            "command": comando,
            **datos
        }

        cliente = socket.socket(
            socket.AF_INET,
            socket.SOCK_DGRAM
        )

        try:
            cliente.sendto(
                json.dumps(mensaje).encode("utf-8"),
                (HOST, PORT)
            )
        finally:
            cliente.close()

    @classmethod
    def pausar(cls):
        cls.enviar("pause")

    @classmethod
    def continuar(cls):
        cls.enviar("resume")

    @classmethod
    def detener(cls):
        cls.enviar("stop")
