while maybe():
    x = 1
    t = send(x)
# Why: the second round writes x while the first send may still be in flight.
