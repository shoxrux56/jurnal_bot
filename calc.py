"""Excel formulalari natijasini hisoblab, faylga saqlangan qiymat (cached value) sifatida yozadi.
Shunda fayl «Защищенный просмотр»da va telefonda ham to'liq ko'rinadi (LibreOffice/Excel kerak emas).
Faqat shu botda ishlatiladigan funksiyalar: SUM, AVERAGE, COUNT, COUNTIF, AVERAGEIFS, ROUND, IF, IFERROR."""
import math
import os
import re
import tempfile
import zipfile
from xml.sax.saxutils import escape

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter, range_boundaries

TOKEN = re.compile(r"""\s*(?:
    (?P<str>"(?:[^"]|"")*")|
    (?P<num>\d+(?:\.\d+)?)|
    (?P<func>[A-Z][A-Z0-9]*)(?=\()|
    (?P<ref>(?:(?:'[^']+'|[A-Za-z0-9_]+)!)?\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)|
    (?P<op>>=|<=|<>|[-+*/(),=<>])
)""", re.X)


class Err(Exception):
    def __init__(self, code="#VALUE!"):
        self.code = code


def _tokens(f: str):
    pos, out = 0, []
    while pos < len(f):
        m = TOKEN.match(f, pos)
        if not m or m.end() == pos:
            raise Err("#NAME?")
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
        pos = m.end()
        while pos < len(f) and f[pos].isspace():
            pos += 1
    return out


class _Parser:
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def parse(self):
        node = self.cmp()
        if self.i != len(self.t):
            raise Err("#NAME?")
        return node

    def cmp(self):
        left = self.add()
        while self.peek()[1] in ("=", "<>", "<", ">", "<=", ">="):
            op = self.take()[1]
            left = ("cmp", op, left, self.add())
        return left

    def add(self):
        left = self.mul()
        while self.peek()[1] in ("+", "-"):
            op = self.take()[1]
            left = ("bin", op, left, self.mul())
        return left

    def mul(self):
        left = self.unary()
        while self.peek()[1] in ("*", "/"):
            op = self.take()[1]
            left = ("bin", op, left, self.unary())
        return left

    def unary(self):
        if self.peek()[1] == "-":
            self.take()
            return ("neg", self.unary())
        if self.peek()[1] == "+":
            self.take()
        return self.primary()

    def primary(self):
        kind, val = self.take()
        if kind == "num":
            return ("const", float(val))
        if kind == "str":
            return ("const", val[1:-1].replace('""', '"'))
        if kind == "ref":
            return ("ref", val)
        if kind == "func":
            self.take()  # "("
            args = []
            if self.peek()[1] != ")":
                args.append(self.cmp())
                while self.peek()[1] == ",":
                    self.take()
                    args.append(self.cmp())
            self.take()  # ")"
            return ("call", val, args)
        if val == "(":
            node = self.cmp()
            self.take()
            return node
        raise Err("#NAME?")


