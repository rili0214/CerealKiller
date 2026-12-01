t = send(x)
if i < n:
    wait(t)
else:
    pass
if i < n:
    x = 1
# Why: the same data condition is read as two independent maybe() tests (proposal Section 5 false
#   alarm); notes for lines 2 and 6 go to stderr.
