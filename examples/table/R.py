t = send(x)
t = send(y)
# Why: token t is reused while its first send may still be in flight.
