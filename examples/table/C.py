t = send(x)
u = send(x)
# Why: two sends may read the same buffer; nothing is written.
