__version__ = "0.1.0"

import warnings as _warnings

# asyncssh still references DSA types at import time; the warning is noise for operators.
_warnings.filterwarnings("ignore", message=".*DSA is deprecated.*")
