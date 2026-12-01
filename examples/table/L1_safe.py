while maybe():
    x = 1
    t = send(x)
    wait(t)
# Why: waiting at the end of each round makes the next write safe.
