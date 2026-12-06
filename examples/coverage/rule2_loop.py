while maybe():
    t = send(x)
# Why: the second round sends with t while the first send may still be in flight.
