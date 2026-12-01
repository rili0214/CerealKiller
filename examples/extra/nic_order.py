u = send(x)
t = send(y)
wait(t)
wait(u)
u = send(x)
x = 1
# Why: pins the order of NIC steps: tokens are ordered by name (t before u), not by first
#   appearance.
