"""The asset-agnostic core: cash flows, discounting, ranking, sensitivity,
and explanation. Nothing in this package is allowed to import from
truecost.leases (or any future truecost.condos / truecost.land) - if code
here needs to know what kind of asset it's dealing with, it belongs in an
adapter package instead.
"""
