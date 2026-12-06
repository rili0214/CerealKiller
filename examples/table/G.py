t = send(x)
if done(t):
    pass
else:
    x = 1
# Why: when done(t) is false, the else branch writes x while the NIC may still read it.
