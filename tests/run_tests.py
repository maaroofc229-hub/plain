#!/usr/bin/env python3
"""
Tests for the Plain interpreter.

    python3 tests/run_tests.py

Two kinds of test:

  * programs that should run, with the exact output they should produce
  * programs that should be refused, with the phrase the error must contain
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PLAIN = os.path.join(ROOT, "plain.py")
EXAMPLES = os.path.join(ROOT, "examples")
PYTHON = sys.executable


RUNS = [
    (
        "hello.plain",
        "Ada\n",
        "What is your name? Hello, Ada\n"
        "This program can only read and write the screen,\n"
        "and it says so in the line above `function main`.\n",
    ),
    (
        "fizzbuzz.plain",
        "",
        "1\n2\nFizz\n4\nBuzz\nFizz\n7\n8\nFizz\nBuzz\n"
        "11\nFizz\n13\n14\nFizzBuzz\n",
    ),
    (
        "grades.plain",
        "",
        "Average score: 88.5\nHello, Ada\nHello, Grace\nHello, Alan\n",
    ),
    (
        "primes.plain",
        "",
        "2\n3\n5\n7\n11\n13\n17\n19\n23\n29\n",
    ),
    (
        "lists.plain",
        "",
        "[6, 2, 8, 2, 10]\n14\n3\n4\n4\n7\n3\n",
    ),
    (
        "math.plain",
        "",
        "14\n1\n2.5\n3.3333333333333335\n7\n3\n1\n"
        "0.30000000000000004\nfalse\n9007199254740993\n",
    ),
    (
        "guess.plain",
        "5\n9\n7\n",
        "I am thinking of a number between 1 and 10.\n"
        "Your guess? Too low.\n"
        "Your guess? Too high.\n"
        "Your guess? Correct in 3 tries.\n",
    ),
]


REFUSALS = [
    ("errors/precedence.plain", "'*' is mixed with '+' or '-'"),
    ("errors/effects.plain", "but its signature does not say so"),
    ("errors/truthiness.plain", "must be true or false"),
    ("errors/discard.plain", "throws it away"),
    ("errors/shadow.plain", "already means something here"),
    ("errors/argument.plain", "has no argument called 'amount'"),
    ("errors/type.plain", "wants 'n' to be a number"),
    ("errors/missing_give.plain", "can finish without one"),
    ("errors/emptylist.plain", "cannot tell what kind of thing"),
    ("errors/divide.plain", "cannot divide by zero"),
]


def run(path, stdin):
    return subprocess.run(
        [PYTHON, PLAIN, "run", path],
        input=stdin,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )


# Programs whose effects map must read exactly this way.
EFFECT_MAPS = [
    (
        "primes.plain",
        ["is_prime(n: number) gives bool",
         "touches nothing outside itself"],
    ),
    (
        "guess.plain",
        ["main() gives nothing, reads screen, writes screen",
         "reads screen, writes screen"],
    ),
]


def main():
    passed = 0
    failed = 0

    for name, stdin, expected in RUNS:
        path = os.path.join(EXAMPLES, name)
        result = run(path, stdin)
        if result.returncode != 0:
            failed += 1
            print("FAIL %s: exit %d\n%s" % (name, result.returncode, result.stderr))
            continue
        if result.stdout != expected:
            failed += 1
            print("FAIL %s: output did not match" % name)
            print("  expected: %r" % expected)
            print("  actual:   %r" % result.stdout)
            continue
        passed += 1
        print("ok   %s runs and prints what it should" % name)

    for name, phrase in REFUSALS:
        path = os.path.join(EXAMPLES, name)
        result = run(path, "")
        if result.returncode != 1:
            failed += 1
            print("FAIL %s: expected to be refused, exit was %d"
                  % (name, result.returncode))
            continue
        if phrase not in result.stderr:
            failed += 1
            print("FAIL %s: refusal did not mention %r" % (name, phrase))
            print(result.stderr)
            continue
        passed += 1
        print("ok   %s is refused, and says why" % name)

    for name, expected in EFFECT_MAPS:
        path = os.path.join(EXAMPLES, name)
        result = subprocess.run(
            [PYTHON, PLAIN, "effects", path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
        missing = [phrase for phrase in expected if phrase not in result.stdout]
        if missing:
            failed += 1
            print("FAIL %s: effects map is missing %r" % (name, missing))
            print(result.stdout)
            continue
        passed += 1
        print("ok   %s says which lines touch the world" % name)

    print()
    print("%d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
