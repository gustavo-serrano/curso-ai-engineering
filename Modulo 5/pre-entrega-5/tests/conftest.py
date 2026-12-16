"""Las pruebas locales no permiten conexiones externas, incluso con claves en el entorno."""

import ipaddress
import socket

import pytest


@pytest.fixture(autouse=True)
def block_external_network(monkeypatch):
    connect = socket.socket.connect

    def local_connect(sock, address):
        if isinstance(address, tuple):
            try:
                local = ipaddress.ip_address(address[0]).is_loopback
            except ValueError:
                local = address[0] == "localhost"
            if not local:
                raise AssertionError("Las pruebas offline no pueden conectarse a Internet.")
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_connect)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
