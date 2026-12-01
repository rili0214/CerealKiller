t = send(x)
u = send(x)
wait(t)
x = 1
# Why: waiting for t does not cover u, which may still read x. The proposal printed 'run 1, 2, 3,
#   4'; wait(t) can only return after 'NIC t' (docs/semantics.md section 13).
