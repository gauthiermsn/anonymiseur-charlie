"""Coupe l'accès réseau de Python pendant un test, et note chaque tentative.

    with bloquer_reseau() as tentatives:
        ...            # toute connexion lève AccesReseauInterdit
    assert not tentatives
"""

import socket
from contextlib import contextmanager


class AccesReseauInterdit(OSError):
    """Une connexion réseau a été tentée alors que le traitement doit rester local."""


@contextmanager
def bloquer_reseau():
    tentatives: list[str] = []
    originaux = {
        "connect": socket.socket.connect,
        "connect_ex": socket.socket.connect_ex,
        "getaddrinfo": socket.getaddrinfo,
        "create_connection": socket.create_connection,
    }

    def refuser(nom):
        def _refus(*args, **kwargs):
            cible = args[1] if nom in ("connect", "connect_ex") and len(args) > 1 else args[:1]
            tentatives.append(f"{nom} {cible!r}")
            raise AccesReseauInterdit(f"Accès réseau interdit ({nom} {cible!r})")
        return _refus

    socket.socket.connect = refuser("connect")
    socket.socket.connect_ex = refuser("connect_ex")
    socket.getaddrinfo = refuser("getaddrinfo")
    socket.create_connection = refuser("create_connection")
    try:
        yield tentatives
    finally:
        socket.socket.connect = originaux["connect"]
        socket.socket.connect_ex = originaux["connect_ex"]
        socket.getaddrinfo = originaux["getaddrinfo"]
        socket.create_connection = originaux["create_connection"]
