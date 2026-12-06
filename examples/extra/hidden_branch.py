t = send(x)
u = send(x)
if maybe():
    wait(t)
    x = 1
else:
    y = 1
    y = 2
    x = 3
# Why: both branches fail after six steps; the true branch is reported.
