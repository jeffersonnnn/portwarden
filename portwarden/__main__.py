"""Allow ``python -m portwarden`` invocation."""

import sys

from portwarden.cli import main

if __name__ == "__main__":
    sys.exit(main())
