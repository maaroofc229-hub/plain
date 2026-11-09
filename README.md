# Plain

A small language built to answer one question: **can a program be written so
that reading it is enough to know what it does?**

Plain is not a research language and not a useful one. It is an argument, made
runnable. Every rule in it exists to close one specific way that meaning
escapes the text.

```
program hello

function greet(name: text) gives text:
    give join(a is "Hello, ", b is name)
end

function main() gives nothing, reads screen, writes screen:
    let who be ask(prompt is "What is your name? ")
    show greet(name is who)
end
```

Nothing above is hidden. The effects are on the `main` line. The argument is
named at the call site. The type is written out. There is no operator to
misread, no implicit conversion, no exception waiting to jump out, no macro
that will rewrite the body, and no name that could mean something else.

---

## The channels, and what Plain does about each

| # | Channel | Status | How |
|---|---|---|---|
| 1 | **Rewrite** — text is transformed before it means anything | closed | No macros, no preprocessor, no decorators, no operator overloading |
| 2 | **Self-modification** — the program changes itself | closed | No `eval`, no reflection, no code generation, no monkey patching |
| 3 | **Context** — meaning lives in the environment | mostly closed | Every effect on the world is named in the signature and verified |
| 4 | **Execution model** — running order isn't reading order | closed | Top to bottom, left to right, blocks closed by `end`, no laziness, no backtracking |
| 5 | **Coercion** — values quietly become other values | closed | No truthiness. `as_text` and `as_number` are the only conversions, and you must write them |
| 6 | **Undefined behaviour** — the rules don't say | closed | Every case is defined or is a reported error. See the caveat below |
| 7 | **Planner** — the engine chooses how your text runs | closed | No precedence, no optimizer, no query planner. One obvious reading |
| 8 | **Insertion** — the compiler fills in what you left out | closed | Every argument named at every call site. No defaults, no inference |
| 9 | **Sharing** — two names, one thing | closed | No in-place mutation is expressible. `push` returns a new list |
| 10 | **Escape** — control leaves from somewhere you can't see | closed | No exceptions. `give` is the only way out of a function |
| 11 | **Interleaving** — two things happen at once | closed by omission | There is no concurrency at all |
| 12 | **Effects** — the name doesn't say what it touches | closed | Effects are part of the signature and transitively checked |
| 13 | **Reference** — which thing does this name mean? | closed | No shadowing, no `this`, one flat scope, type words are reserved |
| 14 | **Version drift** — the world moved on | not applicable | No libraries, no packages, no dependencies |

And a second, separate axis — **can you see the ideas in the text?**

Plain spends tokens on landmarks, because redundancy is not the enemy of
readability; ambiguity is. `end`, `then`, `otherwise`, `gives`, `becomes`,
`for each ... in` — none of these are needed by the parser. All of them help
an eye find its place.

---

## What it refuses to do

These are all refusals, not warnings. The program does not run.

**Mixed arithmetic precedence.** There is no precedence, so this is an error,
not a guess:

```
show 2 + 3 * 4
```

```
error: '*' is mixed with '+' or '-' with nothing to separate them
  hint: Plain reads strictly left to right and has no precedence, so write
        the grouping you mean. For example: a + (b * c)
```

**Chained comparison.** `a is b is c` is refused, because there are two ways
to read it and neither is more obvious.

**Truthiness.** A condition must be a `bool`. An empty list is not false.
Zero is not false. There is no such thing as a falsey value.

**An undeclared effect.**

```
error: 'shout' does writes screen but its signature does not say so
  hint: change the signature to:
        function shout(message: text) gives text, writes screen:
```

The effect is checked transitively, so a function that calls a function that
prints is caught too.

**A function that can finish without returning what it promised.**

```
error: 'sign' promises to give a text, but it can finish without one
```

**A discarded value.** If a call produces something and you drop it, you have
to write `ignore` and say that is what you meant.

**Reusing a name.** There is no shadowing anywhere. A `let` may not reuse a
name that is already live, and a value may not share a name with a function.

**An empty list literal.** `[]` has no element type and Plain will not guess
one. Use `push`, whose first item settles the question.

**A wrong or missing argument name.** Every argument is named, so a typo is a
compile error rather than a value silently landing in the wrong parameter.

---

## What you pay for this

Plain is honest about its price:

- **It is verbose.** `join(a is "Hello, ", b is name)` is twelve words where
  other languages need one operator. Every argument name is a tax you pay so
  the reader never has to open the function.
- **There is no abstraction.** No macros, no generics beyond `list of T`, no
  higher-order functions. Repeated shapes have to be written out.
- **Decimals are still a lie.** `0.1 + 0.2` is not `0.3`, and no rule in this
  language fixes that. A number written without a dot is a whole number and is
  exact at any size; a number written with a dot is a decimal and carries the
  usual approximation. Channel 6 is closed for whole numbers and open for
  decimals. This is the honest gap, and it is where the leak-closing ran out.
- **Effects are coarse.** `writes screen` does not say how many times, or in
  what order. Order is visible because execution order is textual, but the
  signature is a yes/no, not a schedule.
- **There is still no way to name a concept.** You can name values and
  functions, but there are no records, so there is no way to say "this is a
  customer" once and mean it. This is the spreadsheet problem — the second
  axis — and Plain only partly addresses it.
- **No early exit from a loop.** Only `give`, which leaves the function.

---

## Using it

```sh
python3 plain.py run     examples/fizzbuzz.plain   # check, then run
python3 plain.py check   examples/primes.plain     # check only
python3 plain.py effects examples/guess.plain      # what touches the world
python3 plain.py run -                             # read a program from stdin
python3 tests/run_tests.py                         # the test suite
```

