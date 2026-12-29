"""Compare two IFC models element by element, matched by their GlobalId."""
import hashlib, json, math, re
from step import Enum, Ref, Typed

GUID = re.compile(r"[0-3][0-9A-Za-z_$]{21}\Z")
NOT_ELEMENTS = re.compile(r"IFC(REL.*|.*TYPE|.*STYLE|PROJECT|PROJECTLIBRARY|PROPERTYSET.*|.*PROPERTIES.*|ELEMENTQUANTITY|QUANTITYSET|"
                          r"PROPERTYSETDEFINITION|.*TEMPLATE)\Z")
PARTS = ("class", "name", "description", "type", "container", "properties", "materials", "position", "shape")


def plain(v):
    if isinstance(v, Typed):
        return plain(v[1][0]) if len(v[1]) == 1 else [plain(x) for x in v[1]]
    if isinstance(v, Enum):
        return str(v)
    if isinstance(v, list):
        return [plain(x) for x in v]
    if isinstance(v, float):
        return round(v, 6) + 0.0
    return None if isinstance(v, Ref) else v


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def unit(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class Reader:
    def __init__(self, model):
        self.m, self.cache, self.hashes = model, {}, {}
        self.roots, self.repeated = {}, []
        for i, (kind, a) in model.lines.items():
            if a and isinstance(a[0], str) and GUID.match(a[0]) and not NOT_ELEMENTS.match(kind):
                if a[0] in self.roots:
                    self.repeated.append(a[0])
                else:
                    self.roots[a[0]] = i
        self.links = {}
        for kind, a in model.lines.values():
            if kind.startswith("IFCRELDEFINESBY") or kind in ("IFCRELASSOCIATESMATERIAL", "IFCRELCONTAINEDINSPATIALSTRUCTURE"):
                many, one = a[4], a[5]
            elif kind in ("IFCRELAGGREGATES", "IFCRELNESTS"):
                many, one, kind = a[5], a[4], "PARENT"
            else:
                continue
            for r in many if isinstance(many, list) else [many]:
                self.links.setdefault((kind, int(r or 0)), []).append(one)
        self.length = self.scale()

    def scale(self):
        """Metres for one length unit of the file."""
        prefix = {"MILLI": 0.001, "CENTI": 0.01, "DECI": 0.1, "KILO": 1000.0}
        assigned = [r for k, a in self.m.lines.values() if k == "IFCUNITASSIGNMENT" for r in a[0]]
        for r in assigned:
            kind, a = self.m.get(r) or ("", [])
            if kind == "IFCSIUNIT" and a[1] == "LENGTHUNIT":
                return prefix.get(a[2], 1.0)
            if kind == "IFCCONVERSIONBASEDUNIT" and a[1] == "LENGTHUNIT":
                factor = self.m.get(a[3])
                base = self.m.get(factor[1][1]) if factor else None
                if base:
                    return float(plain(factor[1][0])) * prefix.get(base[1][2], 1.0)
        return 1.0

    def name(self, ref):
        line = self.m.get(ref)
        return line and len(line[1]) > 2 and plain(line[1][2]) or None

    def matrix(self, ref):
        """World position of a placement: (origin, x, y, z)."""
        if ref in self.cache:
            return self.cache[ref]
        here = ([0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0])
        line = self.m.get(ref)
        if line and line[0] == "IFCLOCALPLACEMENT":
            self.cache[ref] = here      # stops a placement that points at itself
            place = self.m.get(line[1][1])
            if place:
                def numbers(r, default):
                    p = self.m.get(r)
                    return (list(map(float, p[1][0])) + [0.0, 0.0])[:3] if p else default
                a = place[1]
                origin = numbers(a[0], [0.0, 0.0, 0.0])
                if place[0] == "IFCAXIS2PLACEMENT2D":
                    z, x = [0.0, 0.0, 1.0], numbers(a[1] if len(a) > 1 else None, [1.0, 0.0, 0.0])
                else:
                    z = unit(numbers(a[1] if len(a) > 1 else None, [0.0, 0.0, 1.0]))
                    x = numbers(a[2] if len(a) > 2 else None, [1.0, 0.0, 0.0] if abs(z[0]) < 0.99 else [0.0, 0.0, 1.0])
                x = unit([p - sum(u * v for u, v in zip(x, z)) * q for p, q in zip(x, z)])
                here = (origin, x, cross(z, x), z)
            if isinstance(line[1][0], Ref):
                o, px, py, pz = self.matrix(line[1][0])

                def turn(v):
                    return [px[i] * v[0] + py[i] * v[1] + pz[i] * v[2] for i in range(3)]
                here = ([a + b for a, b in zip(o, turn(here[0]))], turn(here[1]), turn(here[2]), turn(here[3]))
        self.cache[ref] = here
        return here

    def digest(self, v, depth=0):
        """Fingerprint of a shape, independent of line numbers. Presentation colours are left out."""
        if depth > 200:
            raise ValueError("a shape is nested too deeply")
        if isinstance(v, Ref):
            if v not in self.hashes:
                self.hashes[v] = "loop"
                line = self.m.get(v)
                if line is None or line[0] in ("IFCGEOMETRICREPRESENTATIONCONTEXT", "IFCGEOMETRICREPRESENTATIONSUBCONTEXT",
                                               "IFCPRESENTATIONLAYERASSIGNMENT", "IFCOWNERHISTORY"):
                    self.hashes[v] = line[0] if line else "missing"
                else:
                    self.hashes[v] = hashlib.sha256((line[0] + self.digest(line[1], depth + 1)).encode()).hexdigest()[:24]
            return self.hashes[v]
        if isinstance(v, Typed):
            return v[0] + self.digest(v[1], depth)
        if isinstance(v, list):
            return "(" + ",".join(self.digest(x, depth) for x in v) + ")"
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return f"{round(v, 6) + 0.0:.10g}"
        return repr(v)

    def sets(self, refs):
        out = {}
        for r in refs:
            for one in r if isinstance(r, list) else [r]:
                line = self.m.get(one)
                if not line:
                    continue
                kind, a = line
                if kind == "IFCPROPERTYSET":
                    items = a[4] or []
                elif kind == "IFCELEMENTQUANTITY":
                    items = a[5] or []
                else:
                    continue
                values = out.setdefault(str(a[2]), {})
                for i in items:
                    p = self.m.get(i)
                    if not p:
                        continue
                    if p[0] == "IFCPROPERTYSINGLEVALUE":
                        values[str(p[1][0])] = plain(p[1][2])
                    elif p[0].startswith("IFCQUANTITY"):
                        values[str(p[1][0])] = plain(p[1][3])
                    else:
                        values[str(p[1][0])] = plain(p[1][2:])
        return out

    def materials(self, ref, depth=0):
        line = self.m.get(ref)
        if not line or depth > 8:
            return []
        kind, a = line
        if kind == "IFCMATERIAL":
            return [str(a[0])]
        if kind in ("IFCMATERIALLAYER", "IFCMATERIALLAYERWITHOFFSETS"):
            return [(self.materials(a[0], depth + 1) or ["no material"])[0] + f" {float(a[1]) * self.length * 1000:g} mm"]
        out = []
        for v in a:
            for r in v if isinstance(v, list) else [v]:
                if isinstance(r, Ref) and "MATERIAL" in (self.m.get(r) or ("",))[0]:
                    out += self.materials(r, depth + 1)
        return out

    def element(self, guid):
        i = self.roots[guid]
        kind, a = self.m.lines[i]

        def link(name):
            return self.links.get((name, i), [])
        kinds = link("IFCRELDEFINESBYTYPE")
        type_line = self.m.get(kinds[0]) if kinds else None
        properties = self.sets([type_line[1][5]]) if type_line and isinstance(type_line[1][5], list) else {}
        for name, values in self.sets(link("IFCRELDEFINESBYPROPERTIES")).items():
            properties.setdefault(name, {}).update(values)       # the element's own value beats the type's
        inside = link("IFCRELCONTAINEDINSPATIALSTRUCTURE") or link("PARENT")
        materials = [x for r in link("IFCRELASSOCIATESMATERIAL") for x in self.materials(r)]
        if not materials and kinds:
            materials = [x for r in self.links.get(("IFCRELASSOCIATESMATERIAL", int(kinds[0])), []) for x in self.materials(r)]
        out = {"class": kind, "name": plain(a[2]), "description": plain(a[3]), "type": self.name(kinds[0]) if kinds else None,
               "container": self.name(inside[0]) if inside else None, "properties": properties, "materials": materials,
               "position": None, "shape": None}
        if len(a) > 6 and isinstance(a[5], Ref) and "PLACEMENT" in (self.m.get(a[5]) or ("",))[0]:
            o, x, _, z = self.matrix(a[5])
            out["position"] = {"origin": [round(v * self.length, 4) + 0.0 for v in o], "x": [round(v, 5) + 0.0 for v in x], "z": [round(v, 5) + 0.0 for v in z]}
        if len(a) > 6 and isinstance(a[6], Ref):
            out["shape"] = self.digest(a[6])
        return out

    def elements(self):
        return {g: self.element(g) for g in self.roots}


def compare(old, new, tolerance=0.001):
    """Return added, removed and changed elements. Positions are in metres."""
    a, b = old.elements(), new.elements()
    changed = []
    for g in sorted(set(a) & set(b)):
        x, y, d = a[g], b[g], {}
        for part in PARTS:
            if part == "properties":
                flat = [{(s, p): v for s, ps in e[part].items() for p, v in ps.items()} for e in (x, y)]
                diff = {f"{s} / {p}": [flat[0].get((s, p)), flat[1].get((s, p))] for s, p in sorted(set(flat[0]) | set(flat[1]))
                        if flat[0].get((s, p)) != flat[1].get((s, p))}
                if diff:
                    d[part] = diff
            elif part == "position" and x[part] and y[part]:
                moved = math.dist(x[part]["origin"], y[part]["origin"])
                turned = max(math.degrees(math.acos(max(-1, min(1, sum(p * q for p, q in zip(x[part][k], y[part][k])))))) for k in "xz")
                if moved > tolerance or turned > 0.5:
                    d[part] = {"moved_m": round(moved, 4), "turned_degrees": round(turned, 1), "from": x[part]["origin"], "to": y[part]["origin"]}
            elif x[part] != y[part]:
                d[part] = "changed" if part == "shape" else [x[part], y[part]]
        if d:
            changed.append({"guid": g, "class": y["class"], "name": y["name"], "changes": d})

    def short(e, g):
        return {"guid": g, "class": e["class"], "name": e["name"], "container": e["container"]}
    same = set(a) & set(b)
    out = {"schemas": [old.m.schema, new.m.schema], "elements": [len(a), len(b)], "matched": len(same),
           "removed": [short(a[g], g) for g in sorted(set(a) - same)], "added": [short(b[g], g) for g in sorted(set(b) - same)],
           "changed": changed, "repeated_ids": [old.repeated, new.repeated]}
    out["identical"] = not (out["removed"] or out["added"] or changed or old.repeated or new.repeated)
    out["warning"] = None
    if min(len(a), len(b)) and len(same) < 0.2 * min(len(a), len(b)):
        out["warning"] = "Few GlobalIds match. The program that wrote the second file probably gave every element a new ID, so this comparison says little."
    return out


def as_json(result):
    return json.dumps(result, ensure_ascii=False, indent=2)
