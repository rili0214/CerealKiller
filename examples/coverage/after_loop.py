while maybe():
    if done(t):
        t = send(x)
    else:
        u = send(y)
y = 1
# Why: round 1 sends x, round 2 sends y, and then line 6 writes y.
