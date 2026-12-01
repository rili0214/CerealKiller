wait(t)
t = send(x)
x = 1
# Why: wait(t) on an idle token does nothing, so the bad write is reached. Pins Table 3 cell
#   wait@idle.
