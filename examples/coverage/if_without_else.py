t = send(x)
if maybe():
    wait(t)
x = 1
# Why: a missing else is an empty block; when maybe() is false nothing waits before the write.
