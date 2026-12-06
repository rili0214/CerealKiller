while True:
    t = send(x)
    wait(t)
    x = 1
# Why: x is written only after the previous send was waited for.
