t = send(x)
u = send(y)
wait(u)
wait(t)
t = send(x)
x = 1
# Why: pins the tie-break: the printed run is the least step sequence, not 'NIC steps as late as
#   possible'.
