
import sys

current_word = None
count = 0

for line in sys.stdin:
    word, value = line.strip().split("\t", 1)
    value = int(value)

    if word == current_word:
        count += value
    else:
        if current_word is not None:
            print(f"{current_word}\t{count}")

        current_word = word
        count = value

if current_word is not None:
    print(f"{current_word}\t{count}")
