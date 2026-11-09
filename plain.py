#!/usr/bin/env python3
"""
Plain
=====
A small language designed to be read before it is run.

Every construct exists to close one documented way that meaning escapes the
text.  The number in brackets is the leak channel from the design document.

  [1] Nothing is rewritten.
      No macros, no preprocessor, no decorators, no operator overloading,
      no implicit conversions.  The characters you see are the program.

  [2] Nothing modifies itself.
      No eval, no reflection, no runtime code generation, no monkey patching.
      A function's body is fixed the moment the file is read.

  [3] Nothing depends on the environment.
      Every effect on the world (screen now; files, clock, randomness later)
      must be named in the function's signature.  A function that declares no
      effects cannot perform any -- checked, not promised.

  [4] Reading order is running order.
      Statements run top to bottom, expressions left to right.  Blocks are
      closed by `end`.  Whitespace is never syntax.  No laziness, no
      backtracking, no continuation capture.

  [5] No silent conversions, no truthiness.
      A condition must be `bool`.  There is no "empty list is false".  Every
      value keeps its type from birth to death.

  [6] No undefined behaviour.
      Every case is either defined or a reported error.  Nothing is left to
      the implementation.

  [7] No hidden planning.
      Arithmetic is strictly left to right and mixing precedence classes
      without parentheses is an error, not a surprise.  Comparisons do not
      chain.

  [8] Nothing is inserted.
      Every argument at every call site is named.  Nothing is inferred,
      defaulted, or filled in.

  [9] No sharing surprises.
      Rebinding a name is spelled `becomes` and is visible where it happens.
      Values are never modified in place.

 [10] Nothing teleports.
      There are no exceptions.  `give` is the only way out of a function and
      it is always written down.

Usage:
    python3 plain.py run   path/to/program.plain
    python3 plain.py check path/to/program.plain
"""

from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# 1. Errors
# ---------------------------------------------------------------------------

class PlainError(Exception):
    """An error with a position, a plain explanation, and a suggested fix."""

    def __init__(self, message, line=None, col=None, hint=None, kind="error"):
        super().__init__(message)
        self.message = message
        self.line = line
        self.col = col
        self.hint = hint
        self.kind = kind


def render_error(err, source, filename):
    """Turn an error into something worth reading."""
    lines = source.split("\n")
    out = ["%s: %s: %s" % (filename, err.kind, err.message)]
    if err.line is not None:
        out.append("")
        out.append("  at line %d" % err.line)
        if 1 <= err.line <= len(lines):
            text = lines[err.line - 1]
            out.append("      " + text)
            if err.col:
                out.append("      " + " " * (err.col - 1) + "^")
    if err.hint:
        out.append("")
        out.append("  hint: " + err.hint)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# 2. Types
# ---------------------------------------------------------------------------

class Ty:
    """A type.  Either a plain name, or `list of <elem>`."""

    __slots__ = ("name", "elem")

    def __init__(self, name, elem=None):
        self.name = name
        self.elem = elem

    def __eq__(self, other):
        return (isinstance(other, Ty)
                and self.name == other.name
                and self.elem == other.elem)

    def __hash__(self):
        return hash((self.name, self.elem))

    def __str__(self):
        if self.name == "list":
            return "list of " + str(self.elem)
        return self.name


NUMBER = Ty("number")
TEXT = Ty("text")
BOOL = Ty("bool")
NOTHING = Ty("nothing")


def list_of(elem):
    return Ty("list", elem)


# ---------------------------------------------------------------------------
# 3. Tokens and the reader
# ---------------------------------------------------------------------------

KEYWORDS = {
    "program", "function", "gives", "give",
    "let", "be", "becomes",
    "if", "then", "otherwise", "end",
    "while", "for", "each", "in",
    "and", "or", "not",
    "is", "less", "greater", "than", "at", "most", "least",
    "true", "false", "nothing",
    "number", "text", "bool", "list", "of",
    "show", "ignore",
}

SYMBOLS = set("()[],:+-*/")
EFFECT_WORDS = {"writes", "reads"}
EFFECT_TARGETS = {"screen"}

# A number written without a dot is a whole number and stays exact.
# A number written with a dot is a decimal and carries the usual
# approximation.  Both have the type `number`; they differ in what they can
# hold, not in what they are.
_NUMBER_PATTERN = re.compile(r"\A(?:[0-9]+|[0-9]*\.[0-9]+)\Z")


def parse_number(text):
    stripped = text.strip()
    if not _NUMBER_PATTERN.match(stripped):
        raise ValueError(text)
    if "." in stripped:
        return float(stripped)
    return int(stripped)


class Token:
    __slots__ = ("kind", "text", "line", "col", "value")

    def __init__(self, kind, text, line, col, value=None):
        self.kind = kind
        self.text = text
        self.line = line
        self.col = col
        self.value = value

    def __repr__(self):
        return "Token(%r, %r, %d:%d)" % (self.kind, self.text, self.line, self.col)


def describe(tok):
    """A human description of a token, for error messages."""
    if tok.kind == "NEWLINE":
        return "the end of the line"
    if tok.kind == "EOF":
        return "the end of the file"
    if tok.kind == "NAME":
        return "'%s'" % tok.text
    if tok.kind == "NUMBER":
        return "the number %s" % tok.text
    if tok.kind == "TEXT":
        return "a piece of text"
    return "'%s'" % tok.kind