class Evaluator:
    def __init__(self, wb):
        self.wb, self.memo, self.busy = wb, {}, set()

    # --- kataklar
    def cell(self, sheet: str, coord: str):
        key = (sheet, coord)
        if key in self.memo:
            v = self.memo[key]
            if isinstance(v, Err):
                raise v
            return v
        if key in self.busy:
            raise Err("#REF!")
        raw = self.wb[sheet][coord].value
        if isinstance(raw, str) and raw.startswith("="):
            self.busy.add(key)
            try:
                v = self.eval(_Parser(_tokens(raw[1:])).parse(), sheet)
            except Err as e:
                self.memo[key] = e
                raise
            except ZeroDivisionError:
                e = Err("#DIV/0!")
                self.memo[key] = e
                raise e from None
            finally:
                self.busy.discard(key)
            if isinstance(v, list):
                v = v[0] if v else None
            self.memo[key] = v
            return v
        self.memo[key] = raw
        return raw

    def split_ref(self, ref: str, cur: str):
        if "!" in ref:
            sh, rng = ref.rsplit("!", 1)
            return sh.strip("'"), rng.replace("$", "")
        return cur, ref.replace("$", "")

    def rng(self, ref: str, cur: str):
        sh, r = self.split_ref(ref, cur)
        if ":" not in r:
            return self.cell(sh, r)
        c1, r1, c2, r2 = range_boundaries(r)
        out = []
        for row in range(r1, r2 + 1):
            for col in range(c1, c2 + 1):
                try:
                    out.append(self.cell(sh, f"{get_column_letter(col)}{row}"))
                except Err:
                    out.append(Err())
        return out

    # --- ifodalar
    @staticmethod
    def num(v):
        if v is None:
            return 0.0
        if isinstance(v, bool):
            return float(v)
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, str):
            try:
                return float(v)
            except ValueError:
                raise Err("#VALUE!") from None
        raise Err("#VALUE!")

    @staticmethod
    def nums(items):
        out = []
        for it in items:
            if isinstance(it, Err):
                raise it
            if isinstance(it, (int, float)) and not isinstance(it, bool):
                out.append(float(it))
        return out

    def flat(self, vals):
        out = []
        for v in vals:
            out += v if isinstance(v, list) else [v]
        return out

    @staticmethod
    def same(a, crit):
        if isinstance(crit, (int, float)) and isinstance(a, (int, float)) and not isinstance(a, bool):
            return float(a) == float(crit)
        if isinstance(a, str) and isinstance(crit, str):
            return a.lower() == crit.lower()
        return False

    def eval(self, node, cur):
        k = node[0]
        if k == "const":
            return node[1]
        if k == "ref":
            return self.rng(node[1], cur)
        if k == "neg":
            return -self.num(self.scalar(self.eval(node[1], cur)))
        if k == "bin":
            a, b = self.num(self.scalar(self.eval(node[2], cur))), self.num(self.scalar(self.eval(node[3], cur)))
            return {"+": a + b, "-": a - b, "*": a * b}[node[1]] if node[1] != "/" else a / b
        if k == "cmp":
            a, b = self.num(self.scalar(self.eval(node[2], cur))), self.num(self.scalar(self.eval(node[3], cur)))
            return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[node[1]]
        if k == "call":
            return self.call(node[1], node[2], cur)
        raise Err("#NAME?")

    @staticmethod
    def scalar(v):
        if isinstance(v, list):
            v = v[0] if v else None
        if isinstance(v, Err):
            raise v
        return v

    def call(self, name, args, cur):
        if name == "IFERROR":
            try:
                v = self.scalar(self.eval(args[0], cur))
                return v
            except (Err, ZeroDivisionError):
                return self.scalar(self.eval(args[1], cur))
        if name == "IF":
            cond = self.eval(args[0], cur)
            cond = self.scalar(cond)
            branch = args[1] if cond else (args[2] if len(args) > 2 else ("const", False))
            return self.eval(branch, cur)
        vals = [self.eval(a, cur) for a in args]
        if name == "SUM":
            return sum(self.nums(self.flat(vals)))
        if name == "COUNT":
            return len([x for x in self.flat(vals) if isinstance(x, (int, float)) and not isinstance(x, bool)])
        if name == "AVERAGE":
            xs = self.nums(self.flat(vals))
            if not xs:
                raise Err("#DIV/0!")
            return sum(xs) / len(xs)
        if name == "ROUND":
            x, n = self.num(self.scalar(vals[0])), int(self.num(self.scalar(vals[1])))
            m = 10 ** n
            return math.copysign(math.floor(abs(x) * m + 0.5), x) / m
        if name == "COUNTIF":
            crit = self.scalar(vals[1])
            return len([x for x in vals[0] if self.same(x, crit)])
        if name == "AVERAGEIFS":
            crit = self.scalar(vals[2])
            xs = [a for a, c in zip(vals[0], vals[1]) if self.same(c, crit) and isinstance(a, (int, float)) and not isinstance(a, bool)]
            if not xs:
                raise Err("#DIV/0!")
            return sum(xs) / len(xs)
        raise Err("#NAME?")


def compute(path):
    """{varaq_tartibi: {katak: qiymat yoki Err}} — fayldagi har bir formula uchun."""
    wb = load_workbook(path)
    ev = Evaluator(wb)
    out = {}
    for idx, ws in enumerate(wb.worksheets):
        res = {}
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    try:
                        res[c.coordinate] = ev.cell(ws.title, c.coordinate)
                    except Err as e:
                        res[c.coordinate] = e
        out[idx] = res
    return out


_CELL = re.compile(r'<c r="([A-Z]+\d+)"([^>]*)><f>(.*?)</f><v\s*(?:/>|></v>)</c>', re.S)


def _fmt(v):
    if isinstance(v, Err):
        return ' t="e"', v.code
    if v is None:
        return "", "0"
    if isinstance(v, bool):
        return ' t="b"', "1" if v else "0"
    if isinstance(v, str):
        return ' t="str"', escape(v)
    if isinstance(v, float) and v.is_integer():
        return "", str(int(v))
    return "", repr(float(v))


def embed(path) -> None:
    """Fayldagi har bir formulaning natijasini hisoblab, shu faylga saqlaydi (formulalar joyida qoladi)."""
    values = compute(path)
    tmp = tempfile.mktemp(suffix=".xlsx", dir=os.path.dirname(os.path.abspath(path)))
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            m = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", item.filename)
            if m and int(m.group(1)) - 1 in values:
                res = values[int(m.group(1)) - 1]

                def put(mm):
                    coord, attrs, f = mm.group(1), mm.group(2), mm.group(3)
                    if coord not in res:
                        return mm.group(0)
                    t, v = _fmt(res[coord])
                    attrs = re.sub(r'\s+t="[^"]*"', "", attrs)
                    return f'<c r="{coord}"{attrs}{t}><f>{f}</f><v>{v}</v></c>'

                data = _CELL.sub(put, data.decode("utf-8")).encode("utf-8")
            zout.writestr(item, data)
    os.replace(tmp, path)
