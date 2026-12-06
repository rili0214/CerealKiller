t = send(x)
if maybe():
    x = 1
else:
    t = send(y)
# Why: both branches fail after three steps; the true branch is reported.