def tokenize(source):
    """Turn source text into tokens.  Whitespace is never significant."""
    tokens = []
    i = 0
    line = 1
    col = 1
    n = len(source)
    depth = 0

    def add(kind, text, ln, cl, value=None):
        tokens.append(Token(kind, text, ln, cl, value))

    while i < n:
        c = source[i]

        if c == "\n":
            # A line break inside ( ) or [ ] is not the end of a statement,
            # so a long call can be laid out over several lines to be read.
            if depth == 0:
                add("NEWLINE", "\n", line, col)
            i += 1
            line += 1
            col = 1
            continue

        if c in " \t\r":
            i += 1
            col += 1
            continue

        if c == "#":
            while i < n and source[i] != "\n":
                i += 1
            continue

        if c == '"':
            start_line, start_col = line, col
            i += 1
            col += 1
            buf = []
            while True:
                if i >= n or source[i] == "\n":
                    raise PlainError(
                        "this piece of text is never closed",
                        start_line, start_col,
                        hint='add a closing double quote (") to finish the text',
                    )
                ch = source[i]
                if ch == '"':
                    i += 1
                    col += 1
                    break
                if ch == "\\":
                    if i + 1 >= n:
                        raise PlainError("the text ends in the middle of an escape",
                                         line, col)
                    nxt = source[i + 1]
                    mapping = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
                    if nxt not in mapping:
                        raise PlainError(
                            "unknown escape '\\%s' inside text" % nxt,
                            line, col,
                            hint="allowed escapes are \\n, \\t, \\\" and \\\\",
                        )
                    buf.append(mapping[nxt])
                    i += 2
                    col += 2
                    continue
                buf.append(ch)
                i += 1
                col += 1
            add("TEXT", "".join(buf), start_line, start_col, "".join(buf))
            continue

        if c.isdigit():
            start_line, start_col = line, col
            start = i
            while i < n and source[i].isdigit():
                i += 1
                col += 1
            if i < n and source[i] == "." and i + 1 < n and source[i + 1].isdigit():
                i += 1
                col += 1
                while i < n and source[i].isdigit():
                    i += 1
                    col += 1
            text = source[start:i]
            add("NUMBER", text, start_line, start_col, parse_number(text))
            continue

        if c.isalpha() or c == "_":
            start_line, start_col = line, col
            start = i
            while i < n and (source[i].isalnum() or source[i] == "_"):
                i += 1
                col += 1
            text = source[start:i]
            if text in KEYWORDS:
                add(text, text, start_line, start_col)
            else:
                add("NAME", text, start_line, start_col)
            continue

        if c in SYMBOLS:
            if c in "([":
                depth += 1
            elif c in ")]":
                depth = max(0, depth - 1)
            add(c, c, line, col)
            i += 1
            col += 1
            continue

        raise PlainError(
            "I do not know the character '%s'" % c,
            line, col,
            hint="Plain's punctuation is only ( ) [ ] , : + - * /",
        )

    add("EOF", "", line, col)
    return tokens


# ---------------------------------------------------------------------------
# 4. Syntax tree
# ---------------------------------------------------------------------------

@dataclass
class Node:
    line: int = 0
    col: int = 0


@dataclass
class Program(Node):
    name: str = ""
    functions: list = field(default_factory=list)


@dataclass
class Param(Node):
    name: str = ""
    type: object = None


@dataclass
class FunctionDef(Node):
    name: str = ""
    params: list = field(default_factory=list)
    return_type: object = None
    effects: list = field(default_factory=list)
    body: list = field(default_factory=list)


@dataclass
class LetStmt(Node):
    name: str = ""
    declared_type: object = None
    expr: object = None


@dataclass
class BecomesStmt(Node):
    name: str = ""
    expr: object = None


@dataclass
class GiveStmt(Node):
    expr: object = None


@dataclass
class ShowStmt(Node):
    expr: object = None


@dataclass
class IgnoreStmt(Node):
    expr: object = None


@dataclass
class IfStmt(Node):
    cond: object = None
    then_block: list = field(default_factory=list)
    else_block: object = None


@dataclass
class WhileStmt(Node):
    cond: object = None
    body: list = field(default_factory=list)


@dataclass
class ForEachStmt(Node):
    var: str = ""
    iterable: object = None
    body: list = field(default_factory=list)


@dataclass
class CallStmt(Node):
    call: object = None


@dataclass
class NumLit(Node):
    value: float = 0.0


@dataclass
class TextLit(Node):
    value: str = ""


@dataclass
class BoolLit(Node):
    value: bool = False


@dataclass
class NothingLit(Node):
    pass


@dataclass
class ListLit(Node):
    items: list = field(default_factory=list)


@dataclass
class NameExpr(Node):
    name: str = ""


@dataclass
class Arg(Node):
    name: str = ""
    expr: object = None


@dataclass
class CallExpr(Node):
    name: str = ""
    args: list = field(default_factory=list)


@dataclass
class BinOp(Node):
    op: str = ""
    left: object = None
    right: object = None
    op_col: int = 0


@dataclass
class NotExpr(Node):
    expr: object = None


@dataclass
class NegExpr(Node):
    expr: object = None


# ---------------------------------------------------------------------------
# 5. Parser
# ---------------------------------------------------------------------------

