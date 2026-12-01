t = send(x)
while not done(t):
    u = send(y)
y = 1
# Why: a rule-1 run exists (1, 2, 3, NIC t, 2, 4) but the rule-2 run is shorter; the reported rule
#   is the rule of the printed run.
