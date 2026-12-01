t = send(x)
u = send(y)
if not (done(t) or done(u)):
    if done(t) and done(u):
        t = send(y)
        y = 1
# Why: both sends must finish between the tests on lines 3 and 4 (two NIC steps in one gap). Catches
#   a one-step pre_N and a send-at-fin bug.
