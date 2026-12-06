t = send(x)
while not done(t):
    pass
t = send(y)
x = 1
# Why: after the loop the NIC is done with x, so t can be reused and x written.
