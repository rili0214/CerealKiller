t = send(x)
if maybe():
    wait(t)
x = 1
# Why: when maybe() is false, nothing waits before the write.
