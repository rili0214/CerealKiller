t = send(x)
if done(t):
    x = 1
elif maybe():
    wait(t)
    x = 2
else:
    x = 3
# Why: the elif test has its own line (4); when both tests are false the else branch writes x.
