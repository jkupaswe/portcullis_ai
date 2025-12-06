import pytest
from src.server.mcp_server import MCPServer

@pytest.fixture
def client():
    server = MCPServer()
    server.start()
    yield server
    server.stop()

def test_server_initialization(client):
    assert client is not None
    assert client.is_running() is True

def test_handle_request(client):
    response = client.handle_request({"query": "test"})
    assert response is not None
    assert "result" in response

def test_server_shutdown(client):
    client.stop()
    assert client.is_running() is False