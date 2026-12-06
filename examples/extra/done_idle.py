u = send(x)
if done(t):
    wait(u)
else:
    pass
x = 1
# Why: done(t) is true when t was never sent, so the else branch cannot run.
