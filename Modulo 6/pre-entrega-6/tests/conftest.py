"""Los tests usan modelos explícitamente simulados y no admiten conexiones externas."""

import ipaddress
import socket

import pytest


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    original = socket.socket.connect

    def local_connect(sock, address):
        if isinstance(address, tuple):
            try:
                local = ipaddress.ip_address(address[0]).is_loopback
            except ValueError:
                local = address[0] == "localhost"
            if not local:
                raise AssertionError("Red externa bloqueada en los tests locales.")
        return original(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_connect)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
