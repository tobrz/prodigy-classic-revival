__version__ = "0.2.0"

import warnings as _warnings

# asyncssh still references DSA types at import time; the warning is noise for operators.
_warnings.filterwarnings("ignore", message=".*DSA is deprecated.*")
