t = send(x)
wait(t)
x = 1
# Why: wait(t) returns only after the NIC is done with x, so the write is safe.
