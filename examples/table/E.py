t = send(x)
x = 1
while True:
    pass
# Why: the bad write comes before the endless loop, so the loop does not hide it.
