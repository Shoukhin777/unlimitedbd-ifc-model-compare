"""Read an IFC file (ISO 10303-21 text) without other packages."""
import re

TOKEN = re.compile(r"""\s*(?:/\*.*?\*/\s*)*(?:(?P<string>'(?:[^']|'')*')|(?P<binary>"[0-9A-Fa-f]*")|(?P<ref>\#\d+)|(?P<enum>\.[A-Za-z0-9_]+\.)
    |(?P<number>[+-]?\d+\.?\d*(?:[Ee][+-]?\d+)?)|(?P<name>[A-Za-z_][A-Za-z0-9_-]*)|(?P<mark>[(),$*=;]))""", re.X | re.S)


class Ref(int):
    """Points to another line of the file."""


class Typed(tuple):
    """A value with its type name, such as IFCLABEL('x')."""


class Enum(str):
    """An enumeration value such as .ELEMENT."""


def text(raw):
    """Undo the escapes of STEP strings."""
    s = raw[1:-1].replace("''", "'")
    s = re.sub(r"\\X2\\([0-9A-Fa-f]*)\\X0\\", lambda m: bytes.fromhex(m[1]).decode("utf-16-be", "replace"), s)
    s = re.sub(r"\\X4\\([0-9A-Fa-f]*)\\X0\\", lambda m: bytes.fromhex(m[1]).decode("utf-32-be", "replace"), s)
    s = re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda m: chr(int(m[1], 16)), s)
    s = re.sub(r"\\S\\(.)", lambda m: chr(ord(m[1]) + 128), s)
    return re.sub(r"\\P[A-I]\\", "", s).replace("\\\\", "\\")


class Model:
    def __init__(self, data):
        if not data.lstrip("\ufeff \r\n\t").startswith("ISO-10303-21"):
            raise ValueError("this is not an IFC text file")
        self.at, self.data = 0, data
        start = data.find("DATA;")
        if start < 0:
            raise ValueError("the file has no DATA section")
        found = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']*)'", data[:start])
        self.schema = found[1].upper() if found else "unknown"
        self.lines = {}
        self.at = start + 5
        while True:
            kind, value = self.next()
            if kind == "name" and value.upper() == "ENDSEC":
                break
            if kind != "ref":
                raise ValueError(f"unreadable text near position {self.at}")
            self.want("=")
            kind2, name = self.next()
            if kind2 == "mark" and name == "(":      # several types on one line; not used by building elements
                depth = 1
                while depth:
                    _, v = self.next()
                    depth += (v == "(") - (v == ")")
                self.want(";")
                continue
            self.want("(")
            self.lines[int(value[1:])] = (name.upper(), self.values())
            self.want(";")

    def next(self):
        m = TOKEN.match(self.data, self.at)
        if not m:
            raise ValueError(f"unreadable text near position {self.at}")
        self.at = m.end()
        return m.lastgroup, m[m.lastgroup]

    def want(self, mark):
        kind, value = self.next()
        if kind != "mark" or value != mark:
            raise ValueError(f"expected {mark} near position {self.at}")

    def values(self):
        out = []
        while True:
            kind, v = self.next()
            if kind == "mark" and v == ")":
                return out
            if kind == "mark" and v == ",":
                continue
            if kind == "mark" and v in "$*":
                out.append(None)
            elif kind == "mark" and v == "(":
                out.append(self.values())
            elif kind == "string":
                out.append(text(v))
            elif kind == "ref":
                out.append(Ref(v[1:]))
            elif kind == "enum":
                out.append({".T.": True, ".F.": False}.get(v.upper(), Enum(v.strip(".").upper())))
            elif kind == "number":
                out.append(float(v) if any(c in v for c in ".Ee") else int(v))
            elif kind == "name":
                self.want("(")
                out.append(Typed((v.upper(), self.values())))
            elif kind == "binary":
                out.append(v)
            else:
                raise ValueError(f"unexpected {v} near position {self.at}")

    def get(self, ref):
        return self.lines.get(ref) if isinstance(ref, Ref) else None
