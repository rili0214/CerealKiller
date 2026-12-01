t = send(x)
u = send(x)
if maybe():
    wait(t)
    x = 1
else:
    y = 1
    y = 2
    x = 3
# Why: pins the tie-break on step sequences: the true branch of line 3 wins although the run 1, 2,
#   3, 7, 8, 9 has smaller printed line numbers.
