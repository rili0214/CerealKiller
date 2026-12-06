t = send(x)
u = send(y)
wait(u)
wait(t)
t = send(x)
x = 1
# Why: both waits need a NIC step, and the write comes during the second send of x.
