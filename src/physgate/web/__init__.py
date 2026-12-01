"""What a web-enabled session may reach: one reading of a URL, and the block lists judged on it.

Only one kind of session is ever given the web, and it is held to a deny list in three places:
before a fetch leaves, at the proxy that records every request, and after each turn on what a
search showed. All three compare the one normal form :mod:`.blocklist` gives, so no spelling is
read one way by one of them and another way by the next.

What this package owns: the normal form of a URL, a host, an address and a search text; the
form of a block list and the operator's own list; the judgement. What it does not own: asking
a tool call for its URL (the hook), resolving a name or making a request (the proxy), reading a
turn's results (the audit), or the lists an evaluation supplies for its own runs.
"""
