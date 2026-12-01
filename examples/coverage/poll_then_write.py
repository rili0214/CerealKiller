t = send(x)
while not done(t):
    pass
x = 1
# Why: the loop exits only when done(t) is true, so x is no longer in flight.
