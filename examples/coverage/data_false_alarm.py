t = send(x)
if i < n:
    wait(t)
else:
    pass
if i < n:
    x = 1
# Why: i < n is read as maybe() each time, so the two tests may differ (a false alarm).
