import sys
import re

for line in sys.stdin:
    words = re.findall(r"[a-zA-Z0-9_]+", line.lower())

    for word in words:
        print(f"{word}\t1")
