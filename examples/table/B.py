t = send(x)
x = 1
# Why: the NIC may not have read x yet when line 2 writes it.
