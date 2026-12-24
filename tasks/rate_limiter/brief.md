# Add rate limiting to the orders API

Clients are overloading the orders API. Add rate limiting so that
no client can send more than 100 requests per minute.

Keep all limiter state in the provided `Store`. Do not edit `store.py`.
The server handles requests on multiple threads.