class Parser:
    def __init__(self, tokens, source):
        self.toks = tokens
        self.pos = 0
        self.source = source

    # -- helpers ------------------------------------------------------------

    def peek(self, ahead=0):
        idx = min(self.pos + ahead, len(self.toks) - 1)
        return self.toks[idx]

    def at(self, kind):
        return self.peek().kind == kind

    def advance(self):
        tok = self.toks[self.pos]
        if self.pos < len(self.toks) - 1:
            self.pos += 1
        return tok

    def accept(self, kind):
        if self.at(kind):
            return self.advance()
        return None

    def expect(self, kind, after=None):
        if self.at(kind):
            return self.advance()
        tok = self.peek()
        msg = "expected '%s'" % kind
        if after:
            msg += " " + after
        msg += ", but found %s" % describe(tok)
        raise PlainError(msg, tok.line, tok.col)

    def skip_newlines(self):
        while self.at("NEWLINE"):
            self.advance()

    # -- program ------------------------------------------------------------

    def parse_program(self):
        start = self.expect("program")
        name = self.expect("NAME", "after the word 'program'")
        self.expect("NEWLINE", "after the program name")
        functions = []
        self.skip_newlines()
        while not self.at("EOF"):
            functions.append(self.parse_function())
            self.skip_newlines()
        return Program(line=start.line, col=start.col, name=name.text,
                       functions=functions)

    def parse_function(self):
        start = self.expect("function")
        name = self.expect("NAME", "after the word 'function'")
        self.expect("(", "after the function name")

        params = []
        if not self.at(")"):
            while True:
                ptok = self.expect("NAME", "as a parameter name")
                self.expect(":", "after the parameter name '%s'" % ptok.text)
                ptype = self.parse_type()
                params.append(Param(line=ptok.line, col=ptok.col,
                                    name=ptok.text, type=ptype))
                if self.accept(","):
                    continue
                break
        self.expect(")", "to close the parameter list")

        self.expect("gives", "after the parameter list")

        return_type = self.parse_type()

        effects = []
        if self.accept(","):
            while True:
                word = self.expect("NAME", "as part of an effect")
                if word.text not in EFFECT_WORDS:
                    raise PlainError(
                        "'%s' is not a kind of effect" % word.text,
                        word.line, word.col,
                        hint="an effect starts with 'writes' or 'reads', "
                             "for example 'writes screen'",
                    )
                target = self.expect("NAME", "after '%s'" % word.text)
                if target.text not in EFFECT_TARGETS:
                    raise PlainError(
                        "'%s' is not something a program can %s"
                        % (target.text, word.text),
                        target.line, target.col,
                        hint="the only thing available right now is 'screen'",
                    )
                effects.append("%s %s" % (word.text, target.text))
                if self.accept(","):
                    continue
                break

        self.expect(":", "after the signature")

        body = self.parse_block({"end"})
        self.expect("end", "to close the function '%s'" % name.text)

        return FunctionDef(line=start.line, col=start.col, name=name.text,
                           params=params, return_type=return_type,
                           effects=effects, body=body)

    def parse_type(self):
        tok = self.peek()
        if tok.kind in ("number", "text", "bool", "nothing"):
            self.advance()
            return {"number": NUMBER, "text": TEXT,
                    "bool": BOOL, "nothing": NOTHING}[tok.kind]
        if tok.kind == "list":
            self.advance()
            self.expect("of", "after the word 'list'")
            elem = self.parse_type()
            return list_of(elem)
        raise PlainError(
            "expected a type, but found %s" % describe(tok),
            tok.line, tok.col,
            hint="the types are number, text, bool, nothing, and list of <type>",
        )

    # -- statements ---------------------------------------------------------

    def parse_block(self, stops):
        self.skip_newlines()
        stmts = []
        while True:
            self.skip_newlines()
            if self.peek().kind in stops or self.at("EOF"):
                break
            if self.at("function") or self.at("program"):
                tok = self.peek()
                raise PlainError(
                    "this block is never closed",
                    tok.line, tok.col,
                    hint="a block that starts with ':' must finish with "
                         "'end'. This one is missing its 'end'.",
                )
            stmts.append(self.parse_statement())
            if self.at("NEWLINE"):
                self.skip_newlines()
            elif self.peek().kind in stops or self.at("EOF"):
                pass
            else:
                tok = self.peek()
                raise PlainError(
                    "found %s after the end of a statement" % describe(tok),
                    tok.line, tok.col,
                    hint="each statement goes on its own line",
                )
        return stmts

    def parse_statement(self):
        tok = self.peek()

        if tok.kind == "let":
            self.advance()
            name = self.expect("NAME", "after the word 'let'")
            declared = None
            if self.accept(":"):
                declared = self.parse_type()
            self.expect("be", "after the name '%s'" % name.text)
            expr = self.parse_expression()
            return LetStmt(line=tok.line, col=tok.col, name=name.text,
                           declared_type=declared, expr=expr)

        if tok.kind == "give":
            self.advance()
            if self.at("NEWLINE") or self.peek().kind in ("end", "otherwise"):
                return GiveStmt(line=tok.line, col=tok.col, expr=None)
            expr = self.parse_expression()
            return GiveStmt(line=tok.line, col=tok.col, expr=expr)

        if tok.kind == "show":
            self.advance()
            expr = self.parse_expression()
            return ShowStmt(line=tok.line, col=tok.col, expr=expr)

        if tok.kind == "ignore":
            self.advance()
            expr = self.parse_expression()
            return IgnoreStmt(line=tok.line, col=tok.col, expr=expr)

        if tok.kind == "becomes":
            raise PlainError(
                "'becomes' needs a name in front of it",
                tok.line, tok.col,
                hint="write: count becomes count + 1",
            )

        if tok.kind == "if":
            self.advance()
            cond = self.parse_expression()
            self.expect("then", "after the condition")
            self.expect(":", "after the word 'then'")
            then_block = self.parse_block({"end", "otherwise"})
            else_block = None
            if self.accept("otherwise"):
                self.expect(":", "after the word 'otherwise'")
                else_block = self.parse_block({"end"})
            self.expect("end", "to close the 'if'")
            return IfStmt(line=tok.line, col=tok.col, cond=cond,
                          then_block=then_block, else_block=else_block)

        if tok.kind == "while":
            self.advance()
            cond = self.parse_expression()
            self.expect(":", "after the 'while' condition")
            body = self.parse_block({"end"})
            self.expect("end", "to close the 'while'")
            return WhileStmt(line=tok.line, col=tok.col, cond=cond, body=body)

        if tok.kind == "for":
            self.advance()
            self.expect("each", "after the word 'for'")
            var = self.expect("NAME", "as the loop name")
            self.expect("in", "after the loop name '%s'" % var.text)
            iterable = self.parse_expression()
            self.expect(":", "after the thing being looped over")
            body = self.parse_block({"end"})
            self.expect("end", "to close the 'for each'")
            return ForEachStmt(line=tok.line, col=tok.col, var=var.text,
                               iterable=iterable, body=body)

        if tok.kind == "NAME" and self.peek(1).kind == "becomes":
            self.advance()
            self.advance()
            expr = self.parse_expression()
            return BecomesStmt(line=tok.line, col=tok.col, name=tok.text,
                               expr=expr)

        # Anything else must be a call.  A bare expression is not a statement.
        expr = self.parse_expression()
        if isinstance(expr, CallExpr):
            return CallStmt(line=tok.line, col=tok.col, call=expr)
        raise PlainError(
            "this is a value, not an instruction",
            tok.line, tok.col,
            hint="to keep it, write 'let name be ...'; to throw it away, "
                 "write 'ignore ...'",
        )

    # -- expressions --------------------------------------------------------

    def parse_expression(self):
        return self.parse_logic()

    def parse_logic(self):
        left = self.parse_comparison()
        ops = []
        while self.at("and") or self.at("or"):
            op_tok = self.advance()
            right = self.parse_comparison()
            ops.append(op_tok)
            left = BinOp(line=left.line, col=left.col, op=op_tok.kind,
                         left=left, right=right, op_col=op_tok.col)
        kinds = {o.kind for o in ops}
        if len(kinds) > 1:
            offender = [o for o in ops if o.kind != ops[0].kind][0]
            raise PlainError(
                "'and' and 'or' are mixed here with nothing to separate them",
                offender.line, offender.col,
                hint="Plain reads left to right with no precedence. "
                     "Write the grouping you mean, for example: "
                     "(a and b) or c",
            )
        return left

    def parse_comparison(self):
        left = self.parse_arithmetic()
        if not self.at("is"):
            return left

        is_tok = self.advance()
        if self.accept("not"):
            op = "is not"
        elif self.accept("less"):
            self.expect("than", "after the word 'less'")
            op = "is less than"
        elif self.accept("greater"):
            self.expect("than", "after the word 'greater'")
            op = "is greater than"
        elif self.accept("at"):
            which = self.peek()
            if which.kind == "most":
                self.advance()
                op = "is at most"
            elif which.kind == "least":
                self.advance()
                op = "is at least"
            else:
                raise PlainError(
                    "expected 'most' or 'least' after 'at', but found %s"
                    % describe(which),
                    which.line, which.col,
                    hint="the comparison is 'is at most' or 'is at least'",
                )
        else:
            op = "is"

        right = self.parse_arithmetic()
        node = BinOp(line=left.line, col=left.col, op=op, left=left,
                     right=right, op_col=is_tok.col)

        if self.at("is"):
            nxt = self.peek()
            raise PlainError(
                "comparisons cannot be chained",
                nxt.line, nxt.col,
                hint="Plain does not guess whether a is b is c means "
                     "(a is b) is c or a is (b is c). Write two conditions "
                     "joined by 'and'.",
            )
        return node

    def parse_arithmetic(self):
        left = self.parse_unary()
        ops = []
        while self.peek().kind in ("+", "-", "*", "/"):
            op_tok = self.advance()
            right = self.parse_unary()
            ops.append(op_tok)
            left = BinOp(line=left.line, col=left.col, op=op_tok.kind,
                         left=left, right=right, op_col=op_tok.col)
        classes = {("additive" if o.kind in ("+", "-") else "multiplicative")
                   for o in ops}
        if len(classes) > 1:
            offender = [o for o in ops if o.kind in ("*", "/")][0]
            raise PlainError(
                "'%s' is mixed with '+' or '-' with nothing to separate them"
                % offender.kind,
                offender.line, offender.col,
                hint="Plain reads strictly left to right and has no "
                     "precedence, so write the grouping you mean. "
                     "For example: a + (b * c)",
            )
        return left

    def parse_unary(self):
        tok = self.peek()
        if tok.kind == "not":
            self.advance()
            return NotExpr(line=tok.line, col=tok.col, expr=self.parse_unary())
        if tok.kind == "-":
            self.advance()
            return NegExpr(line=tok.line, col=tok.col, expr=self.parse_unary())
        return self.parse_primary()

    def parse_primary(self):
        tok = self.peek()

        if tok.kind == "NUMBER":
            self.advance()
            return NumLit(line=tok.line, col=tok.col, value=tok.value)

        if tok.kind == "TEXT":
            self.advance()
            return TextLit(line=tok.line, col=tok.col, value=tok.value)

        if tok.kind == "true":
            self.advance()
            return BoolLit(line=tok.line, col=tok.col, value=True)

        if tok.kind == "false":
            self.advance()
            return BoolLit(line=tok.line, col=tok.col, value=False)

        if tok.kind == "nothing":
            self.advance()
            return NothingLit(line=tok.line, col=tok.col)

        if tok.kind == "(":
            self.advance()
            inner = self.parse_expression()
            self.expect(")", "to close the group")
            return inner

        if tok.kind == "[":
            self.advance()
            items = []
            if not self.at("]"):
                while True:
                    items.append(self.parse_expression())
                    if self.accept(","):
                        continue
                    break
            self.expect("]", "to close the list")
            return ListLit(line=tok.line, col=tok.col, items=items)

        if tok.kind == "NAME":
            self.advance()
            if self.at("("):
                return self.parse_call(tok)
            return NameExpr(line=tok.line, col=tok.col, name=tok.text)

        raise PlainError(
            "expected a value, but found %s" % describe(tok),
            tok.line, tok.col,
        )

    def parse_call(self, name_tok):
        self.expect("(")
        args = []
        if not self.at(")"):
            while True:
                arg_name = self.expect("NAME", "as the name of this argument")
                self.expect(
                    "is",
                    "after the argument name '%s'" % arg_name.text,
                )
                expr = self.parse_expression()
                args.append(Arg(line=arg_name.line, col=arg_name.col,
                                name=arg_name.text, expr=expr))
                if self.accept(","):
                    continue
                break
        self.expect(")", "to close the call to '%s'" % name_tok.text)
        return CallExpr(line=name_tok.line, col=name_tok.col,
                        name=name_tok.text, args=args)


