t = send(x)
if done(t):
    u = send(y)
u = send(y)
# Why: the NIC can finish t right before the test on line 2; then u is sent twice. Catches tools
#   that take no NIC step before tests.
