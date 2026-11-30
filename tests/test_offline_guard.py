import socket
from model_monitor.cli import offline_guard,NetworkDisabledError

def test_offline_guard_denies_socket_creation():
 with offline_guard():
  try: socket.socket()
  except NetworkDisabledError: pass
  else: raise AssertionError("network socket should be blocked")

def test_offline_guard_restores_socket():
 before=socket.socket
 with offline_guard(): pass
 assert socket.socket is before