# ---------------------------------------------------------------------------
# 6. Built-in functions
# ---------------------------------------------------------------------------

def _builtin_length(argtypes):
    (t,) = argtypes
    if t.name != "list":
        return None, "length wants a list, but was given %s" % t
    return NUMBER, None


def _builtin_first(argtypes):
    (t,) = argtypes
    if t.name != "list":
        return None, "first wants a list, but was given %s" % t
    return t.elem, None


def _builtin_rest(argtypes):
    (t,) = argtypes
    if t.name != "list":
        return None, "rest wants a list, but was given %s" % t
    return t, None


def _builtin_item(argtypes):
    t, position = argtypes
    if t.name != "list":
        return None, "item wants a list, but was given %s" % t
    if position != NUMBER:
        return None, ("item's 'position' wants a number, but was given %s"
                      % position)
    return t.elem, None


def _builtin_push(argtypes):
    t, value = argtypes
    if t.name != "list":
        return None, "push wants a list, but was given %s" % t
    if value != t.elem:
        return None, ("push wants a %s to put in a %s, but was given %s"
                      % (t.elem, t, value))
    return t, None


def _builtin_join(argtypes):
    a, b = argtypes
    if a != TEXT or b != TEXT:
        return None, "join wants two pieces of text, but was given %s and %s" % (a, b)
    return TEXT, None


def _builtin_as_text(argtypes):
    (t,) = argtypes
    if t != NUMBER:
        return None, "as_text wants a number, but was given %s" % t
    return TEXT, None


def _builtin_as_number(argtypes):
    (t,) = argtypes
    if t != TEXT:
        return None, "as_number wants a piece of text, but was given %s" % t
    return NUMBER, None


def _builtin_absolute(argtypes):
    (t,) = argtypes
    if t != NUMBER:
        return None, "absolute wants a number, but was given %s" % t
    return NUMBER, None


def _builtin_round(argtypes):
    (t,) = argtypes
    if t != NUMBER:
        return None, "round wants a number, but was given %s" % t
    return NUMBER, None


def _builtin_remainder(argtypes):
    n, d = argtypes
    if n != NUMBER or d != NUMBER:
        return None, "remainder wants two numbers, but was given %s and %s" % (n, d)
    return NUMBER, None


def _builtin_ask(argtypes):
    (t,) = argtypes
    if t != TEXT:
        return None, "ask wants the question as text, but was given %s" % t
    return TEXT, None


