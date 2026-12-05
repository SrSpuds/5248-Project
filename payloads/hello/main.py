"""Sample hidden program locked inside the demo vault."""

import sys

from secret_message import MESSAGE  # payloads can have several files


def greet(name: str = "Math 5248") -> str:
    return f"Hello, {name}! {MESSAGE}"


if __name__ == "__main__":
    print(greet(*sys.argv[1:2]))
