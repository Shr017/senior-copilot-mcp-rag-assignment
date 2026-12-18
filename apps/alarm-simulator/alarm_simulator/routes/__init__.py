"""HTTP route handlers, one module per resource.

Handlers are thin: they turn the request into a query on the repository, call
one analytics function and wrap the result in its response model.
"""