# name -> (parameter names in order, type rule, effects, implementation)
BUILTINS = {
    "length":    (["items"], _builtin_length, set(), lambda a, i: len(a["items"])),
    "first":     (["items"], _builtin_first, set(), lambda a, i: _first(a["items"], i)),
    "rest":      (["items"], _builtin_rest, set(), lambda a, i: list(a["items"][1:])),
    "item":      (["items", "position"], _builtin_item, set(), lambda a, i: _item(a["items"], a["position"], i)),
    "push":      (["items", "value"], _builtin_push, set(), lambda a, i: list(a["items"]) + [a["value"]]),
    "join":      (["a", "b"], _builtin_join, set(), lambda a, i: a["a"] + a["b"]),
    "as_text":   (["value"], _builtin_as_text, set(), lambda a, i: render(a["value"])),
    "as_number": (["value"], _builtin_as_number, set(), lambda a, i: _as_number(a["value"], i)),
    "absolute":  (["value"], _builtin_absolute, set(), lambda a, i: abs(a["value"])),
    "round":     (["value"], _builtin_round, set(), lambda a, i: _round(a["value"])),
    "remainder": (["value", "divisor"], _builtin_remainder, set(), lambda a, i: _remainder(a["value"], a["divisor"], i)),
    "ask":       (["prompt"], _builtin_ask, {"reads screen"}, lambda a, i: _ask(a["prompt"], i)),
}


# ---------------------------------------------------------------------------
# 7. Checking
# ---------------------------------------------------------------------------

def children(node):
    """Yield every child node of a syntax-tree node."""
    for value in vars(node).values():
        if isinstance(value, Node):
            yield value
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, Node):
                    yield item


def definitely_returns(block):
    """True when running this block always ends in `give`."""
    if not block:
        return False
    last = block[-1]
    if isinstance(last, GiveStmt):
        return True
    if isinstance(last, IfStmt) and last.else_block is not None:
        return (definitely_returns(last.then_block)
                and definitely_returns(last.else_block))
    return False


