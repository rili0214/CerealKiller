t = send(x)
u = send(y)
if done(t) or done(u):
    x = 1
# Why: the or is true as soon as u is done, while t may still read x.
