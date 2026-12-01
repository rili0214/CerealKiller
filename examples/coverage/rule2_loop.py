while maybe():
    t = send(x)
# Why: the second iteration sends with t while the first send may be in flight.
