u = send(x)
t = send(y)
wait(t)
wait(u)
u = send(x)
x = 1
# Why: NIC steps are tried in token order, so t comes before u.
