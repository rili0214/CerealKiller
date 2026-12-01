while True:
    t = send(x)
    wait(t)
    x = 1
# Why: each reply buffer is written only after the previous send was waited for.