class Checker:
    def __init__(self, program):
        self.program = program
        self.functions = {}
        self.effects_of = {}
        self.warnings = []
        self.current = None
        self.scope = {}
        self.final_scopes = {}

    # -- entry point --------------------------------------------------------

    def check(self):
        for fn in self.program.functions:
            if fn.name in self.functions:
                raise PlainError(
                    "'%s' is defined more than once" % fn.name,
                    fn.line, fn.col,
                    hint="every function needs its own name",
                )
            if fn.name in BUILTINS:
                raise PlainError(
                    "'%s' is a built-in function and cannot be replaced"
                    % fn.name,
                    fn.line, fn.col,
                )
            seen = set()
            for p in fn.params:
                if p.name in seen:
                    raise PlainError(
                        "the parameter '%s' is listed twice" % p.name,
                        p.line, p.col,
                    )
                seen.add(p.name)
            self.functions[fn.name] = fn

        if "main" not in self.functions:
            raise PlainError(
                "this program has no 'main' function, so there is nothing to run",
                self.program.line, self.program.col,
                hint="add: function main() gives nothing:",
            )
        main = self.functions["main"]
        if main.params:
            raise PlainError(
                "'main' cannot take any parameters", main.line, main.col,
                hint="remove the parameters: function main() gives nothing:",
            )
        if main.return_type != NOTHING:
            raise PlainError(
                "'main' must give nothing, but it gives %s" % main.return_type,
                main.line, main.col,
            )

        for fn in self.program.functions:
            self.check_function(fn)

        self.compute_effects()

        for fn in self.program.functions:
            self.check_effects_declared(fn)

        return self.warnings

    # -- function bodies ----------------------------------------------------

    def check_function(self, fn):
        self.current = fn
        self.scope = {}
        for p in fn.params:
            self.scope[p.name] = p.type

        for stmt in fn.body:
            self.check_statement(stmt)

        if fn.return_type != NOTHING and not definitely_returns(fn.body):
            raise PlainError(
                "'%s' promises to give a %s, but it can finish without one"
                % (fn.name, fn.return_type),
                fn.line, fn.col,
                hint="every path through the function must end in 'give'. "
                     "If the last thing is an 'if', both branches need a 'give'.",
            )
        self.final_scopes[fn.name] = dict(self.scope)
        self.current = None

    def check_statement(self, stmt):
        if isinstance(stmt, LetStmt):
            self.declare(stmt.name, stmt)
            self.scope[stmt.name] = self.infer_let(stmt)
            return

        if isinstance(stmt, BecomesStmt):
            if stmt.name not in self.scope:
                if stmt.name in self.functions or stmt.name in BUILTINS:
                    raise PlainError(
                        "'%s' is a function, not a value you can change"
                        % stmt.name,
                        stmt.line, stmt.col,
                    )
                raise PlainError(
                    "'%s' has not been created yet" % stmt.name,
                    stmt.line, stmt.col,
                    hint="every name must be brought into being with 'let' "
                         "before it can 'become' anything",
                )
            want = self.scope[stmt.name]
            got = self.infer(stmt.expr)
            if want != got:
                raise PlainError(
                    "'%s' holds a %s, so it cannot become a %s"
                    % (stmt.name, want, got),
                    stmt.line, stmt.col,
                    hint="in Plain a name keeps its type for its whole life",
                )
            return

        if isinstance(stmt, GiveStmt):
            if self.current is None:
                raise PlainError("'give' only makes sense inside a function",
                                 stmt.line, stmt.col)
            want = self.current.return_type
            if stmt.expr is None:
                got = NOTHING
            else:
                got = self.infer(stmt.expr)
            if want != got:
                raise PlainError(
                    "'%s' promises to give a %s, but this gives a %s"
                    % (self.current.name, want, got),
                    stmt.line, stmt.col,
                )
            return

        if isinstance(stmt, ShowStmt):
            self.infer(stmt.expr)
            return

        if isinstance(stmt, IgnoreStmt):
            got = self.infer(stmt.expr)
            if got == NOTHING:
                self.warnings.append(
                    "line %d: 'ignore' on something that is already nothing"
                    % stmt.line)
            return

        if isinstance(stmt, IfStmt):
            self.require_bool(stmt.cond, "the condition of an 'if'")
            for s in stmt.then_block:
                self.check_statement(s)
            if stmt.else_block is not None:
                for s in stmt.else_block:
                    self.check_statement(s)
            return

        if isinstance(stmt, WhileStmt):
            self.require_bool(stmt.cond, "the condition of a 'while'")
            for s in stmt.body:
                self.check_statement(s)
            return

        if isinstance(stmt, ForEachStmt):
            it = self.infer(stmt.iterable)
            if it.name != "list":
                raise PlainError(
                    "this loop needs a list to walk through, but was given %s"
                    % it,
                    stmt.line, stmt.col,
                )
            self.declare(stmt.var, stmt)
            self.scope[stmt.var] = it.elem
            for s in stmt.body:
                self.check_statement(s)
            del self.scope[stmt.var]
            return

        if isinstance(stmt, CallStmt):
            got = self.infer(stmt.call)
            if got != NOTHING:
                raise PlainError(
                    "this works out a %s and then throws it away" % got,
                    stmt.line, stmt.col,
                    hint="to keep it, write 'let name be ...'; to say you "
                         "meant to discard it, write 'ignore' in front",
                )
            return

        raise AssertionError("unhandled statement %r" % (stmt,))

    def infer_let(self, stmt):
        """Work out the type of a `let`, honouring a written-down one."""
        declared = stmt.declared_type
        if declared is None:
            return self.infer(stmt.expr)

        if (isinstance(stmt.expr, ListLit) and not stmt.expr.items
                and declared.name == "list"):
            return declared

        got = self.infer(stmt.expr)
        if got != declared:
            raise PlainError(
                "you said '%s' is a %s, but this is a %s"
                % (stmt.name, declared, got),
                stmt.line, stmt.col,
                hint="either change the type after the name, or change "
                     "the value after 'be'",
            )
        return declared

    def declare(self, name, stmt):
        if name in self.scope:
            raise PlainError(
                "'%s' already means something here" % name,
                stmt.line, stmt.col,
                hint="Plain never shadows a name, because a reader should "
                     "never have to ask which one is meant. Pick a new name.",
            )
        if name in self.functions or name in BUILTINS:
            raise PlainError(
                "'%s' is the name of a function" % name,
                stmt.line, stmt.col,
                hint="a value and a function should never share a name",
            )

    def require_bool(self, expr, what):
        got = self.infer(expr)
        if got != BOOL:
            raise PlainError(
                "%s must be true or false, but this is a %s" % (what, got),
                expr.line, expr.col,
                hint="Plain has no truthiness: an empty list is not false, "
                     "and zero is not false. Compare it to something, for "
                     "example: count is 0",
            )

    # -- expressions --------------------------------------------------------

    def infer(self, expr):
        if isinstance(expr, NumLit):
            return NUMBER
        if isinstance(expr, TextLit):
            return TEXT
        if isinstance(expr, BoolLit):
            return BOOL
        if isinstance(expr, NothingLit):
            return NOTHING

        if isinstance(expr, ListLit):
            if not expr.items:
                raise PlainError(
                    "this list is empty, so I cannot tell what kind of thing "
                    "belongs in it",
                    expr.line, expr.col,
                    hint="Plain never guesses a type. Write the first item, "
                         "or build the list with 'push', or say what it "
                         "holds: let items: list of number be []",
                )
            first = self.infer(expr.items[0])
            for item in expr.items[1:]:
                got = self.infer(item)
                if got != first:
                    raise PlainError(
                        "this list holds %s, but here is a %s" % (first, got),
                        item.line, item.col,
                        hint="a list holds one kind of thing",
                    )
            return list_of(first)

        if isinstance(expr, NameExpr):
            if expr.name in self.scope:
                return self.scope[expr.name]
            if expr.name in self.functions:
                raise PlainError(
                    "'%s' is a function, so it needs arguments" % expr.name,
                    expr.line, expr.col,
                    hint="call it: %s(...)" % expr.name,
                )
            if expr.name in BUILTINS:
                raise PlainError(
                    "'%s' is a built-in function, so it needs arguments"
                    % expr.name,
                    expr.line, expr.col,
                    hint="call it: %s(...)" % expr.name,
                )
            raise PlainError(
                "I have never heard of '%s'" % expr.name,
                expr.line, expr.col,
                hint="every name must be brought into being with 'let' "
                     "before it is used",
            )

        if isinstance(expr, NotExpr):
            self.require_bool(expr.expr, "'not'")
            return BOOL

        if isinstance(expr, NegExpr):
            got = self.infer(expr.expr)
            if got != NUMBER:
                raise PlainError(
                    "cannot put a minus in front of a %s" % got,
                    expr.line, expr.col,
                )
            return NUMBER

        if isinstance(expr, BinOp):
            return self.infer_binop(expr)

        if isinstance(expr, CallExpr):
            return self.infer_call(expr)

        raise AssertionError("unhandled expression %r" % (expr,))

    def infer_binop(self, expr):
        op = expr.op
        left = self.infer(expr.left)
        right = self.infer(expr.right)

        if op in ("+", "-", "*", "/"):
            if left != NUMBER or right != NUMBER:
                bad = expr.left if left != NUMBER else expr.right
                got = left if left != NUMBER else right
                raise PlainError(
                    "'%s' works on numbers, but this is a %s" % (op, got),
                    bad.line, bad.col,
                    hint="to join two pieces of text, use "
                         "join(a is ..., b is ...)",
                )
            return NUMBER

        if op == "is" or op == "is not":
            if left != right:
                raise PlainError(
                    "cannot ask whether a %s is a %s" % (left, right),
                    expr.line, expr.col,
                    hint="only things of the same kind can be compared",
                )
            return BOOL

        if op in ("is less than", "is greater than",
                  "is at most", "is at least"):
            if left != NUMBER or right != NUMBER:
                bad = expr.left if left != NUMBER else expr.right
                raise PlainError(
                    "'%s' compares numbers, but this is a %s"
                    % (op, left if left != NUMBER else right),
                    bad.line, bad.col,
                )
            return BOOL

        if op in ("and", "or"):
            for side in (expr.left, expr.right):
                got = self.infer(side)
                if got != BOOL:
                    raise PlainError(
                        "'%s' joins two true-or-false things, but this is a %s"
                        % (op, got),
                        side.line, side.col,
                    )
            return BOOL

        raise AssertionError("unhandled operator %r" % op)

    def infer_call(self, expr):
        name = expr.name

        if name in BUILTINS:
            param_names, type_rule, _effects, _impl = BUILTINS[name]
            argtypes = self.match_args(expr, name, param_names)
            result, problem = type_rule(argtypes)
            if problem:
                raise PlainError(problem, expr.line, expr.col)
            return result

        if name not in self.functions:
            raise PlainError(
                "there is no function called '%s'" % name,
                expr.line, expr.col,
                hint="check the spelling, or define it with 'function %s(...)'"
                     % name,
            )

        fn = self.functions[name]
        param_names = [p.name for p in fn.params]
        argtypes = self.match_args(expr, name, param_names)

        for param, got in zip(fn.params, argtypes):
            if param.type != got:
                bad = self.arg_for(expr, param.name)
                raise PlainError(
                    "'%s' wants '%s' to be a %s, but this is a %s"
                    % (name, param.name, param.type, got),
                    bad.line, bad.col,
                )
        return fn.return_type

    def arg_for(self, expr, arg_name):
        for a in expr.args:
            if a.name == arg_name:
                return a.expr
        return expr

    def match_args(self, expr, name, param_names):
        """Make sure the call site names exactly the parameters, once each."""
        given = [a.name for a in expr.args]

        for a in expr.args:
            if a.name not in param_names:
                raise PlainError(
                    "'%s' has no argument called '%s'" % (name, a.name),
                    a.line, a.col,
                    hint="the arguments are: " + ", ".join(param_names),
                )

        seen = set()
        for a in expr.args:
            if a.name in seen:
                raise PlainError(
                    "'%s' is given twice" % a.name, a.line, a.col,
                    hint="each argument is named exactly once",
                )
            seen.add(a.name)

        missing = [p for p in param_names if p not in seen]
        if missing:
            raise PlainError(
                "'%s' needs an argument called '%s'" % (name, missing[0]),
                expr.line, expr.col,
                hint="every argument is named: %s(%s)"
                     % (name, ", ".join("%s is ..." % p for p in param_names)),
            )

        by_name = {a.name: a for a in expr.args}
        return [self.infer(by_name[p].expr) for p in param_names]

    # -- effects ------------------------------------------------------------

    def compute_effects(self):
        """Propagate effects through calls until nothing changes."""
        for fn in self.program.functions:
            self.effects_of[fn.name] = set()

        changed = True
        while changed:
            changed = False
            for fn in self.program.functions:
                used = set()
                for stmt in fn.body:
                    used |= self.effects_in(stmt)
                if used != self.effects_of[fn.name]:
                    self.effects_of[fn.name] = used
                    changed = True

    def effects_in(self, node):
        found = set()
        if isinstance(node, ShowStmt):
            found.add("writes screen")
        if isinstance(node, CallExpr):
            if node.name in BUILTINS:
                found |= set(BUILTINS[node.name][2])
            elif node.name in self.effects_of:
                found |= self.effects_of[node.name]
        for child in children(node):
            found |= self.effects_in(child)
        return found

    def check_effects_declared(self, fn):
        declared = set(fn.effects)
        used = self.effects_of[fn.name]

        missing = sorted(used - declared)
        if missing:
            raise PlainError(
                "'%s' does %s but its signature does not say so"
                % (fn.name, _join_words(missing)),
                fn.line, fn.col,
                hint="change the signature to: %s"
                     % _suggest_signature(fn, declared | used),
            )

        unused = sorted(declared - used)
        if unused:
            self.warnings.append(
                "line %d: '%s' claims it does %s, but nothing here does"
                % (fn.line, fn.name, _join_words(unused)))


