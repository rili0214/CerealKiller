wait(t)
t = send(x)
x = 1
# Why: wait(t) does nothing when t was never sent, so the bad write is reached.
