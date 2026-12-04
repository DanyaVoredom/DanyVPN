#!/usr/bin/env python3
import sys

import subs


def main():
    added = subs.sync_all_inbounds()
    print("client_inbounds synced: %d" % added)
    return 0


if __name__ == "__main__":
    sys.exit(main())