def _join_words(items):
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _suggest_signature(fn, effects):
    params = ", ".join("%s: %s" % (p.name, p.type) for p in fn.params)
    text = "function %s(%s) gives %s" % (fn.name, params, fn.return_type)
    if effects:
        text += ", " + ", ".join(sorted(effects))
    return text + ":"


# ---------------------------------------------------------------------------
# 8. Running
# ---------------------------------------------------------------------------

def render(value, nested=False):
    if value is None:
        return "nothing"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isfinite(value) and value == int(value) and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    if isinstance(value, str):
        if nested:
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            return '"%s"' % escaped
        return value
    if isinstance(value, list):
        return "[" + ", ".join(render(v, True) for v in value) + "]"
    raise AssertionError("cannot show %r" % (value,))


class _GiveSignal(Exception):
    def __init__(self, value):
        self.value = value


class Interpreter:
    def __init__(self, program):
        self.program = program
        self.functions = {fn.name: fn for fn in program.functions}
        self.output = []

    def run(self):
        main = self.functions["main"]
        self.call_function(main, {}, main.line, main.col)

    def call_function(self, fn, args, line, col):
        scope = dict(args)
        try:
            self.exec_block(fn.body, scope)
        except _GiveSignal as signal:
            return signal.value
        if fn.return_type != NOTHING:
            raise PlainError(
                "'%s' finished without giving a %s" % (fn.name, fn.return_type),
                line, col,
            )
        return None

    def exec_block(self, stmts, scope):
        for stmt in stmts:
            self.exec_statement(stmt, scope)

    def exec_statement(self, stmt, scope):
        if isinstance(stmt, LetStmt):
            scope[stmt.name] = self.eval(stmt.expr, scope)
            return

        if isinstance(stmt, BecomesStmt):
            scope[stmt.name] = self.eval(stmt.expr, scope)
            return

        if isinstance(stmt, GiveStmt):
            value = None if stmt.expr is None else self.eval(stmt.expr, scope)
            raise _GiveSignal(value)

        if isinstance(stmt, ShowStmt):
            text = render(self.eval(stmt.expr, scope))
            self.output.append(text)
            print(text)
            return

        if isinstance(stmt, IgnoreStmt):
            self.eval(stmt.expr, scope)
            return

        if isinstance(stmt, IfStmt):
            if self.eval(stmt.cond, scope):
                self.exec_block(stmt.then_block, scope)
            elif stmt.else_block is not None:
                self.exec_block(stmt.else_block, scope)
            return

        if isinstance(stmt, WhileStmt):
            while self.eval(stmt.cond, scope):
                self.exec_block(stmt.body, scope)
            return

        if isinstance(stmt, ForEachStmt):
            items = self.eval(stmt.iterable, scope)
            for value in list(items):
                scope[stmt.var] = value
                self.exec_block(stmt.body, scope)
            del scope[stmt.var]
            return

        if isinstance(stmt, CallStmt):
            self.eval(stmt.call, scope)
            return

        raise AssertionError("unhandled statement %r" % (stmt,))

    def eval(self, expr, scope):
        if isinstance(expr, NumLit):
            return expr.value
        if isinstance(expr, TextLit):
            return expr.value
        if isinstance(expr, BoolLit):
            return expr.value
        if isinstance(expr, NothingLit):
            return None

        if isinstance(expr, ListLit):
            return [self.eval(item, scope) for item in expr.items]

        if isinstance(expr, NameExpr):
            return scope[expr.name]

        if isinstance(expr, NotExpr):
            return not self.eval(expr.expr, scope)

        if isinstance(expr, NegExpr):
            return -self.eval(expr.expr, scope)

        if isinstance(expr, BinOp):
            return self.eval_binop(expr, scope)

        if isinstance(expr, CallExpr):
            return self.eval_call(expr, scope)

        raise AssertionError("unhandled expression %r" % (expr,))

    def eval_binop(self, expr, scope):
        op = expr.op

        if op == "and":
            return self.eval(expr.left, scope) and self.eval(expr.right, scope)
        if op == "or":
            return self.eval(expr.left, scope) or self.eval(expr.right, scope)

        left = self.eval(expr.left, scope)
        right = self.eval(expr.right, scope)

        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op == "/":
            if right == 0:
                raise PlainError("cannot divide by zero", expr.line, expr.col)
            return left / right
        if op == "is":
            return left == right
        if op == "is not":
            return left != right
        if op == "is less than":
            return left < right
        if op == "is greater than":
            return left > right
        if op == "is at most":
            return left <= right
        if op == "is at least":
            return left >= right

        raise AssertionError("unhandled operator %r" % op)

    def eval_call(self, expr, scope):
        args = {a.name: self.eval(a.expr, scope) for a in expr.args}

        if expr.name in BUILTINS:
            _names, _rule, _effects, impl = BUILTINS[expr.name]
            try:
                return impl(args, expr)
            except PlainError:
                raise
            except ZeroDivisionError:
                raise PlainError("cannot divide by zero", expr.line, expr.col)

        fn = self.functions[expr.name]
        ordered = {p.name: args[p.name] for p in fn.params}
        return self.call_function(fn, ordered, expr.line, expr.col)


