import socket

def offline(method):
    def check(sock, *args, **kwargs):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise OSError("T157 offline replay")
        return method(sock, *args, **kwargs)
    return check

socket.socket.connect = offline(socket.socket.connect)
socket.socket.connect_ex = offline(socket.socket.connect_ex)

def no_dns(*args, **kwargs):
    raise OSError("T157 offline replay prohibits DNS")

socket.getaddrinfo = no_dns
