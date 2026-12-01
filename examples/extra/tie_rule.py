t = send(x)
if maybe():
    x = 1
else:
    t = send(y)
# Why: both branches break a rule after 3 steps; the true branch comes first, so rule 1 is reported.