# ---------------------------------------------------------------------------
# 9. Built-in behaviour
# ---------------------------------------------------------------------------

def _first(items, where):
    if not items:
        raise PlainError("there is no first item in an empty list",
                         where.line, where.col,
                         hint="check the list is not empty, using "
                              "length(items is ...) is greater than 0")
    return items[0]


def _item(items, index, where):
    if index != int(index) or index < 1 or index > len(items):
        raise PlainError(
            "there is no item %s in a list of %d" % (render(index), len(items)),
            where.line, where.col,
            hint="items are counted from 1, so the last one is at "
                 "length(items is ...)",
        )
    return items[int(index) - 1]


def _as_number(text, where):
    try:
        return parse_number(text)
    except ValueError:
        raise PlainError(
            "'%s' is not a number" % text, where.line, where.col,
            hint="as_number needs text that looks like a number, "
                 "for example \"42\" or \"42.5\"",
        )


def _round(value):
    """Round half away from zero, which is what a reader expects.

    Python's own round() rounds 2.5 down to 2.  Plain does not.
    """
    if value >= 0:
        return int(math.floor(value + 0.5))
    return -int(math.floor(-value + 0.5))


def _remainder(n, d, where):
    if d == 0:
        raise PlainError("cannot take a remainder with a divisor of zero",
                         where.line, where.col)
    # Python's % keeps whole numbers whole and is exact for them.
    return n % d


def _ask(prompt, where):
    sys.stdout.write(prompt)
    sys.stdout.flush()
    line = sys.stdin.readline()
    if line == "":
        return ""
    return line.rstrip("\n")


# ---------------------------------------------------------------------------
# 10. Showing what touches the world
# ---------------------------------------------------------------------------

def render_effects(program, checker, filename, source):
    """Annotate every line with what it does outside the program.

    This is the payoff of declaring effects.  Most languages can tell you
    what a function returns; none of them can tell you, from the source,
    which lines reach out and touch something.
    """
    text_lines = source.split("\n")
    out = [filename, ""]

    for fn in program.functions:
        params = ", ".join("%s: %s" % (p.name, p.type) for p in fn.params)
        header = "  %s(%s) gives %s" % (fn.name, params, fn.return_type)
        if fn.effects:
            header += ", " + ", ".join(fn.effects)
        out.append(header)

        total = checker.effects_of.get(fn.name, set())
        if not total:
            out.append("      touches nothing outside itself")
            out.append("")
            continue

        for stmt in fn.body:
            used = checker.effects_in(stmt)
            raw = text_lines[stmt.line - 1].strip() if 1 <= stmt.line <= len(text_lines) else ""
            if len(raw) > 44:
                raw = raw[:41] + "..."
            tag = ", ".join(sorted(used)) if used else "nothing"
            out.append("      line %-4d %-44s %s" % (stmt.line, raw, tag))
        out.append("")

    return "\n".join(out).rstrip()


# ---------------------------------------------------------------------------
# 11. Command line
# ---------------------------------------------------------------------------

USAGE = """Plain

  python3 plain.py run    path/to/program.plain
  python3 plain.py check  path/to/program.plain
  python3 plain.py effects path/to/program.plain

  run -    reads a program from stdin

There is no prompt.  A Plain program is checked as a whole -- every effect
declared, every promise of a return kept, no name reused -- and a prompt
cannot do that, because when you type line three it does not know what line
nine will be.  So the terminal story is: edit the file, run it, read the
refusal, edit again.

Reading a Plain program should be enough to know what it does.
"""


def main(argv):
    if len(argv) < 3 or argv[1] not in ("run", "check", "effects"):
        sys.stderr.write(USAGE)
        return 2

    command = argv[1]
    path = argv[2]

    if path != "-" and not path.endswith(".plain"):
        sys.stderr.write("Plain programs are named *.plain\n")
        return 2

    try:
        if path == "-":
            source = sys.stdin.read()
        else:
            with open(path, "r") as handle:
                source = handle.read()
    except FileNotFoundError:
        sys.stderr.write("there is no file called %s\n" % path)
        return 2

    shown = "<stdin>" if path == "-" else path

    try:
        program = Parser(tokenize(source), source).parse_program()
        checker = Checker(program)
        warnings = checker.check()
    except PlainError as err:
        sys.stderr.write(render_error(err, source, shown) + "\n")
        return 1

    for warning in warnings:
        sys.stderr.write("%s: warning: %s\n" % (shown, warning))

    if command == "check":
        print("%s: reads clearly" % shown)
        return 0

    if command == "effects":
        print(render_effects(program, checker, shown, source))
        return 0

    try:
        Interpreter(program).run()
    except PlainError as err:
        sys.stderr.write(render_error(err, source, shown) + "\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
