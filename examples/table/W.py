t = send(x)
u = send(x)
wait(t)
x = 1
# Why: waiting for t does not cover u, which may still read x.
