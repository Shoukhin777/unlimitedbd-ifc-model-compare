# IFC Model Compare

See what changed between two versions of an IFC building model: added, removed, moved, reshaped, and every changed property.

**Created and owned by Shoukhin.** Python 3.10 or later, standard library only.

The engineer sends a new model. What did they change? This tool lists it, element by element:

    python tool.py examples/old.ifc examples/new.ifc

    Elements: 8 -> 8, matched 7
    Added 1, removed 1, changed 4

    Added: 1 Window
      Window "Wide south window" (3eF7adY2LEKRMTvsLcAA3Z)

    Removed: 1 Window
      Window "South window" (2XHE2igFHE0viDHTdFqJYd)

    Changed:
      Wall "South wall" (0L3bumr118g9_YGUZnHu$1)
        shape changed
      Door "Front door" (0zYcPEqTH4yBtHvTU65lte)
        moved 0.6 m
      Wall "West wall" (20CsTCY2b8_PpmnVqty6Om)
        materials: Brick -> Concrete
      Wall "North wall" (2H1Rizm058SPpjXhW3QffM)
        Pset_WallCommon / FireRating: 60 -> 120

`--html report.html` writes a page to share, and `--json report.json` writes data for other programs. The exit status is 0 when nothing changed and 1 when something did, so it also works in an automatic check.

## What it compares

Class, name, description, type, storey, property sets and quantities (including those from the type), materials with layer thickness, position in metres, and shape. Line numbers in the file do not matter: a file that was only saved again shows no difference.

Moves of less than 1 mm are ignored. Change that with `--tolerance`.

## No other software needed

It reads the file format directly, for IFC2x3, IFC4 and IFC4.3. The reader was checked against IfcOpenShell on 35 sample files from buildingSMART: names, types, storeys, properties, materials and positions agreed for all 1,460 elements.

When the two files use different IFC versions, "shape changed" may be only a different notation. The report says so.

## Limits

Elements are matched by GlobalId, so both files must come from the same model. A program that gives every element a new ID makes a comparison impossible, and the tool warns about it. It reports that a shape changed, not how. Only plain .ifc files are read, not .ifcZIP or ifcXML.

## Tests

    python -m unittest -v

The tests run on Linux and Windows with Python 3.10 and 3.13.

## License

MIT
