t = send(x)
x = x
wait(t)
# Why: writing the same bytes back is still a write; values are ignored (accepted false alarm,
#   proposal Section 5).
