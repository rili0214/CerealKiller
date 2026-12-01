t = send(x)
while True:
    y = 1
    u = send(y)
    wait(u)
    x = 1
    t = send(x)
# Why: the loop waits for the wrong token (u instead of t) before writing x.
