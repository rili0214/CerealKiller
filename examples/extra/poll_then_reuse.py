t = send(x)
while not done(t):
    pass
t = send(y)
x = 1
# Why: after the loop t is fin(x); sending again with t is allowed (Table 3 cell send@fin) and x is
#   no longer in flight.
