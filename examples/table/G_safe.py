t = send(x)
if done(t):
    x = 1
else:
    pass
# Why: the write happens only when done(t) is true, i.e. when the NIC is done with x.
