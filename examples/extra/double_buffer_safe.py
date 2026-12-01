t = send(x)
while True:
    y = 1
    u = send(y)
    wait(t)
    x = 1
    t = send(x)
    wait(u)
# Why: each buffer is written only after waiting for the send that reads it.
