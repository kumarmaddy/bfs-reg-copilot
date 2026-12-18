"""A standing check that the running service still answers well (slice 4-8c).

Health numbers say the service is fast and reachable. They cannot say it is still *right*. The
canary sends a small, fixed set of questions with known good behaviour to the running service on a
schedule and reports what happened as metrics.
"""