`examples/` holds seven working programs. `examples/errors/` holds ten that
Plain refuses, each written to show what the refusal reads like.

### There is no prompt

Plain has no REPL, on purpose, and the reason is the language's own argument.

A Plain file is checked as a whole: every effect declared, every promise of a
return kept, no name reused, nothing dropped in silence. A prompt cannot do
that, because when you type line three it does not know what line nine will
be. A prompt is also exactly the leak the language exists to close — its
premise is that meaning accumulates off-screen, so line three means what it
means because of lines one and two, which have scrolled away. That is channel
2 and channel 3 wearing a friendly face.

So the terminal story is: **edit the file, run it, read the refusal, edit
again.** That loop is already the right shape, and it is the one that keeps
the guarantees.

### The effects map

`effects` is the payoff of declaring effects, and the one report an ordinary
language cannot produce. Every line of a function is listed with what it does
outside the program:

```
$ python3 plain.py effects examples/primes.plain

examples/primes.plain

  is_prime(n: number) gives bool
      touches nothing outside itself

  main() gives nothing, writes screen
      line 22   let found be 0                        nothing
      line 23   let candidate be 2                    nothing
      line 24   while found is less than 10:          writes screen
```

`is_prime` is provably pure — you can see it, and the checker enforces it.
`main` touches the screen on exactly one line. Effects propagate through
calls, so a line that calls something that prints is marked too.

Most languages can tell you what a function returns. None of them can tell
you, from the source, which lines reach out and touch something.
---

## The language

### Shape of a program

```
program <name>

function <name>(<param>: <type>, ...) gives <type>[, <effect>, ...]:
    <statements>
end
```

Every program needs a `function main() gives nothing`. Indentation is for
humans; it is not syntax. A line break inside `( )` or `[ ]` is not the end of
a statement, so long calls can be laid out to be read.

### Statements

| Written | Means |
|---|---|
| `let x be <value>` | create a name. Immutable except through `becomes` |
| `let x: <type> be <value>` | the same, with the type written down when it cannot be worked out |
| `x becomes <value>` | the only way a value ever changes, and it is spelled out |
| `give <value>` | leave the function with this value |
| `show <value>` | write a line to the screen |
| `ignore <value>` | deliberately discard something |
| `if <bool> then:` … `otherwise:` … `end` | branching |
| `while <bool>:` … `end` | repetition |
| `for each x in <list>:` … `end` | walk a list |
| `some_function(a is 1, b is 2)` | call for its effect only |

### Values and types

`number`, `text`, `bool`, `nothing`, and `list of <type>`. A name keeps its
type for its whole life. A list holds one kind of thing.

When a type cannot be worked out from the value — an empty list is the case
that comes up — you write it down rather than let it be guessed:

```
let result: list of number be []
```

### Comparison, in words

`is`, `is not`, `is less than`, `is greater than`, `is at most`, `is at
least`. There are no comparison symbols to misread, and no `==` versus `===`.

### Arithmetic

`+ - * /`, strictly left to right, and mixing `+`/`-` with `*`/`/` without
parentheses is an error.

There is one `number` type and two ways of writing it:

| Written | Holds | Notes |
|---|---|---|
| `3`, `42`, `9007199254740993` | whole numbers, **exactly, at any size** | no overflow, no rounding |
| `3.5`, `0.1` | decimals | approximate, as decimals always are |

`/` always gives a decimal, so `10 / 4` is `2.5` and nothing is ever silently
truncated. `round` rounds half away from zero (`round(2.5)` is `3`, not
Python's `2`). `remainder` follows the sign of the divisor, so
`remainder(-7, 3)` is `2`.

What this does **not** fix: `0.1 + 0.2 is 0.3` is `false`, because decimals
cannot hold those values. Whole numbers are exact; decimals are not. That is
the one leak Plain could not close, and `examples/math.plain` prints the
evidence.

There is no exponent operator, no square root, no trigonometry, no logarithm,
and no maths library. `*` and `remainder` are all there is.

### Built-ins

| Call | Gives |
|---|---|
| `length(items is <list>)` | number |
| `first(items is <list>)` | the element type |
| `rest(items is <list>)` | list without the first |
| `item(items is <list>, position is <number>)` | the element. **Items are counted from 1** |
| `push(items is <list>, value is <v>)` | a new list with `<v>` on the end |
| `join(a is <text>, b is <text>)` | text |
| `as_text(value is <number>)` | text |
| `as_number(value is <text>)` | number. `"42"` stays whole, `"4.5"` is a decimal |
| `absolute(value is <number>)` | number |
| `round(value is <number>)` | a whole number, rounded half away from zero |
| `remainder(value is <number>, divisor is <n>)` | number, following the sign of the divisor |
| `ask(prompt is <text>)` | text, and it reads the screen |

`show` is a statement rather than a function because output is a landmark you
want to catch at a glance. `ask` is a function because it produces a value
that feeds an expression. That is the one asymmetry in the language, and it is
deliberate.

---

## The honest summary

Plain closes channels 1, 2, 4, 5, 6, 7, 8, 9, 10, 12 and 13, closes 3 and 11
by refusing to have the features that open them, and has nothing to say about
14 yet.

It pays for this with verbosity, the loss of abstraction, and floating point.
It also re-learns the lesson the whole design was about: **closing leaks is
necessary but not sufficient.** A program can be perfectly determined by its
text and still be hard to see. Plain's answer to that is landmarks — `end`,
`then`, `otherwise`, named arguments, written-out types — and it is only a
partial answer until there is a way to name a concept and not just a value.

Which is the real conclusion. The leaks are closeable. The naming is the hard
part.
